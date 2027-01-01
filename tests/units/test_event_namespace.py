"""Tests for the plain WebSocket event transport in reflex/event_namespace.py."""

import array
import asyncio
import base64
import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import unittest.mock
from collections.abc import Awaitable, Callable, Iterable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from opentelemetry import trace
from pytest_mock import MockerFixture
from reflex_base import constants, otel
from reflex_base.config import get_config
from reflex_base.constants import Templates
from reflex_base.event.context import EventContext
from reflex_base.event.processor import EventProcessor
from reflex_base.registry import RegistrationContext
from reflex_base.session import SHARED_TOKEN_PREFIX
from starlette.routing import WebSocketRoute

from reflex import event_namespace
from reflex.app import App, _SocketOriginCheck
from reflex.channels import (
    MAX_MESSAGE_BUFFERS,
    RESERVED_EVENTS,
    Channel,
    ChannelSession,
)
from reflex.event_namespace import (
    CHANNEL_ERROR_MESSAGE,
    CLOSE_MESSAGE,
    CONNECT_MESSAGE,
    HANDSHAKE_MESSAGE,
    MAX_MESSAGE_SIZE_REASON,
    OPEN_MESSAGE,
    OPENED_MESSAGE,
    PING_MESSAGE,
    PONG_MESSAGE,
    PROTOCOL_VERSION,
    WebsocketEventNamespace,
    _Connection,
    _decode_asgi_headers,
    connect_auth,
    decode_channel_frame,
    encode_channel_frame,
)
from reflex.istate.data import HeaderData
from reflex.session_middleware import SessionMiddleware
from reflex.utils.token_manager import RedisTokenManager, SocketRecord

from .conftest import active_tracer, logged_records, metric_points
from .mock_redis import mock_redis

_DISCONNECT = object()

# The connect frame of a client with the token tok1, without a boot event.
CONNECT_FRAME = [CONNECT_MESSAGE, {"token": "tok1"}]

WEB_TEMPLATE_ROOT = Templates.Dirs.WEB_TEMPLATE
WEBSOCKET_JS_TEMPLATE = WEB_TEMPLATE_ROOT / "utils/helpers/websocket.js"


class FakeWebSocket:
    """Minimal stand-in for a starlette WebSocket."""

    def __init__(
        self,
        token: str | None = "tok1",
        origin: str | None = None,
        subprotocols: list[str] | None = None,
        query_string: bytes = b"",
    ):
        """Initialize the fake websocket.

        Args:
            token: The client token its connect frame carries, None for none.
            origin: The Origin header, if any.
            subprotocols: The subprotocols the client offers.
            query_string: The query string of the upgrade request.
        """
        self.connect_frame = (
            [CONNECT_MESSAGE] if token is None else [CONNECT_MESSAGE, {"token": token}]
        )
        self.scope: dict[str, Any] = {
            "type": "websocket",
            "query_string": query_string,
            "subprotocols": subprotocols or [],
            "headers": [(b"host", b"localhost")],
            "client": ("127.0.0.1", 1234),
        }
        self.headers = {"origin": origin} if origin is not None else {}
        self.sent: list[Any] = []
        # The text frames as written, before parsing.
        self.raw_sent: list[str] = []
        self.accepted_subprotocol: str | None = None
        self.accepted = False
        self.close_code: int | None = None
        self.close_reason: str | None = None
        # Starlette refuses a second close; set to model one already sent.
        self.refuse_close = False
        self._incoming: asyncio.Queue = asyncio.Queue()

    async def accept(self, subprotocol: str | None = None):
        """Record the accept call."""
        self.accepted = True
        self.accepted_subprotocol = subprotocol

    async def send_text(self, text: str):
        """Record an outgoing frame."""
        self.raw_sent.append(text)
        self.sent.append(json.loads(text))

    async def send_bytes(self, data: bytes):
        """Record an outgoing binary frame."""
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str | None = None):
        """Record the close call.

        Raises:
            RuntimeError: If the connection was already closed.
        """
        if self.refuse_close:
            message = 'Cannot call "send" once a close message has been sent.'
            raise RuntimeError(message)
        self.close_code = code
        self.close_reason = reason

    async def receive(self) -> dict[str, Any]:
        """Return the next queued frame as an ASGI message.

        Returns:
            The ASGI websocket message.
        """
        # A real receive suspends on the network, which lets the writer run.
        await asyncio.sleep(0)
        item = await self._incoming.get()
        if item is _DISCONNECT:
            return {"type": "websocket.disconnect", "code": 1000}
        if isinstance(item, bytes):
            return {"type": "websocket.receive", "bytes": item}
        return {"type": "websocket.receive", "text": item}

    def feed(self, *frames: Any, connect: bool = True, disconnect: bool = True):
        """Queue incoming frames (lists are JSON-encoded) and a disconnect.

        The session's connect frame goes first unless ``connect`` is False.
        """
        for frame in (self.connect_frame, *frames) if connect else frames:
            self._incoming.put_nowait(
                frame if isinstance(frame, (str, bytes)) else json.dumps(frame)
            )
        if disconnect:
            self._incoming.put_nowait(_DISCONNECT)


@pytest.fixture
def namespace(namespace_app: Mock) -> WebsocketEventNamespace:
    """A namespace serving the mock app.

    Returns:
        The namespace.
    """
    return WebsocketEventNamespace("/_event", namespace_app)


async def _drain_tasks():
    """Let pending disconnect-cleanup tasks run to completion."""
    for _ in range(3):
        await asyncio.sleep(0)


class TokenLosingWebSocket(FakeWebSocket):
    """A fake websocket whose session loses its token as one of its frames arrives.

    As the token manager drops the mapping when the token moves to another
    socket, while this one stays open.
    """

    def __init__(self, namespace: WebsocketEventNamespace, frame: int):
        """Initialize the fake websocket.

        Args:
            namespace: The namespace serving it.
            frame: The number of the frame the token goes away with, counting
                the connect frame as 1.
        """
        super().__init__()
        self._namespace = namespace
        self._losing_frame = frame
        self._delivered = 0

    async def receive(self) -> dict[str, Any]:
        """Receive the next frame, dropping the token mapping with the losing one.

        Returns:
            The received ASGI message.
        """
        message = await super().receive()
        self._delivered += 1
        if self._delivered == self._losing_frame:
            self._namespace.sid_to_token.clear()
        return message


async def serve(
    namespace: WebsocketEventNamespace,
    *frames: Any,
    connect: bool = True,
    websocket: FakeWebSocket | None = None,
) -> FakeWebSocket:
    """Serve one session that sends the given frames and hangs up, then clean up.

    Args:
        namespace: The namespace serving it.
        *frames: The frames the client sends, after its connect frame unless
            ``connect`` is False.
        connect: Whether the client opens with a connect frame.
        websocket: The fake websocket to serve; a new one if None.

    Returns:
        The websocket, recording what the server sent.
    """
    websocket = websocket or FakeWebSocket()
    websocket.feed(*frames, connect=connect)
    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()
    return websocket


@pytest.mark.asyncio
async def test_handshake_and_token_link(namespace: WebsocketEventNamespace):
    """The server links the token from the connect frame, then acknowledges with the handshake."""
    websocket = FakeWebSocket(subprotocols=["0.0.1"])
    websocket.feed()
    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]

    assert websocket.accepted
    assert websocket.accepted_subprotocol == "0.0.1"
    assert websocket.sent[0][0] == HANDSHAKE_MESSAGE
    assert set(websocket.sent[0][1]) == {
        "ping_interval",
        "ping_timeout",
        "protocol",
        "max_message_size",
    }
    assert websocket.sent[0][1]["protocol"] == PROTOCOL_VERSION
    await _drain_tasks()
    # The session was linked and unlinked again on disconnect.
    assert "tok1" not in namespace.token_to_sid


@pytest.mark.asyncio
async def test_a_token_gone_before_the_handshake_closes_the_session(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """A session whose token moved on while its connect was handled is closed, not acknowledged."""
    handle_connect = namespace.handle_connect

    async def connect_and_lose_the_token(sid: str, *args: Any, **kwargs: Any) -> None:
        await handle_connect(sid, *args, **kwargs)
        # As when another socket takes the token over or its record lapses.
        del namespace._token_manager.sid_to_token[sid]

    monkeypatch.setattr(namespace, "handle_connect", connect_and_lose_the_token)
    websocket = await serve(namespace)

    assert websocket.sent == []
    assert websocket.close_code == 1008


@pytest.mark.asyncio
async def test_a_tab_reconnecting_before_its_old_session_ended_takes_its_token_over(
    namespace: WebsocketEventNamespace, caplog: pytest.LogCaptureFixture
):
    """A tab whose old session lingers half-open reconnects under its token.

    The reconnect comes from the page load of the session holding the token:
    it takes the token over instead of being given a new one, and the old
    session is closed with 1008. Its disconnect leaves the token with the new
    session.
    """
    old, new = FakeWebSocket(), FakeWebSocket()
    for websocket in (old, new):
        websocket.connect_frame = [CONNECT_MESSAGE, {"page": "p1", "token": "tok1"}]
    old.feed(disconnect=False)
    serving_old = asyncio.create_task(namespace.handle_websocket(old))  # pyright: ignore[reportArgumentType]
    await _until(lambda: "tok1" in namespace.token_to_sid)
    new.feed(disconnect=False)

    with caplog.at_level(logging.DEBUG, logger="reflex"):
        serving_new = asyncio.create_task(namespace.handle_websocket(new))  # pyright: ignore[reportArgumentType]
        await asyncio.wait_for(serving_old, 1)
        await _drain_tasks()

    assert old.close_code == 1008
    assert [frame[0] for frame in new.sent] == [HANDSHAKE_MESSAGE]
    new_sid = namespace.token_to_sid["tok1"]
    assert namespace.sid_to_token == {new_sid: "tok1"}
    assert logged_records(caplog, logging.DEBUG) == [
        (
            "reflex.event_namespace",
            logging.DEBUG,
            "Closing session <sid>: its tab reconnected as session <sid>.",
            None,
        )
    ]
    new.feed(connect=False)
    await asyncio.wait_for(serving_new, 1)
    await _drain_tasks()
    assert namespace.token_to_sid == {}


@pytest.mark.parametrize(
    ("page", "expected"),
    [("p" * 64, "p" * 64), ("p" * 65, ""), (["p1"], "")],
    ids=["longest", "too-long", "not-a-string"],
)
def test_a_page_load_id_that_is_no_short_string_counts_as_none(
    page: Any, expected: str
):
    """A connect's page load id that is no string of at most 64 characters counts as none.

    The token manager stores the id with the session's redis record, so a
    client cannot make it large, and a page load that is none takes no token
    over.
    """
    assert connect_auth({"page": page, "token": "tok1"}) == (
        None,
        None,
        "tok1",
        expected,
        "",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query_string", "auth", "kept"),
    [
        # The frontend sends the token in the connect frame's auth payload.
        (b"", {"token": "abc"}, True),
        # A URL token next to it is ignored.
        (b"token=url", {"token": "abc"}, True),
        # A token only in the URL is not read: the client gets a new one.
        (b"token=abc", {}, False),
        # A client-supplied token that is not a string is not used.
        (b"", {"token": 123}, False),
    ],
)
async def test_connect_reads_the_token_from_the_connect_frame(
    namespace: WebsocketEventNamespace,
    query_string: bytes,
    auth: dict[str, Any],
    kept: bool,
):
    """The client token comes from the connect frame's auth payload, never the socket URL.

    Args:
        namespace: The namespace.
        query_string: The query string of the upgrade request.
        auth: The connect frame's auth payload.
        kept: Whether the session keeps the token "abc" instead of getting one.
    """
    websocket = FakeWebSocket(token=None, query_string=query_string)
    linked: list[str] = []
    link = namespace.link_token_to_sid

    async def record(sid: str, token: str, **kwargs: Any) -> str | None:
        linked.append(token)
        return await link(sid, token, **kwargs)

    namespace.link_token_to_sid = record
    await serve(namespace, [CONNECT_MESSAGE, auth], connect=False, websocket=websocket)

    issued = [frame[1] for frame in websocket.sent if frame[0] == "new_token"]
    assert issued == ([] if kept else linked)
    assert linked == (["abc"] if kept else issued)


@pytest.mark.asyncio
async def test_boot_event_is_the_sessions_first_event(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    linked_state: Mock,
    boot_event: dict[str, Any],
):
    """The boot event in the connect frame is processed right after the handshake.

    As the session's first event it records the new sid and token on the
    state, so the connect does not load and save the state tree for that; a
    connect without a boot event still does.
    """
    modify_state = namespace_app.state_manager.modify_state
    click = {"name": "state.on_click", "payload": {}, "router_data": {}}
    websocket = await serve(
        namespace,
        [CONNECT_MESSAGE, {"event": boot_event, "token": "tok1"}],
        ["event", click],
        connect=False,
    )

    assert websocket.sent[0][0] == HANDSHAKE_MESSAGE
    assert [
        call.args[1].name
        for call in namespace_app.event_processor.enqueue.await_args_list
    ] == ["state.hydrate_and_load", "state.on_click"]
    modify_state.assert_not_called()

    websocket = await serve(namespace)

    modify_state.assert_called_once()


@pytest.mark.asyncio
async def test_state_schema_mismatch_is_reported_before_the_handshake(
    namespace: WebsocketEventNamespace, namespace_app: Mock, boot_event: dict[str, Any]
):
    """A frontend compiled for another state tree is told so before it hydrates.

    The session still hydrates; a frontend built for the backend's state tree
    is told nothing.
    """
    namespace_app._state = Mock(_to_frontend_schema=Mock(return_value="backend-schema"))
    websocket = await serve(
        namespace,
        [
            CONNECT_MESSAGE,
            {"event": boot_event, "state_schema": "frontend-schema", "token": "tok1"},
        ],
        connect=False,
    )

    assert websocket.sent[0] == [
        "state_mismatch",
        {"backend": "backend-schema", "reload_cooldown_ms": 10_000},
    ]
    assert websocket.sent[1][0] == HANDSHAKE_MESSAGE
    namespace_app.event_processor.enqueue.assert_awaited_once()

    websocket = await serve(
        namespace,
        [
            CONNECT_MESSAGE,
            {"event": boot_event, "state_schema": "backend-schema", "token": "tok1"},
        ],
        connect=False,
    )

    assert [frame[0] for frame in websocket.sent] == [HANDSHAKE_MESSAGE]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("frames", "close_code"),
    [
        ([["ping"]], 1002),
        (["not json"], 1002),
        ([[42]], 1002),
        ([b"\x00"], 1002),
        # The client went away before opening a session.
        ([], None),
    ],
)
async def test_session_opens_only_with_a_connect_frame(
    namespace: WebsocketEventNamespace,
    frames: list[Any],
    close_code: int | None,
):
    """A socket whose first frame is no connect frame never links a token."""
    websocket = await serve(namespace, *frames, connect=False)

    assert websocket.close_code == close_code
    assert websocket.sent == []
    assert namespace.token_to_sid == {}
    assert namespace._connections == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("connect", [True, False])
async def test_oversized_integer_closes_with_protocol_error(
    namespace: WebsocketEventNamespace, connect: bool
):
    """An integer literal past the parser's digit limit is a malformed frame.

    The JSON decoder raises a plain ValueError for it, not a JSONDecodeError;
    escaping the handler, it would log an ASGI traceback per connection.
    """
    frame = "[" + json.dumps(CONNECT_MESSAGE) + ", " + "1" * 4301 + "]"
    websocket = FakeWebSocket()
    if connect:
        websocket.feed(frame, connect=False)
    else:
        websocket.feed('["ping", ' + "1" * 4301 + "]")
    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()

    assert websocket.close_code == 1002


@pytest.mark.asyncio
async def test_frames_are_serialized_compactly(namespace: WebsocketEventNamespace):
    """Frames carry no separator whitespace, like the Socket.IO packets they replace."""
    websocket = await serve(namespace, ["ping"], [OPEN_MESSAGE, None, "nope"])

    assert len(websocket.raw_sent) == 3
    for text in websocket.raw_sent:
        assert text == json.dumps(json.loads(text), separators=(",", ":"))


@pytest.mark.asyncio
async def test_socket_without_a_connect_frame_times_out(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """A socket that never opens its session ends within the heartbeat window."""
    monkeypatch.setenv("REFLEX_SOCKET_INTERVAL", "10ms")
    monkeypatch.setenv("REFLEX_SOCKET_TIMEOUT", "10ms")
    websocket = FakeWebSocket()
    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]

    assert websocket.close_code == 1008
    assert websocket.sent == []


@pytest.mark.asyncio
async def test_oversize_connect_frame_closes_connection(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """The size limit applies to the connect frame too, and the close names it.

    The client has no handshake yet to learn the limit from, so it reads it
    from the close reason to report its oversized hydrate.
    """
    monkeypatch.setenv("REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE", "10")
    websocket = FakeWebSocket()
    websocket.feed()
    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]

    assert websocket.close_code == 1009
    assert websocket.close_reason == f"{MAX_MESSAGE_SIZE_REASON}10"
    assert websocket.sent == []


@pytest.mark.asyncio
async def test_undeserializable_boot_event_closes_connection(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """A boot event that fails deserialization ends the session it opened.

    The handshake queued for it is dropped with the session, so the client
    sees a failed connect and retries with backoff.
    """
    websocket = await serve(
        namespace,
        [CONNECT_MESSAGE, {"event": "not an event", "token": "tok1"}],
        ["ping"],
        connect=False,
    )

    assert websocket.close_code == 1002
    assert websocket.sent == []
    namespace_app.event_processor.enqueue.assert_not_awaited()
    assert "tok1" not in namespace.token_to_sid


@pytest.mark.asyncio
async def test_boot_event_handler_error_ends_the_session(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    caplog: pytest.LogCaptureFixture,
    boot_event: dict[str, Any],
):
    """A server-side failure on the boot event is logged and ends the session.

    Kept open, the session would leave the client waiting for a hydrate that
    never comes; closed, the client reconnects and retries, as on Socket.IO.
    """
    error = RuntimeError("server bug")
    namespace_app.event_processor.enqueue.side_effect = error
    with caplog.at_level(logging.ERROR, logger="reflex.event_namespace"):
        websocket = await serve(
            namespace,
            [CONNECT_MESSAGE, {"event": boot_event, "token": "tok1"}],
            ["ping"],
            connect=False,
        )

    assert websocket.close_code == 1011
    assert ["ping", "pong"] not in websocket.sent
    assert "tok1" not in namespace.token_to_sid
    assert logged_records(caplog, logging.ERROR) == [
        (
            "reflex.event_namespace",
            logging.ERROR,
            "Error handling the boot event for session <sid>.",
            error,
        )
    ]


class ReceiveBoundWebSocket(FakeWebSocket):
    """Models granian: a close sent while a receive is pending never completes.

    Only the task that receives can close such a socket, once its receive is
    no longer pending.
    """

    def __init__(self, **kwargs: Any):
        """Initialize the fake websocket."""
        super().__init__(**kwargs)
        self.receiving = False

    async def receive(self) -> dict[str, Any]:
        """Return the next queued frame, marking the receive as pending.

        Returns:
            The ASGI websocket message.
        """
        self.receiving = True
        try:
            return await super().receive()
        finally:
            self.receiving = False

    async def close(self, code: int = 1000, reason: str | None = None):
        """Record the close, unless a receive is pending."""
        if self.receiving:
            await asyncio.Event().wait()
        await super().close(code, reason)


class StalledWebSocket(FakeWebSocket):
    """A peer that stopped reading: once its buffers fill, every write blocks."""

    async def send_text(self, text: str):
        """Block forever, like a write to a full socket buffer."""
        await asyncio.Event().wait()


@pytest.mark.asyncio
async def test_a_silent_client_is_closed_by_its_own_session(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """The liveness timeout ends the session even where only its task can close.

    A close sent from the heartbeat task while the session waits in receive()
    never completes on granian, so the session and its token would leak.
    """
    monkeypatch.setenv("REFLEX_SOCKET_INTERVAL", "20ms")
    monkeypatch.setenv("REFLEX_SOCKET_TIMEOUT", "20ms")
    websocket = ReceiveBoundWebSocket()
    websocket.feed(disconnect=False)

    await asyncio.wait_for(namespace.handle_websocket(websocket), 2)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()

    assert websocket.close_code == 1001
    assert namespace.token_to_sid == {}


@pytest.mark.asyncio
async def test_a_client_that_stops_reading_does_not_block_senders(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """Emitting to a stalled client returns at once, and its backlog is bounded.

    The emit used to await the socket write, so every coroutine sending to the
    client -- a shared state's fan-out under its lock, the lost-and-found
    loop -- froze with it.
    """
    monkeypatch.setattr(event_namespace, "_MAX_SEND_BACKLOG", 1000)
    linked = asyncio.Event()
    handle_connect = namespace.handle_connect

    async def connect_and_signal(*args: Any, **kwargs: Any) -> None:
        await handle_connect(*args, **kwargs)
        linked.set()

    monkeypatch.setattr(namespace, "handle_connect", connect_and_signal)
    websocket = StalledWebSocket()
    websocket.feed(disconnect=False)
    session = asyncio.create_task(namespace.handle_websocket(websocket))  # pyright: ignore[reportArgumentType]
    await asyncio.wait_for(linked.wait(), 1)
    sid = namespace.token_to_sid["tok1"]

    for _ in range(20):
        await asyncio.wait_for(namespace.emit("event", {"x": "y" * 100}, to=sid), 1)

    # Over the backlog bound, the session is dropped rather than buffering on.
    await asyncio.wait_for(session, 2)
    await _drain_tasks()
    assert websocket.close_code == 1008
    assert namespace.token_to_sid == {}


@pytest.mark.asyncio
async def test_a_stalled_client_still_times_out(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """The heartbeat's own ping cannot block the liveness check that closes it."""
    monkeypatch.setenv("REFLEX_SOCKET_INTERVAL", "20ms")
    monkeypatch.setenv("REFLEX_SOCKET_TIMEOUT", "20ms")
    websocket = StalledWebSocket()
    websocket.feed(disconnect=False)

    await asyncio.wait_for(namespace.handle_websocket(websocket), 2)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()

    assert websocket.close_code == 1001


@pytest.mark.asyncio
async def test_event_is_enqueued(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """An incoming event frame reaches the app's event processor."""
    await serve(
        namespace,
        [
            "event",
            {
                "token": "tok1",
                "name": "state.on_click",
                "payload": {},
                "router_data": {},
            },
        ],
    )

    namespace_app.event_processor.enqueue.assert_awaited_once()
    token, event = namespace_app.event_processor.enqueue.await_args.args
    assert token == "tok1"
    assert event.name == "state.on_click"
    assert event.router_data["headers"]["host"] == "localhost"
    assert event.router_data["ip"] == "127.0.0.1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reported", "recorded"),
    [
        ("https://app.example.com/api/", "https://app.example.com/api/"),
        ("https://app.example.com/api", ""),
        (None, ""),
    ],
)
async def test_connect_frame_backend_url_reaches_every_event(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    reported: str | None,
    recorded: str,
):
    """The backend url the connect frame reports, never the event's own, reaches its events.

    Args:
        namespace: The namespace.
        namespace_app: The mock app.
        reported: The backend url in the connect frame, None for none.
        recorded: The backend url the event's router data carries.
    """
    auth: dict[str, Any] = {"token": "tok1"}
    if reported is not None:
        auth[constants.CompileVars.CONNECT_AUTH_BACKEND_URL] = reported
    websocket = FakeWebSocket()
    websocket.connect_frame = [CONNECT_MESSAGE, auth]
    forged = {constants.RouteVar.BACKEND_URL: "https://forged.example/"}
    await serve(
        namespace,
        [
            "event",
            {
                "token": "tok1",
                "name": "state.on_click",
                "payload": {},
                "router_data": forged,
            },
        ],
        websocket=websocket,
    )

    _, event = namespace_app.event_processor.enqueue.await_args.args
    assert event.router_data[constants.RouteVar.BACKEND_URL] == recorded


@pytest.mark.asyncio
async def test_ping_pong(namespace: WebsocketEventNamespace):
    """An application-level ping event gets a pong reply."""
    websocket = await serve(namespace, ["ping"], [PONG_MESSAGE])

    assert ["ping", "pong"] in websocket.sent


@pytest.mark.asyncio
async def test_client_error_reaches_exception_handler(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """A client_error frame is routed to the frontend exception handler."""
    errors: list[str] = []
    namespace_app.frontend_exception_handler = lambda exc: errors.append(str(exc))
    await serve(
        namespace, ["client_error", {"error_type": "boom", "message": "it broke"}]
    )

    assert len(errors) == 1
    assert "it broke" in errors[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("frame", ["not json", '{"an": "object"}', "[42]"])
async def test_malformed_frame_closes_connection(
    namespace: WebsocketEventNamespace, frame: str
):
    """A malformed frame closes the connection with 1002 (protocol error)."""
    websocket = await serve(namespace, frame, ["ping"])

    assert websocket.close_code == 1002
    # Nothing after the malformed frame is processed.
    assert ["ping", "pong"] not in websocket.sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        None,
        "not an event",
        # A JSON-encoded event is still a string, not an event.
        json.dumps({"name": "state.on_click", "payload": {}, "router_data": {}}),
        42,
        {"name": 123, "payload": {}, "router_data": {}},
        {"name": "x", "payload": "nope", "router_data": {}},
        {"name": "x", "payload": {}, "router_data": []},
        {"name": "x", "payload": {}, "router_data": "nope"},
        {"name": "x", "payload": {}, "router_data": {"query": "not-a-dict"}},
    ],
)
async def test_undeserializable_event_closes_connection(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    payload: object,
    caplog: pytest.LogCaptureFixture,
):
    """An event frame that fails deserialization closes with 1002 and no warning."""
    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        websocket = await serve(namespace, ["event", payload], ["ping"])

    assert websocket.close_code == 1002
    assert ["ping", "pong"] not in websocket.sent
    namespace_app.event_processor.enqueue.assert_not_awaited()
    # Client-controlled input must not write above debug level.
    assert all(record.levelno <= logging.DEBUG for record in caplog.records)


@pytest.mark.asyncio
async def test_events_naming_no_handler_are_dropped_and_reported_per_name(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    caplog: pytest.LogCaptureFixture,
):
    """An event no handler is registered for is dropped, and its session kept.

    A page left on an older version of the app sends one for a handler since
    renamed or removed, from every tab. Its request fails with the error the
    event processor gives it, and each name is warned about at its 1st,
    10th... event across sessions, while every event is detailed at debug,
    sanitized. A name of no handler name's shape counts as malformed.
    """
    namespace_app._registration_context = RegistrationContext()
    processor = namespace_app.event_processor = EventProcessor(
        graceful_shutdown_timeout=1
    ).configure(event_namespace=namespace)
    stale = ["event", {"name": "state.gone", "payload": {}}]
    sessions = [
        [*[stale] * 5, ["ping"]],
        [
            *[stale] * 4,
            ["event", {"name": "state.gone", "payload": {}, "id": "r1"}],
            ["event", {"name": "state.nope\x1b[31m", "payload": {}}],
            ["ping"],
        ],
    ]
    sent = []

    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        async with processor:
            for frames in sessions:
                websocket = await serve(namespace, *frames)
                await _drain_tasks()
                assert websocket.close_code is None
                sent.append(websocket.sent[1:])

    request_failed = {
        "results": [
            {
                "id": "r1",
                "error": "KeyError: 'No registered handler found for event: state.gone'",
            }
        ]
    }
    assert sent == [[["ping", "pong"]], [["event", request_failed], ["ping", "pong"]]]

    def detail(name: str) -> tuple[str, int, str, None]:
        message = (
            f"Dropped event {name} from session <sid>: no handler is registered "
            "under that name."
        )
        return ("reflex.event_namespace", logging.DEBUG, message, None)

    def report(name: str, events: str) -> tuple[str, int, str, None]:
        message = (
            f"Frontend event {name} names no registered handler and is dropped "
            f"({events} so far). The frontend was likely built for another "
            "version of the app."
        )
        return ("reflex.event_namespace", logging.WARNING, message, None)

    assert logged_records(caplog, logging.DEBUG) == [
        detail("state.gone"),
        report("state.gone", "1 event"),
        *[detail("state.gone")] * 9,
        report("state.gone", "10 events"),
        detail("state.nope [31m"),
        report("<malformed>", "1 event"),
    ]


@pytest.mark.asyncio
async def test_handler_error_keeps_connection(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    caplog: pytest.LogCaptureFixture,
):
    """A server-side handler failure is logged and the connection survives."""
    error = RuntimeError("server bug")
    namespace_app.event_processor.enqueue.side_effect = error
    with caplog.at_level(logging.ERROR, logger="reflex.event_namespace"):
        websocket = await serve(
            namespace,
            ["event", {"name": "state.on_click", "payload": {}, "router_data": {}}],
            ["ping"],
        )

    assert websocket.close_code is None
    assert ["ping", "pong"] in websocket.sent
    assert logged_records(caplog, logging.ERROR) == [
        (
            "reflex.event_namespace",
            logging.ERROR,
            "Error handling socket event 'event' for session <sid>.",
            error,
        )
    ]


@pytest.mark.asyncio
async def test_tokenless_connection_gets_a_token(namespace: WebsocketEventNamespace):
    """A tab with no saved token connects, and the server assigns it one first."""
    websocket = await serve(
        namespace,
        ["ping"],
        websocket=FakeWebSocket(token="", subprotocols=["0.0.1"]),
    )

    assert websocket.close_code is None
    (new_token, token), handshake, pong = websocket.sent
    assert new_token == "new_token"
    assert token
    assert handshake[0] == HANDSHAKE_MESSAGE
    assert pong == ["ping", "pong"]


@pytest.mark.asyncio
@pytest.mark.parametrize("cookie", [True, False])
async def test_a_session_credential_is_sent_only_without_a_cookie(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    monkeypatch: pytest.MonkeyPatch,
    cookie: bool,
):
    """A socket without a session cookie gets a credential to exchange for one.

    It arrives before the handshake, and the socket's events carry the session.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
    manager = namespace_app._session_token_manager
    session = manager.create()
    websocket = FakeWebSocket(token=manager.create_client_token(session))
    if cookie:
        websocket.scope["reflex.session"] = session

    await serve(namespace, ["event", {"name": "state.h"}], websocket=websocket)

    enqueued = namespace_app.event_processor.enqueue.await_args.kwargs
    if cookie:
        (handshake,) = websocket.sent
        assert enqueued["session_token"] is session
    else:
        (event, credential), handshake = websocket.sent
        assert event == "session_token"
        issued = manager.decode(credential, exchange=True)
        assert issued is not None
        assert issued.id == enqueued["session_token"].id
    assert handshake[0] == HANDSHAKE_MESSAGE


@pytest.mark.asyncio
async def test_a_session_refresh_frame_renews_the_credential(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    monkeypatch: pytest.MonkeyPatch,
):
    """A socket that connected without a cookie renews its session in band."""
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
    manager = namespace_app._session_token_manager

    websocket = await serve(namespace, ["session_refresh"])

    (issued_event, issued), handshake, (renewed_event, renewed) = websocket.sent
    assert (issued_event, handshake[0], renewed_event) == (
        "session_token",
        HANDSHAKE_MESSAGE,
        "session_token",
    )
    first = manager.decode(issued, exchange=True)
    second = manager.decode(renewed, exchange=True)
    assert first is not None
    assert second is not None
    assert first.id == second.id


@pytest.mark.asyncio
async def test_enforcement_replaces_a_token_the_cookie_session_does_not_own(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    monkeypatch: pytest.MonkeyPatch,
):
    """A token from another session is replaced by one bound to the cookie's."""
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    manager = namespace_app._session_token_manager
    session = manager.create()
    foreign = manager.create_client_token(manager.create())
    websocket = FakeWebSocket(token=foreign)
    websocket.scope["reflex.session"] = session

    await serve(namespace, websocket=websocket)

    (event, bound), handshake = websocket.sent
    assert event == "new_token"
    assert bound != foreign
    assert session.authorizes(bound)
    assert handshake[0] == HANDSHAKE_MESSAGE


async def _until(condition: Callable[[], bool]) -> None:
    """Let the event loop run until a condition holds, failing after a second.

    Args:
        condition: The condition to wait for.
    """
    async with asyncio.timeout(1):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0)


async def serve_behind_session_middleware(
    namespace: WebsocketEventNamespace,
    websocket: FakeWebSocket,
    cookie: str | None = None,
) -> None:
    """Serve one session behind the session middleware, as the app mounts the route.

    Args:
        namespace: The namespace serving it.
        websocket: The fake websocket to serve, with its frames fed.
        cookie: The session cookie value the upgrade request carries, if any.
    """
    manager = namespace.app._session_token_manager
    if cookie is not None:
        websocket.scope["headers"].append((
            b"cookie",
            f"__Host-{manager.cookie_name}={cookie}".encode(),
        ))

    async def endpoint(scope: Any, receive: Any, send: Any) -> None:
        """Serve the websocket whose scope the middleware validated."""
        await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]

    await SessionMiddleware(endpoint, manager)(
        websocket.scope, AsyncMock(), AsyncMock()
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["off", "warn", "enforce", pytest.param(None, id="default")]
)
@pytest.mark.parametrize("cookie", ["missing", "invalid", "valid"])
@pytest.mark.parametrize("client", ["missing", "bound", "foreign", "shared"])
async def test_connect_session_authorization(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    attached_mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
    mode: str | None,
    cookie: str,
    client: str,
):
    """The session cookie of the upgrade request authorizes the connection's token.

    Before the handshake, the client gets a token its session owns when it
    sent none or when enforcement rejects its own, and a credential to
    exchange for the cookie when it has no valid one. A token in the namespace
    of shared states is replaced in every mode, so a client never connects to
    the state of a shared token.

    Args:
        namespace: The namespace.
        namespace_app: The mock app.
        attached_mock_event_context: The active event context, which takes the state lock.
        monkeypatch: Environment fixture.
        mode: The authorization policy, or None to leave the default.
        cookie: The cookie validity.
        client: The incoming client token's binding.
    """
    if mode is None:
        monkeypatch.delenv("REFLEX_SESSION_TOKEN_MODE", raising=False)
        mode = "enforce"
    else:
        monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    manager = namespace_app._session_token_manager
    browser_session = manager.create()
    if client == "missing":
        incoming = ""
    elif client == "shared":
        incoming = f"{SHARED_TOKEN_PREFIX}lobby"
    else:
        incoming = manager.create_client_token(
            browser_session if client == "bound" else manager.create()
        )
    accesses = []

    @contextlib.asynccontextmanager
    async def modify_state(token):
        """Record the session of the first state access.

        Args:
            token: The requested state token.

        Yields:
            A minimal mutable state.
        """
        context = EventContext.get()
        assert context.token == token.ident
        (socket_session,) = namespace._sessions.values() or (None,)
        assert context.session_token is (
            socket_session.session if socket_session is not None else None
        )
        if mode == "enforce":
            assert context.session_token is not None
            assert context.session_token.authorizes(token.ident)
        accesses.append((token.ident, context.session_token))
        yield Mock(router_data={})

    namespace_app._state = Mock()
    # The lock is taken through the event context, with its state manager.
    monkeypatch.setattr(
        attached_mock_event_context.state_manager, "modify_state", modify_state
    )
    websocket = FakeWebSocket(token=incoming)
    websocket.feed()
    await serve_behind_session_middleware(
        namespace,
        websocket,
        None
        if cookie == "missing"
        else manager.encode(browser_session)
        if cookie == "valid"
        else "invalid",
    )
    await _drain_tasks()

    replacement_expected = client in ("missing", "shared") or (
        mode == "enforce" and (cookie != "valid" or client != "bound")
    )
    credential_expected = mode != "off" and cookie != "valid"
    # Sent before the handshake, so the client has both when it connects.
    assert [frame[0] for frame in websocket.sent] == [
        *(["new_token"] if replacement_expected else []),
        *(["session_token"] if credential_expected else []),
        HANDSHAKE_MESSAGE,
    ]
    emitted = {frame[0]: frame[1] for frame in websocket.sent}
    token = emitted.get("new_token", incoming)
    ((accessed, session),) = accesses
    assert accessed == token
    if mode == "off":
        assert session is None
    else:
        assert session is not None
        if cookie == "valid":
            assert session.id == browser_session.id
        if credential_expected:
            issued = manager.decode(emitted["session_token"], exchange=True)
            assert issued is not None
            assert issued.id == session.id
    # The disconnect drops the connection's session record.
    assert namespace._sessions == {}


@pytest.mark.asyncio
async def test_a_socket_with_a_cookie_renews_it_over_http(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    monkeypatch: pytest.MonkeyPatch,
):
    """A session_refresh frame on a socket with a valid cookie gets no credential.

    The browser holds that credential in an HttpOnly cookie, so the socket does
    not send it to page scripts; the session endpoint renews the cookie.

    Args:
        namespace: The namespace.
        namespace_app: The mock app.
        monkeypatch: Environment fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
    manager = namespace_app._session_token_manager
    session = manager.create()
    websocket = FakeWebSocket(token=manager.create_client_token(session))
    websocket.feed(["session_refresh"])
    await serve_behind_session_middleware(namespace, websocket, manager.encode(session))

    assert websocket.sent[1:] == [["session_token", None]]
    assert websocket.sent[0][0] == HANDSHAKE_MESSAGE


@pytest.mark.asyncio
async def test_session_refresh_notice_is_throttled(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
):
    """Events past the refresh time ask the client to renew its cookie, once.

    Every event is authorized by the session of the upgrade request's cookie,
    and the cookie itself stays out of the event's headers.

    Args:
        namespace: The namespace.
        namespace_app: The mock app.
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
    manager = namespace_app._session_token_manager
    session = manager.create()
    event = ["event", {"name": "state.on_click", "payload": {}, "router_data": {}}]
    websocket = FakeWebSocket(token=manager.create_client_token(session))
    websocket.feed(event, disconnect=False)
    now = mocker.patch(
        "reflex.event_namespace.time.time",
        return_value=session.issued_at + manager.refresh_interval - 1,
    )
    enqueue = namespace_app.event_processor.enqueue
    serving = asyncio.create_task(
        serve_behind_session_middleware(namespace, websocket, manager.encode(session))
    )
    await _until(lambda: enqueue.await_count == 1)
    now.return_value += 2
    websocket.feed(event, event, connect=False)
    await asyncio.wait_for(serving, 1)

    assert [frame for frame in websocket.sent if frame[0] == "session_refresh"] == [
        ["session_refresh", None]
    ]
    assert enqueue.await_count == 3
    for call in enqueue.await_args_list:
        assert call.kwargs["session_token"] == session
        assert "cookie" not in call.args[1].router_data[constants.RouteVar.HEADERS]


@pytest.mark.asyncio
async def test_session_past_its_maximum_age_renews_at_the_endpoint(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
):
    """A socket whose session reached the maximum age gets no credential.

    The session endpoint issues the new session.

    Args:
        namespace: The namespace.
        namespace_app: The mock app.
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
    manager = namespace_app._session_token_manager
    websocket = FakeWebSocket(token=None)
    websocket.feed(disconnect=False)
    serving = asyncio.create_task(serve_behind_session_middleware(namespace, websocket))
    await _until(lambda: bool(namespace._sessions))
    (socket_session,) = namespace._sessions.values()
    mocker.patch(
        "reflex.event_namespace.time.time",
        return_value=socket_session.session.created_at + manager.max_age,
    )
    websocket.feed(["session_refresh"], connect=False)
    await asyncio.wait_for(serving, 1)

    assert websocket.sent[-1] == ["session_token", None]


@pytest.mark.asyncio
async def test_duplicate_tab_token_stays_bound_to_the_session(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    monkeypatch: pytest.MonkeyPatch,
):
    """A tab that connects with a token another socket holds gets one its session owns.

    Args:
        namespace: The namespace.
        namespace_app: The mock app.
        monkeypatch: Environment fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    manager = namespace_app._session_token_manager
    session = manager.create()
    token = manager.create_client_token(session)
    first, second = (FakeWebSocket(token=token) for _ in "12")
    first.feed(disconnect=False)
    serving = asyncio.create_task(
        serve_behind_session_middleware(namespace, first, manager.encode(session))
    )
    await _until(lambda: token in namespace.token_to_sid)
    second.feed()
    await serve_behind_session_middleware(namespace, second, manager.encode(session))
    first.feed(connect=False)
    await asyncio.wait_for(serving, 1)

    (new_token, replacement), handshake = second.sent
    assert new_token == "new_token"
    assert replacement != token
    assert session.authorizes(replacement)
    assert handshake[0] == HANDSHAKE_MESSAGE


@pytest.mark.asyncio
async def test_failed_token_link_leaves_no_socket_session(
    namespace: WebsocketEventNamespace,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
):
    """A connect that fails while linking its token keeps no session record.

    Args:
        namespace: The namespace.
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
    mocker.patch.object(
        namespace, "link_token_to_sid", side_effect=RuntimeError("link failed")
    )
    websocket = FakeWebSocket(token=None)
    websocket.feed()
    with pytest.raises(RuntimeError) as error:
        await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
    assert str(error.value) == "link failed"
    assert namespace._sessions == {}


async def connect_mismatched(
    namespace: WebsocketEventNamespace,
    boot_event: dict[str, Any],
    version: str | None = None,
    schema: str | None = None,
) -> None:
    """Serve a session whose frontend reports the given version and state schema.

    Args:
        namespace: The namespace serving it.
        boot_event: The hydrate event its connect carries.
        version: The version it offers as its subprotocol, if any.
        schema: The state schema it was built for, if any.
    """
    websocket = FakeWebSocket(subprotocols=[version] if version is not None else None)
    websocket.connect_frame = [
        CONNECT_MESSAGE,
        {"event": boot_event, "state_schema": schema, "token": "tok1"},
    ]
    await serve(namespace, websocket=websocket)


def mismatch_report(subject: str, frontend: str, backend: str, count: int) -> str:
    """The warning about the connects whose frontend reports a value.

    Args:
        subject: What the value is.
        frontend: The value, as reported.
        backend: The backend's value.
        count: The connects that reported it so far.

    Returns:
        The message.
    """
    connects = "1 connect" if count == 1 else f"{count} connects"
    return (
        f"Frontend {subject} {frontend} does not match the backend {subject} "
        f"{backend} ({connects} so far)."
    )


def mismatch_detail(subject: str, frontend: str, backend: str) -> str:
    """The debug line about one connect whose frontend reports a value.

    Args:
        subject: What the value is.
        frontend: The value, as reported.
        backend: The backend's value.

    Returns:
        The message.
    """
    return (
        f"Frontend {subject} {frontend} for session <sid> does not match the "
        f"backend {subject} {backend}."
    )


@pytest.mark.asyncio
async def test_version_mismatch_is_reported_at_1_10_100_connects(
    namespace: WebsocketEventNamespace,
    boot_event: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
):
    """A version reconnecting clients keep reporting warns at its 1st, 10th and 100th connect.

    Each connect warned, so a client reconnecting in a loop added a warning
    each time. Every connect is still detailed at debug, with its session.
    """
    backend = constants.Reflex.VERSION
    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        for _ in range(101):
            await connect_mismatched(namespace, boot_event, version="0.0.1")

    detail = (
        "reflex.event_namespace",
        logging.DEBUG,
        mismatch_detail("version", "0.0.1", backend),
        None,
    )

    def warning(count: int) -> tuple[str, int, str, None]:
        message = mismatch_report("version", "0.0.1", backend, count)
        return ("reflex.event_namespace", logging.WARNING, message, None)

    assert logged_records(caplog, logging.DEBUG) == [
        detail,
        warning(1),
        *[detail] * 9,
        warning(10),
        *[detail] * 90,
        warning(100),
        detail,
    ]


@pytest.mark.asyncio
async def test_a_malformed_version_is_reported_as_malformed(
    namespace: WebsocketEventNamespace,
    boot_event: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
):
    """A version of no version's shape counts under one name, sanitized in its detail."""
    backend = constants.Reflex.VERSION
    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        await connect_mismatched(namespace, boot_event, version="0.0.1\x1b[31m")

    assert logged_records(caplog, logging.DEBUG) == [
        (
            "reflex.event_namespace",
            logging.DEBUG,
            mismatch_detail("version", "0.0.1 [31m", backend),
            None,
        ),
        (
            "reflex.event_namespace",
            logging.WARNING,
            mismatch_report("version", "<malformed>", backend, 1),
            None,
        ),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "version",
    [
        "0.8.0",
        "0.8.0a1",
        "0.8.0rc2",
        "0.6.5.post1",
        "0.12.1.dev176+f8f6d8894e",
        "0.12.1.dev176+f8f6d8894e.d20261213",
    ],
)
async def test_a_released_or_checked_out_version_is_reported_by_name(
    namespace: WebsocketEventNamespace,
    boot_event: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    version: str,
):
    """The versions a release or a checkout of Reflex reports are told apart."""
    # A backend version none of them is, whichever checkout runs the test.
    monkeypatch.setattr(constants.Reflex, "VERSION", "0.0.0")
    with caplog.at_level(logging.WARNING, logger="reflex.event_namespace"):
        await connect_mismatched(namespace, boot_event, version=version)

    assert logged_records(caplog, logging.WARNING) == [
        (
            "reflex.event_namespace",
            logging.WARNING,
            mismatch_report("version", version, "0.0.0", 1),
            None,
        )
    ]


@pytest.mark.asyncio
async def test_mismatched_values_past_the_cap_count_as_other(
    namespace: WebsocketEventNamespace,
    boot_event: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
):
    """Only the first 32 distinct versions are reported by name; later ones as one."""
    backend = constants.Reflex.VERSION
    with caplog.at_level(logging.WARNING, logger="reflex.event_namespace"):
        for patch in range(34):
            await connect_mismatched(namespace, boot_event, version=f"0.0.{patch}")

    assert [
        message for _, _, message, _ in logged_records(caplog, logging.WARNING)
    ] == [
        *(
            mismatch_report("version", f"0.0.{patch}", backend, 1)
            for patch in range(32)
        ),
        mismatch_report("version", "<other>", backend, 1),
    ]


@pytest.mark.asyncio
async def test_version_and_schema_mismatches_are_counted_apart(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    boot_event: dict[str, Any],
    caplog: pytest.LogCaptureFixture,
):
    """Versions filling their cap leave a new state schema reported by its own value."""
    backend = constants.Reflex.VERSION
    backend_schema = "0" * 32
    first, second = "a" * 32, "b" * 32
    namespace_app._state = Mock(_to_frontend_schema=Mock(return_value=backend_schema))
    with caplog.at_level(logging.WARNING, logger="reflex.event_namespace"):
        for patch in range(33):
            await connect_mismatched(
                namespace,
                boot_event,
                version=f"0.0.{patch}",
                schema=first if patch < 32 else second,
            )

    def schema(frontend: str, count: int) -> str:
        return mismatch_report("state schema", frontend, backend_schema, count)

    assert [
        message for _, _, message, _ in logged_records(caplog, logging.WARNING)
    ] == [
        mismatch_report("version", "0.0.0", backend, 1),
        schema(first, 1),
        *(
            mismatch_report("version", f"0.0.{patch}", backend, 1)
            for patch in range(1, 9)
        ),
        mismatch_report("version", "0.0.9", backend, 1),
        schema(first, 10),
        *(
            mismatch_report("version", f"0.0.{patch}", backend, 1)
            for patch in range(10, 32)
        ),
        mismatch_report("version", "<other>", backend, 1),
        schema(second, 1),
    ]


@pytest.mark.asyncio
async def test_oversize_message_closes_connection(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """A frame over the size limit closes the connection with 1009."""
    monkeypatch.setenv("REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE", "20")
    websocket = await serve(namespace, ["event", {"payload": "x" * 100}])

    assert websocket.close_code == 1009


@pytest.mark.asyncio
async def test_oversize_multibyte_message_closes_connection(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """The size limit counts bytes, so multibyte text cannot sneak past it."""
    monkeypatch.setenv("REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE", "25")
    # 15 characters (under the limit) but 29 UTF-8 bytes (over it).
    frame = '["x","€€€€€€€"]'
    assert len(frame) <= 25 < len(frame.encode("utf-8"))
    websocket = await serve(namespace, frame)

    assert websocket.close_code == 1009


@pytest.mark.asyncio
async def test_multibyte_message_within_limit_is_processed(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """Multibyte frames within the byte limit pass through the exact check."""
    # 12 characters, 14 bytes: over limit/4 (triggers the exact byte count)
    # but within the limit itself.
    monkeypatch.setenv("REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE", "14")
    # A connect frame without a token fits the limit too.
    websocket = await serve(
        namespace, '["ping","€"]', websocket=FakeWebSocket(token=None)
    )

    assert websocket.close_code is None
    assert ["ping", "pong"] in websocket.sent


@pytest.mark.asyncio
async def test_binary_frame_closes_connection(namespace: WebsocketEventNamespace):
    """A binary frame closes the connection with 1003 (unsupported data)."""
    websocket = await serve(namespace, b"\x00\x01")

    assert websocket.close_code == 1003


@pytest.fixture
def origin_checked_namespace(namespace_app: Mock) -> WebsocketEventNamespace:
    """A namespace that accepts only https://allowed.example.

    Returns:
        The namespace.
    """
    return WebsocketEventNamespace(
        "/_event",
        namespace_app,
        origin_check=_SocketOriginCheck(
            ("https://allowed.example",), same_origin=False, trusted_proxy_hops=0
        ),
    )


@pytest.mark.asyncio
async def test_disallowed_origin_is_rejected(
    origin_checked_namespace: WebsocketEventNamespace,
):
    """A cross-origin connection is closed before being accepted."""
    websocket = FakeWebSocket(origin="https://evil.example")
    await origin_checked_namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]

    assert not websocket.accepted
    assert websocket.close_code == 1008


@pytest.mark.asyncio
async def test_allowed_origin_is_accepted(
    origin_checked_namespace: WebsocketEventNamespace,
):
    """A connection from an allowed origin is accepted."""
    websocket = await serve(
        origin_checked_namespace,
        websocket=FakeWebSocket(origin="https://allowed.example"),
    )

    assert websocket.accepted


@pytest.mark.asyncio
async def test_client_without_an_origin_is_accepted(
    origin_checked_namespace: WebsocketEventNamespace,
):
    """A non-browser client sends no Origin, which no origin policy refuses."""
    websocket = await serve(origin_checked_namespace, websocket=FakeWebSocket())

    assert websocket.accepted


@pytest.mark.asyncio
async def test_duplicate_token_gets_new_token(namespace: WebsocketEventNamespace):
    """A second tab connecting with the same token receives a new_token frame."""
    first = FakeWebSocket()
    second = FakeWebSocket()
    namespace._connections["sid1"] = _Connection(first)  # pyright: ignore[reportArgumentType]
    namespace._connections["sid2"] = _Connection(second)  # pyright: ignore[reportArgumentType]
    await namespace.link_token_to_sid("sid1", "tok1")
    await namespace.link_token_to_sid("sid2", "tok1")
    await _drain_tasks()
    for connection in namespace._connections.values():
        connection.stop()

    new_token_frames = [frame for frame in second.sent if frame[0] == "new_token"]
    assert len(new_token_frames) == 1
    assert new_token_frames[0][1] != "tok1"


@pytest.mark.asyncio
async def test_emit_to_unknown_sid_does_not_raise(
    namespace: WebsocketEventNamespace,
    caplog: pytest.LogCaptureFixture,
):
    """Emitting to a session that went away is a silent no-op.

    A client disconnecting mid-event is routine, so nothing above DEBUG may be
    logged.
    """
    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        await namespace.emit("event", {"delta": {}}, to="gone")
    assert all(record.levelno <= logging.DEBUG for record in caplog.records)


@pytest.mark.asyncio
async def test_websocket_records_connections_and_message_sizes(
    namespace: WebsocketEventNamespace, otel_metrics
):
    """A session adjusts the connection gauge and sizes frames in both directions."""
    await serve(namespace, ["ping"])

    (connections,) = metric_points(otel_metrics, otel.METRIC_WEBSOCKET_CONNECTIONS)
    # Connect and disconnect both happened, so the gauge is back at zero.
    assert connections.value == 0
    sizes = {
        p.attributes[otel.ATTR_NETWORK_IO_DIRECTION]: p.sum
        for p in metric_points(otel_metrics, otel.METRIC_WEBSOCKET_MESSAGE_SIZE)
    }
    assert sizes == {
        "receive": len(json.dumps(CONNECT_FRAME)) + len(json.dumps(["ping"])),
        "transmit": len(json.dumps(["ping", "pong"], separators=(",", ":"))),
    }


@pytest.mark.asyncio
async def test_websocket_event_uses_frontend_traceparent(
    namespace: WebsocketEventNamespace, namespace_app: Mock, otel_exporter
):
    """A traceparent in the event payload becomes the parent of the event span."""
    seen: list = []

    async def enqueue(token, event, request_id=None, *, session_token):
        assert session_token is None
        await asyncio.sleep(0)
        seen.append(trace.get_current_span().get_span_context())
        return Mock()

    namespace_app.event_processor.enqueue = enqueue
    traceparent = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
    with active_tracer().start_as_current_span("websocket"):
        await serve(
            namespace,
            ["event", {"name": "state.h", "traceparent": traceparent}],
            ["event", {"name": "state.h"}],
        )

    remote, fresh = seen
    assert f"{remote.trace_id:032x}" == "0af7651916cd43dd8448eb211c80319c"
    assert not fresh.is_valid


def test_default_transport_uses_websocket_namespace():
    """The default transport sets up the plain websocket namespace.

    The path is served with and without a trailing slash: proxy rules written
    for Socket.IO route "/_event/*", and the client dials that form.
    """
    app = App(enable_state=True)
    assert isinstance(app.event_namespace, WebsocketEventNamespace)
    assert app.sio is None
    assert app._api is not None
    websocket_routes = [
        route for route in app._api.router.routes if isinstance(route, WebSocketRoute)
    ]
    assert [route.path for route in websocket_routes] == ["/_event", "/_event/"]


@pytest.mark.asyncio
async def test_a_socketio_client_is_refused_before_accept(
    namespace: WebsocketEventNamespace,
):
    """A tab or bundle from before the plain transport cannot speak it.

    Accepted, it would wait for an engine.io handshake that never comes until
    the connect timeout; refused, it fails at once.
    """
    websocket = FakeWebSocket(query_string=b"EIO=4&transport=websocket&token=tok1")
    websocket.feed()
    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]

    assert not websocket.accepted
    assert websocket.close_code == 1008
    assert namespace.token_to_sid == {}


def test_socketio_transport_uses_socketio_namespace(
    monkeypatch: pytest.MonkeyPatch, forked_registration_context: RegistrationContext
):
    """transport="socketio" sets up the Socket.IO server and namespace."""
    from reflex.socketio_namespace import EventNamespace

    monkeypatch.setenv("REFLEX_TRANSPORT", "socketio")
    app = App(enable_state=True)
    assert isinstance(app.event_namespace, EventNamespace)
    assert app.sio is not None
    # Plain websocket transport under the hood.
    assert app.sio.eio.transports == ["websocket"]


def test_polling_transport_uses_socketio_namespace(
    monkeypatch: pytest.MonkeyPatch, forked_registration_context: RegistrationContext
):
    """transport="polling" sets up the Socket.IO server with polling only."""
    from reflex.socketio_namespace import EventNamespace

    monkeypatch.setenv("REFLEX_TRANSPORT", "polling")
    app = App(enable_state=True)
    assert isinstance(app.event_namespace, EventNamespace)
    assert app.sio is not None
    assert app.sio.eio.transports == ["polling"]


def test_transport_chosen_in_a_test_does_not_outlive_it():
    """Runs after the transport tests above: the shared config is untouched.

    App() reloads the config into the active registration context, so the
    tests that choose a transport through the environment build their apps
    in a forked one.
    """
    assert get_config().transport == "websocket"


def test_custom_sio_falls_back_to_the_socketio_transport(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
    mocker,
):
    """A custom sio server under the default transport keeps working, deprecated.

    The default transport used to be Socket.IO over a websocket, so an app
    passing its own server never had to choose one.
    """
    from socketio import AsyncServer

    from reflex.socketio_namespace import EventNamespace

    deprecate = mocker.patch("reflex.app.console.deprecate")
    # Recorded twice, so the variable the fallback persists is removed again.
    monkeypatch.setenv("REFLEX_TRANSPORT", "websocket")
    monkeypatch.delenv("REFLEX_TRANSPORT")
    sio = AsyncServer(async_mode="asgi")

    app = App(sio=sio)

    assert app.sio is sio
    assert isinstance(app.event_namespace, EventNamespace)
    # Persisted, so the compiled frontend and the workers use it too.
    assert get_config().transport == "socketio"
    assert os.environ["REFLEX_TRANSPORT"] == "socketio"
    deprecate.assert_called_once()


def test_custom_sio_with_an_explicit_websocket_transport_is_refused(
    monkeypatch: pytest.MonkeyPatch, forked_registration_context: RegistrationContext
):
    """Asking for the plain transport by name conflicts with a custom sio server."""
    from socketio import AsyncServer

    monkeypatch.setenv("REFLEX_TRANSPORT", "websocket")
    with pytest.raises(RuntimeError) as exc_info:
        App(sio=AsyncServer(async_mode="asgi"))
    assert str(exc_info.value) == (
        "A custom `sio` server requires the Socket.IO transport; "
        'set transport="socketio" (or "polling") in rxconfig.py.'
    )


def test_custom_sio_with_socketio_transport(
    monkeypatch: pytest.MonkeyPatch, forked_registration_context: RegistrationContext
):
    """A custom sio server works with the Socket.IO transport."""
    from socketio import AsyncServer

    monkeypatch.setenv("REFLEX_TRANSPORT", "socketio")
    sio = AsyncServer(async_mode="asgi")
    app = App(sio=sio)
    assert app.sio is sio


def test_app_socketio_reexports():
    """reflex.app still names the Socket.IO classes it used to import."""
    import socketio

    import reflex.app
    from reflex.socketio_namespace import EventNamespace

    assert reflex.app.EventNamespace is EventNamespace
    assert reflex.app.AsyncServer is socketio.AsyncServer
    assert reflex.app.AsyncNamespace is socketio.AsyncNamespace
    assert reflex.app.EngineIOApp is socketio.ASGIApp
    with pytest.raises(AttributeError):
        _ = reflex.app.DoesNotExist


def test_app_socketio_reexports_without_the_extra(monkeypatch: pytest.MonkeyPatch):
    """Without python-socketio the names are absent, not import errors.

    hasattr() and getattr() with a default only swallow AttributeError.
    """
    import reflex.app

    monkeypatch.setitem(sys.modules, "socketio", None)
    monkeypatch.delitem(sys.modules, "reflex.socketio_namespace", raising=False)

    for name in ("EventNamespace", "AsyncServer"):
        assert not hasattr(reflex.app, name)
        with pytest.raises(AttributeError) as exc_info:
            getattr(reflex.app, name)
        assert str(exc_info.value) == (
            f"reflex.app.{name} needs the optional python-socketio package; "
            "install it with: pip install 'reflex[socketio]'."
        )


@pytest.fixture
def replace_in_reflex_app() -> Iterator[Callable[[str, type], None]]:
    """Replace a namespace class in reflex.app until the test ends.

    Yields:
        A function taking the name and the class to put in its place.
    """
    import reflex.app

    with pytest.MonkeyPatch.context() as patch:
        # In the module's dict: setattr's undo would store a lazily resolved class.
        yield lambda name, cls: patch.setitem(vars(reflex.app), name, cls)
    # A Socket.IO name left in the module would shadow its lazy __getattr__.
    assert vars(reflex.app).keys() & reflex.app._SOCKETIO_EXPORTS.keys() == set()


@pytest.mark.parametrize(
    ("transport", "name"),
    [("socketio", "EventNamespace"), ("websocket", "WebsocketEventNamespace")],
)
def test_a_replaced_event_namespace_class_is_used(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
    replace_in_reflex_app: Callable[[str, type], None],
    transport: str,
    name: str,
):
    """An app can substitute its own namespace class for either transport."""
    import reflex.app

    class AuthorizingNamespace(getattr(reflex.app, name)):
        """A namespace an app customized."""

    replace_in_reflex_app(name, AuthorizingNamespace)
    monkeypatch.setenv("REFLEX_TRANSPORT", transport)

    assert isinstance(App(enable_state=True).event_namespace, AuthorizingNamespace)


@pytest.mark.parametrize(
    ("override", "deprecated"),
    [(None, False), ("handle_event", False), ("on_event", True)],
)
def test_overriding_on_event_is_deprecated(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
    replace_in_reflex_app: Callable[[str, type], None],
    mocker,
    override: str | None,
    deprecated: bool,
):
    """An app overriding on_event is pointed to handle_event, which both transports run."""
    from reflex.socketio_namespace import EventNamespace

    class TenantNamespace(EventNamespace):
        async def handle_event(self, sid, data, asgi_scope):
            await super().handle_event(sid, data, asgi_scope)

    class AuditingNamespace(EventNamespace):
        async def on_event(self, sid, data):
            await super().on_event(sid, data)

    namespace_classes = {
        None: EventNamespace,
        "handle_event": TenantNamespace,
        "on_event": AuditingNamespace,
    }
    deprecate = mocker.patch("reflex.app.console.deprecate")
    replace_in_reflex_app("EventNamespace", namespace_classes[override])
    monkeypatch.setenv("REFLEX_TRANSPORT", "socketio")

    App(enable_state=True)

    assert [call.kwargs["feature_name"] for call in deprecate.call_args_list] == (
        ["Overriding EventNamespace.on_event"] if deprecated else []
    )


@pytest.mark.asyncio
async def test_a_handle_event_override_sees_every_event(
    namespace_app: Mock, boot_event: dict[str, Any]
):
    """A handle_event override sees the hydrate on connect and every later event."""
    seen: list[str] = []

    class TenantNamespace(WebsocketEventNamespace):
        async def handle_event(self, sid, data, asgi_scope):
            seen.append(data["name"])
            await super().handle_event(sid, data, asgi_scope)

    click = {"name": "state.on_click", "payload": {}, "router_data": {}}
    await serve(
        TenantNamespace("/_event", namespace_app),
        [CONNECT_MESSAGE, {"event": boot_event, "token": "tok1"}],
        ["event", click],
        connect=False,
    )

    assert seen == ["state.hydrate_and_load", "state.on_click"]


@pytest.mark.asyncio
async def test_emit_without_a_recipient_reaches_every_session(
    namespace: WebsocketEventNamespace,
):
    """Like Socket.IO's, an emit addressed to nobody in particular broadcasts."""
    first, second = FakeWebSocket(), FakeWebSocket()
    namespace._connections["sid1"] = _Connection(first)  # pyright: ignore[reportArgumentType]
    namespace._connections["sid2"] = _Connection(second)  # pyright: ignore[reportArgumentType]

    await namespace.emit("custom", {"n": 1})
    await _drain_tasks()
    for connection in namespace._connections.values():
        connection.stop()

    assert first.sent == second.sent == [["custom", {"n": 1}]]


@pytest.mark.asyncio
async def test_a_lone_surrogate_is_sent_as_an_escape(
    namespace: WebsocketEventNamespace,
):
    """A frame stays valid UTF-8 when state holds an unpaired surrogate.

    A non-UTF-8 file name decodes to one; written raw, the frame either fails
    to send or arrives empty, and the update is silently lost.
    """
    websocket = FakeWebSocket()
    namespace._connections["sid1"] = _Connection(websocket)  # pyright: ignore[reportArgumentType]

    await namespace.emit("event", {"file": "bad\udcffname"}, to="sid1")
    await _drain_tasks()
    namespace._connections["sid1"].stop()

    (text,) = websocket.raw_sent
    text.encode()
    assert json.loads(text) == ["event", {"file": "bad\udcffname"}]


def test_protocol_message_names_match_the_client():
    """The client speaks the same protocol message names as the server.

    Both ends declare these independently, and a rename on one side is
    invisible until a browser fails to connect: the client would never
    answer a heartbeat, so every session would be dropped on ping timeout.
    """
    declarations = dict(
        re.findall(
            r'^const (\w+_MESSAGE) = "([^"]+)";$',
            WEBSOCKET_JS_TEMPLATE.read_text(),
            re.MULTILINE,
        )
    )

    assert declarations == {
        "CONNECT_MESSAGE": CONNECT_MESSAGE,
        "HANDSHAKE_MESSAGE": HANDSHAKE_MESSAGE,
        "PING_MESSAGE": PING_MESSAGE,
        "PONG_MESSAGE": PONG_MESSAGE,
        "OPEN_MESSAGE": OPEN_MESSAGE,
        "OPENED_MESSAGE": OPENED_MESSAGE,
        "CHANNEL_ERROR_MESSAGE": CHANNEL_ERROR_MESSAGE,
    }
    # CLOSE_MESSAGE is missing on purpose: a browser handle is shared by every
    # component that asks for the channel, so it never closes one by itself and
    # the backend frees the session on disconnect.
    assert "CLOSE_MESSAGE" not in declarations


class RecordingChannel(Channel):
    """A channel that records what the transport hands it."""

    name = "probe"

    def __init__(self, accepts_binary: bool = False):
        """Initialize the channel, recording opens, messages and closes."""
        type(self).accepts_binary = accepts_binary
        super().__init__()
        self.opened: list[ChannelSession] = []
        self.closed: list[ChannelSession] = []
        self.messages: list[tuple[str, Any, list[bytes]]] = []

    async def on_open(self, session: ChannelSession) -> None:
        """Record the opened session."""
        self.opened.append(session)

    async def on_message(
        self, session: ChannelSession, event: str, data: Any, buffers: list[bytes]
    ) -> None:
        """Record the message and answer an echo."""
        self.messages.append((event, data, buffers))
        await session.send("echo", data, buffers)

    async def on_close(self, session: ChannelSession) -> None:
        """Record the closed session."""
        self.closed.append(session)


@pytest.fixture
def probe_channel(namespace_app: Mock) -> RecordingChannel:
    """A recording channel the mock app serves as "probe".

    Returns:
        The channel.
    """
    channel = RecordingChannel()
    namespace_app._channels = {"probe": channel}
    return channel


def channel_frames(websocket: FakeWebSocket, channel: str = "probe") -> list[Any]:
    """Text frames the server sent on a channel.

    Args:
        websocket: The fake websocket.
        channel: The channel name.

    Returns:
        The matching frames.
    """
    return [
        frame
        for frame in websocket.sent
        if isinstance(frame, list) and len(frame) > 2 and frame[2] == channel
    ]


def test_channel_frame_round_trip():
    """A binary frame decodes to the values it was built from."""
    buffers = [b"\x01\x02\x03", b"", bytes(range(16))]
    frame = encode_channel_frame("payload", {"fig": "f1"}, "probe", buffers)
    assert decode_channel_frame(frame) == ("payload", {"fig": "f1"}, "probe", buffers)


def test_channel_frame_aligns_attachments():
    """Every attachment starts on an 8-byte boundary, whatever the header size."""
    for name_length in range(1, 24):
        frame = encode_channel_frame(
            "e", {"pad": "x" * name_length}, "probe", [b"\x01" * 3, b"\x02" * 5]
        )
        offsets = []
        offset = 4 + int.from_bytes(frame[:4], "little")
        for length in (3, 5):
            offset += -offset % 8
            offsets.append(offset)
            offset += length
        assert all(candidate % 8 == 0 for candidate in offsets)
        assert frame[offsets[0] : offsets[0] + 3] == b"\x01" * 3
        assert frame[offsets[1] : offsets[1] + 5] == b"\x02" * 5


@pytest.mark.parametrize(
    "frame",
    [
        b"",
        b"\x02\x00",
        (255).to_bytes(4, "little") + b'["e",null,"c",[]]',
        (17).to_bytes(4, "little") + b'["e",null,"c",42]',
        (18).to_bytes(4, "little") + b'["e",null,"c",[1]]',
        (21).to_bytes(4, "little") + b'["e",null,"c",[-1]]xx',
        (17).to_bytes(4, "little") + b'{"not": "a list"}',
        (11).to_bytes(4, "little") + b"not json at all",
    ],
)
def test_malformed_channel_frame_is_rejected(frame: bytes):
    """A frame that does not follow the binary format raises."""
    with pytest.raises(ValueError):
        decode_channel_frame(frame)


def test_channel_frame_rejects_too_many_attachments():
    """A frame declaring more attachments than the cap raises."""
    header = json.dumps(["e", None, "c", [0] * (MAX_MESSAGE_BUFFERS + 1)]).encode()
    with pytest.raises(ValueError) as exc_info:
        decode_channel_frame(len(header).to_bytes(4, "little") + header)
    assert str(exc_info.value) == (
        f"Binary frame carries more than {MAX_MESSAGE_BUFFERS} attachments."
    )


@pytest.mark.asyncio
async def test_channel_open_and_message(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    probe_channel: RecordingChannel,
):
    """Opening a channel answers _opened and routes messages to the channel."""
    websocket = await serve(
        namespace, [OPEN_MESSAGE, None, "probe"], ["sub", {"fig": "f1"}, "probe"]
    )

    assert channel_frames(websocket)[0] == [OPENED_MESSAGE, None, "probe"]
    assert [session.client_token for session in probe_channel.opened] == ["tok1"]
    assert probe_channel.messages == [("sub", {"fig": "f1"}, [])]
    assert ["echo", {"fig": "f1"}, "probe"] in websocket.sent
    # The disconnect closed the session again.
    assert probe_channel.closed == probe_channel.opened


@pytest.mark.asyncio
async def test_channel_unknown_name_reports_error(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """Opening a channel the backend does not serve answers _error."""
    namespace_app._channels = {}
    websocket = await serve(namespace, [OPEN_MESSAGE, None, "nope"])

    error = channel_frames(websocket, "nope")[0]
    assert error[0] == CHANNEL_ERROR_MESSAGE
    assert error[1]["code"] == "unknown_channel"


@pytest.mark.asyncio
async def test_channel_message_before_open_reports_error(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    probe_channel: RecordingChannel,
):
    """A message for an unopened channel answers _error and is not dispatched."""
    websocket = await serve(namespace, ["sub", {}, "probe"])

    assert channel_frames(websocket)[0][1]["code"] == "channel_not_open"
    assert probe_channel.messages == []


@pytest.mark.asyncio
async def test_channel_close_ends_the_session(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    probe_channel: RecordingChannel,
):
    """A _close frame runs on_close and stops dispatching to the channel."""
    websocket = await serve(
        namespace,
        [OPEN_MESSAGE, None, "probe"],
        [CLOSE_MESSAGE, None, "probe"],
        ["sub", {}, "probe"],
    )

    assert len(probe_channel.closed) == 1
    assert probe_channel.messages == []
    assert channel_frames(websocket)[-1][1]["code"] == "channel_not_open"


@pytest.mark.asyncio
async def test_channel_binary_message_round_trip(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """A binary frame reaches a channel that accepts binary, and echoes back."""
    channel = RecordingChannel(accepts_binary=True)
    namespace_app._channels = {"probe": channel}
    websocket = await serve(
        namespace,
        [OPEN_MESSAGE, None, "probe"],
        encode_channel_frame("push", {"n": 2}, "probe", [b"\x00\x01", b"\x02"]),
    )

    assert channel.messages == [("push", {"n": 2}, [b"\x00\x01", b"\x02"])]
    echoed = [frame for frame in websocket.sent if isinstance(frame, bytes)]
    assert decode_channel_frame(echoed[0]) == (
        "echo",
        {"n": 2},
        "probe",
        [b"\x00\x01", b"\x02"],
    )


@pytest.mark.asyncio
async def test_channel_binary_rejected_when_not_accepted(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    probe_channel: RecordingChannel,
):
    """Binary attachments to a text-only channel answer _error."""
    websocket = await serve(
        namespace,
        [OPEN_MESSAGE, None, "probe"],
        encode_channel_frame("push", None, "probe", [b"\x00"]),
    )

    assert channel_frames(websocket)[-1][1]["code"] == "binary_not_accepted"
    assert probe_channel.messages == []


@pytest.mark.asyncio
@pytest.mark.parametrize("binary", [False, True])
@pytest.mark.parametrize("event", [*sorted(RESERVED_EVENTS), "_opened", "_error"])
async def test_channel_reserved_inbound_name_is_rejected(
    namespace: WebsocketEventNamespace, namespace_app: Mock, event: str, binary: bool
):
    """A client may not send a message under a reserved name, on either frame kind.

    A handler that relays what it receives would answer such a message with a
    send the channel API refuses, so the name never reaches it.
    """
    channel = RecordingChannel(accepts_binary=True)
    namespace_app._channels = {"probe": channel}
    websocket = await serve(
        namespace,
        [OPEN_MESSAGE, None, "probe"],
        encode_channel_frame(event, {"fig": "f1"}, "probe", [b"\x00"])
        if binary
        else [event, {"fig": "f1"}, "probe"],
    )

    assert channel.messages == []
    assert channel_frames(websocket)[-1][1]["code"] == "reserved_event"
    assert websocket.close_code is None


@pytest.mark.asyncio
async def test_malformed_binary_frame_closes_connection(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    probe_channel: RecordingChannel,
):
    """A binary frame that is not a channel frame closes the connection."""
    websocket = await serve(namespace, b"\xff\xff\xff\xff not a frame")

    assert websocket.close_code == 1002


@pytest.mark.asyncio
async def test_oversize_binary_frame_closes_connection(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    monkeypatch: pytest.MonkeyPatch,
    probe_channel: RecordingChannel,
):
    """A binary frame over the size limit closes the connection with 1009."""
    monkeypatch.setenv("REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE", "16")
    websocket = await serve(
        namespace, encode_channel_frame("push", None, "probe", [b"\x00" * 64])
    )

    assert websocket.close_code == 1009


@pytest.mark.asyncio
async def test_channel_handler_error_keeps_connection(
    namespace: WebsocketEventNamespace, namespace_app: Mock, caplog
):
    """A channel handler raising is logged without dropping the connection."""
    error = RuntimeError("handler failed")

    class BoomChannel(Channel):
        name = "boom"

        async def on_message(self, session, event, data, buffers) -> None:
            raise error

    namespace_app._channels = {"boom": BoomChannel()}
    websocket = FakeWebSocket()
    with caplog.at_level(logging.ERROR):
        websocket.feed([OPEN_MESSAGE, None, "boom"], ["go", None, "boom"], ["ping"])
        await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
        await _drain_tasks()

    assert websocket.close_code is None
    assert ["ping", "pong"] in websocket.sent
    assert logged_records(caplog, logging.ERROR) == [
        (
            "reflex.event_namespace",
            logging.ERROR,
            "Error handling 'go' on channel 'boom' for session <sid>.",
            error,
        )
    ]


@pytest.mark.asyncio
async def test_channel_frame_with_non_string_name_closes_connection(
    namespace: WebsocketEventNamespace,
):
    """A frame whose channel element is not a string closes the connection."""
    websocket = await serve(namespace, ["sub", None, 42])

    assert websocket.close_code == 1002


NODE = shutil.which("node") or ""

# The client template is copied next to each script, so it is imported by a
# relative specifier. Its "$/" specifiers are a vite alias node cannot resolve,
# so they become file URLs: an absolute Windows path is neither a valid ESM
# specifier nor a valid JS string literal (its separators are escapes).
CLIENT_MODULE = json.dumps("./websocket.mjs")
ALIAS_SPECIFIER_RE = re.compile(r'"\$/([^"]+)"')


def _resolve_alias(match: re.Match[str]) -> str:
    """Rewrite one "$/" specifier to a file URL, adding the extension vite infers.

    Args:
        match: The matched specifier, with the path after "$/" as group 1.

    Returns:
        The file URL as a JS string literal.
    """
    target = WEB_TEMPLATE_ROOT / match[1]
    if not target.suffix:
        target = target.with_suffix(".js")
    return json.dumps(target.as_uri())


def _run_client_script(tmp_path: Path, source: str, *args: str) -> Any:
    """Run a script against the client template, returning the JSON it printed.

    Args:
        tmp_path: Where to write the script.
        source: The script source, importing from CLIENT_MODULE.
        args: Command line arguments for the script.

    Returns:
        The parsed JSON the script wrote to stdout.
    """
    (tmp_path / "websocket.mjs").write_text(
        ALIAS_SPECIFIER_RE.sub(_resolve_alias, WEBSOCKET_JS_TEMPLATE.read_text())
    )
    script = tmp_path / "client.mjs"
    script.write_text(source)
    result = subprocess.run(
        [NODE, str(script), *args], capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_header_values_that_are_not_utf8_are_kept():
    """A header may carry any octets; one that is not UTF-8 must not fail the connection.

    The connection-scoped router data is built from the headers on the first
    event, so a decode error dropped every event the connection sent. UTF-8
    values still decode as before.
    """
    router_data = event_namespace.build_static_router_data(
        "sid1",
        {"headers": [(b"x-raw", b"\xff\xfe"), (b"x-name", "José".encode())]},
    )

    headers = router_data["headers"]
    assert headers["x-raw"] == b"\xff\xfe".decode("latin-1")
    assert headers["x-name"] == "José"


def test_binary_frame_sizes_attachments_in_bytes():
    """An attachment is measured in bytes, whatever its item size.

    ``len()`` counts items, so an array of doubles would declare an eighth of
    its size and every later attachment would be read from the wrong offset.
    """
    doubles = array.array("d", [1.0, 2.0])
    frame = encode_channel_frame("rows", None, "probe", [doubles, b"SECOND!!"])

    assert decode_channel_frame(frame)[3] == [doubles.tobytes(), b"SECOND!!"]


@pytest.mark.skipif(not NODE, reason="Requires node to run the client codec")
def test_binary_frame_codec_matches_the_client(tmp_path: Path):
    """Both ends agree on the binary frame layout, both ways.

    The layout (header length, padding, alignment) is implemented twice, and a
    disagreement would only surface as an unreadable payload in a browser.
    """
    buffers = [b"\x01\x02\x03", b"", bytes(range(24))]
    frame = encode_channel_frame("payload", {"fig": "f1", "n": 3}, "probe", buffers)
    decoded = _run_client_script(
        tmp_path,
        f"""
import {{ encodeChannelFrame, decodeChannelFrame }} from {CLIENT_MODULE};

const fromPython = Uint8Array.from(Buffer.from(process.argv[2], "base64"));
const [event, data, channel, buffers] = decodeChannelFrame(fromPython.buffer);
const encoded = encodeChannelFrame(event, data, channel, buffers);
console.log(JSON.stringify({{
    event,
    data,
    channel,
    lengths: buffers.map((b) => b.byteLength),
    // Every attachment must be readable as a typed array in place.
    aligned: buffers.every((b) => b.byteOffset % 8 === 0),
    encoded: Buffer.from(encoded).toString("base64"),
}}));
""",
        base64.b64encode(frame).decode(),
    )

    assert decoded["event"] == "payload"
    assert decoded["data"] == {"fig": "f1", "n": 3}
    assert decoded["channel"] == "probe"
    assert decoded["lengths"] == [len(buffer) for buffer in buffers]
    assert decoded["aligned"]
    # The frame the client built decodes back to the same message.
    assert decode_channel_frame(base64.b64decode(decoded["encoded"])) == (
        "payload",
        {"fig": "f1", "n": 3},
        "probe",
        buffers,
    )


@pytest.mark.asyncio
async def test_repeated_channel_open_reuses_the_session(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """Opening an already-open channel answers again without a second session.

    A second session would keep the first one's room membership alive with
    nothing left to close it.
    """

    class RoomChannel(RecordingChannel):
        name = "probe"

        async def on_open(self, session: ChannelSession) -> None:
            """Join a room so an orphaned session would be observable."""
            await super().on_open(session)
            session.join("all")

    channel = RoomChannel()
    namespace_app._channels = {"probe": channel}
    websocket = await serve(
        namespace, [OPEN_MESSAGE, None, "probe"], [OPEN_MESSAGE, None, "probe"]
    )

    assert len(channel.opened) == 1
    assert [frame[0] for frame in channel_frames(websocket)] == [
        OPENED_MESSAGE,
        OPENED_MESSAGE,
    ]
    # The disconnect left nothing behind.
    assert channel._rooms == {}
    assert channel._sessions == {}


@pytest.mark.asyncio
async def test_interrupted_teardown_still_unlinks_the_token(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """Token cleanup starts before any teardown await can be interrupted.

    Server shutdown cancels the connection task, and an await in the teardown
    path raises again inside a cancelled scope. A token left linked would make
    the client's reconnect look like a duplicate tab.
    """

    class StallingChannel(RecordingChannel):
        name = "probe"

        async def on_close(self, session: ChannelSession) -> None:
            """Fail the way a cancelled cleanup await would."""
            raise asyncio.CancelledError

    namespace_app._channels = {"probe": StallingChannel()}
    websocket = FakeWebSocket()
    websocket.feed([OPEN_MESSAGE, None, "probe"])
    with pytest.raises(asyncio.CancelledError):
        await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()

    assert "tok1" not in namespace.token_to_sid


@pytest.mark.asyncio
async def test_interrupted_open_leaves_no_session_behind(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """A session interrupted inside on_open is still cleaned up on disconnect.

    on_open may already have joined rooms, so a session the transport never
    recorded would stay reachable by fan-out with nothing left to close it.
    """

    class InterruptedChannel(RecordingChannel):
        name = "probe"

        async def on_open(self, session: ChannelSession) -> None:
            """Join a room, then fail the way a cancellation would."""
            session.join("all")
            raise asyncio.CancelledError

    channel = InterruptedChannel()
    namespace_app._channels = {"probe": channel}
    websocket = FakeWebSocket()
    websocket.feed([OPEN_MESSAGE, None, "probe"])
    with pytest.raises(asyncio.CancelledError):
        await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()

    assert channel._rooms == {}
    assert channel._sessions == {}


@pytest.mark.asyncio
async def test_disconnect_marks_the_session_closed(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    probe_channel: RecordingChannel,
):
    """The session a channel holds reports the disconnect to its handlers."""
    await serve(namespace, [OPEN_MESSAGE, None, "probe"])

    assert [session.open for session in probe_channel.opened] == [False]


@pytest.mark.asyncio
async def test_deeply_nested_frame_closes_connection(
    namespace: WebsocketEventNamespace,
):
    """A frame the JSON decoder cannot recurse through closes the connection.

    Deep nesting exhausts the decoder's stack instead of failing to parse, and
    a RecursionError escaping the receive loop would drop the session with a
    traceback rather than a protocol close.
    """
    depth = sys.getrecursionlimit() * 200
    websocket = await serve(namespace, "[" * depth + "]" * depth)

    assert websocket.close_code == 1002


def test_decoding_a_too_deeply_nested_header_is_a_value_error(mocker):
    """A header the decoder cannot recurse through fails like any bad frame.

    Callers handle malformed frames by catching ValueError; that the decoder
    signals deep nesting with RecursionError is its own business, and the
    header size cap makes how deep is too deep interpreter-specific, so the
    failure is simulated rather than provoked.
    """
    # Only this module's reference to json, so nothing else loses its decoder.
    mocker.patch.object(
        event_namespace,
        "json",
        SimpleNamespace(loads=Mock(side_effect=RecursionError("too deep"))),
    )
    frame = encode_channel_frame("push", None, "probe", [b"\x00"])

    with pytest.raises(ValueError) as exc_info:
        decode_channel_frame(frame)
    assert str(exc_info.value) == "Binary frame header is nested too deeply."


@pytest.mark.asyncio
async def test_handshake_advertises_the_message_limit(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """The client needs the inbound limit to refuse an oversized frame itself."""
    monkeypatch.setenv("REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE", "4096")
    websocket = FakeWebSocket()
    websocket.feed()

    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()

    assert websocket.sent[0][1]["max_message_size"] == 4096


@pytest.mark.asyncio
async def test_a_room_broadcast_serializes_one_frame_for_every_member(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """Fan-out costs one encode and one buffer, not one per recipient."""
    channel = RecordingChannel(accepts_binary=True)
    sent: list[tuple[str, Any]] = []
    encodes = 0
    real_encode = event_namespace.encode_channel_frame

    def counting_encode(*args: Any) -> bytes:
        nonlocal encodes
        encodes += 1
        return real_encode(*args)

    def record(sids: Iterable[str], payload: Any, label: str) -> bool:
        # Stands in for queueing the frame on each client's connection.
        sent.extend((sid, payload) for sid in sids)
        return True

    monkeypatch.setattr(event_namespace, "encode_channel_frame", counting_encode)
    monkeypatch.setattr(namespace, "_deliver", record)
    for sid in ("sid1", "sid2", "sid3"):
        namespace._token_manager.sid_to_token[sid] = "tok"
        channel.open_session(sid, "tok", namespace._send_channel_message).join("fig:1")

    await channel.send_to_room("fig:1", "frame", {"seq": 1}, [b"\x00" * 32])

    assert encodes == 1
    assert len(sent) == 3
    assert {to for to, _ in sent} == {"sid1", "sid2", "sid3"}
    # The same buffer reached all three, rather than a copy each.
    assert sent[0][1] is sent[1][1] is sent[2][1]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "send",
    [
        pytest.param(
            lambda channel, session: channel.send_to_room("all", "news"), id="room"
        ),
        pytest.param(
            lambda channel, session: channel.send_to_token("tok1", "news"), id="token"
        ),
        pytest.param(lambda channel, session: session.send("news"), id="session"),
    ],
)
async def test_a_session_whose_token_moved_is_closed_instead_of_sent_to(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    send: Callable[[Channel, ChannelSession], Awaitable[Any]],
):
    """Channel messages stop at a socket whose token another instance claimed.

    The claim drops this socket's token link but not the connection, so until
    the socket sent another frame, its channel sessions kept receiving room
    broadcasts, token sends and session sends.
    """
    opened = asyncio.Event()

    class RoomChannel(RecordingChannel):
        name = "probe"

        async def on_open(self, session: ChannelSession) -> None:
            """Join a room and signal the open."""
            await super().on_open(session)
            session.join("all")
            opened.set()

    channel = RoomChannel()
    namespace_app._channels = {"probe": channel}
    websocket = FakeWebSocket()
    websocket.feed([OPEN_MESSAGE, None, "probe"], disconnect=False)
    serving = asyncio.create_task(namespace.handle_websocket(websocket))  # pyright: ignore[reportArgumentType]
    await asyncio.wait_for(opened.wait(), 1)
    # What RedisTokenManager does on adopting another instance's record.
    sid = namespace.token_to_sid["tok1"]
    namespace._token_manager.token_to_socket["tok1"] = SocketRecord(
        instance_id="other-instance", sid="other-sid"
    )
    del namespace._token_manager.sid_to_token[sid]

    await send(channel, channel.opened[0])
    await _drain_tasks()

    assert "news" not in [frame[0] for frame in channel_frames(websocket)]
    await asyncio.wait_for(serving, 1)
    assert websocket.close_code == 1008
    # The teardown forgot the stale session and its rooms.
    assert channel.closed == channel.opened
    assert channel._rooms == {}


@pytest.mark.asyncio
async def test_send_to_token_reports_a_socket_whose_token_moved_as_a_miss(
    namespace: WebsocketEventNamespace,
):
    """A token send reaching only a socket whose token moved reports no delivery.

    The move drops the socket's token link before its teardown forgets the
    channel session, so the channel still finds the session; the caller has to
    learn that nothing was sent to take another delivery path.
    """
    channel = RecordingChannel()
    live, moved = FakeWebSocket(), FakeWebSocket()
    namespace._connections["live"] = _Connection(live)  # pyright: ignore[reportArgumentType]
    namespace._connections["moved"] = _Connection(moved)  # pyright: ignore[reportArgumentType]
    # The moved socket keeps its connection but has no token link.
    namespace._token_manager.sid_to_token["live"] = "tok-live"
    channel.open_session("live", "tok-live", namespace._send_channel_message)
    channel.open_session("moved", "tok-moved", namespace._send_channel_message)

    assert await channel.send_to_token("tok-live", "news") is True
    assert await channel.send_to_token("tok-moved", "news") is False
    await _drain_tasks()
    for connection in namespace._connections.values():
        connection.stop()

    assert channel_frames(live) == [["news", None, "probe"]]
    assert channel_frames(moved) == []
    assert namespace._connections["moved"].close_code == 1008


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("send", "sent_to_new"),
    [
        pytest.param(
            lambda channel, session: channel.send_to_room("all", "news"),
            [["news", None, "probe"]],
            id="room",
        ),
        pytest.param(
            lambda channel, session: channel.send_to_token("tok1", "news"),
            [],
            id="token",
        ),
        pytest.param(lambda channel, session: session.send("news"), [], id="session"),
    ],
)
async def test_a_socket_keeps_its_token_and_channel_messages_once_its_record_lapsed(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    mocker: MockerFixture,
    send: Callable[[Channel, ChannelSession], Awaitable[Any]],
    sent_to_new: list[Any],
):
    """A tab duplicated after the token's redis record lapsed gets a token of its own.

    The socket holding the token keeps it, as while the record exists, so it
    goes on receiving the token's channel messages. Taken over, the token
    closed that socket with 1008 and the tab reconnected under a new token,
    without the state it had.
    """

    class RoomChannel(RecordingChannel):
        name = "probe"

        async def on_open(self, session: ChannelSession) -> None:
            """Join a room."""
            await super().on_open(session)
            session.join("all")

    channel = RoomChannel()
    namespace_app._channels = {"probe": channel}
    manager = namespace._token_manager = RedisTokenManager(mock_redis())
    mocker.patch.object(manager, "ensure_lost_and_found_subscribed", AsyncMock())
    # Nothing restores the record, as before a renewal or the notification.
    mocker.patch.object(manager, "_ensure_socket_record_task")
    mocker.patch.object(manager, "_ensure_socket_record_renewal")
    old, new = FakeWebSocket(), FakeWebSocket()
    old.feed([OPEN_MESSAGE, None, "probe"], disconnect=False)
    serving_old = asyncio.create_task(namespace.handle_websocket(old))  # pyright: ignore[reportArgumentType]
    await _until(lambda: len(channel.opened) == 1)
    await manager.redis.pexpire(manager._get_redis_key("tok1"), 0)
    new.feed([OPEN_MESSAGE, None, "probe"], disconnect=False)
    serving_new = asyncio.create_task(namespace.handle_websocket(new))  # pyright: ignore[reportArgumentType]
    await _until(lambda: len(channel.opened) == 2)
    old_session, new_session = channel.opened
    new_token = namespace.sid_to_token[new_session.sid]
    assert namespace.token_to_sid == {
        "tok1": old_session.sid,
        new_token: new_session.sid,
    }
    assert [frame for frame in new.sent if frame[0] == "new_token"] == [
        ["new_token", new_token]
    ]

    await send(channel, old_session)
    await _drain_tasks()
    old.feed(connect=False)
    new.feed(connect=False)
    await asyncio.wait_for(serving_old, 1)
    await asyncio.wait_for(serving_new, 1)

    opened = [OPENED_MESSAGE, None, "probe"]
    assert channel_frames(old) == [opened, ["news", None, "probe"]]
    assert channel_frames(new) == [opened, *sent_to_new]
    assert old.close_code is None


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["closing", "overflowing", "gone"])
async def test_send_to_token_reports_a_frame_no_connection_took_as_a_miss(
    namespace: WebsocketEventNamespace, monkeypatch: pytest.MonkeyPatch, state: str
):
    """A token send its linked session's connection cannot take reports no delivery.

    The connection may already be closing, close over this very frame, or be
    gone; the frame never reaches the client either way.
    """
    channel = RecordingChannel()
    # The backlog only overflows for a client that stopped reading.
    websocket = StalledWebSocket() if state == "overflowing" else FakeWebSocket()
    connection = _Connection(websocket)  # pyright: ignore[reportArgumentType]
    if state != "gone":
        namespace._connections["sid1"] = connection
    if state == "closing":
        connection.close(1001)
    elif state == "overflowing":
        monkeypatch.setattr(event_namespace, "_MAX_SEND_BACKLOG", 1)
        connection.send("[]")
    namespace._token_manager.sid_to_token["sid1"] = "tok"
    channel.open_session("sid1", "tok", namespace._send_channel_message)

    assert await channel.send_to_token("tok", "news") is False
    await _drain_tasks()
    connection.stop()

    assert channel_frames(websocket) == []


@pytest.mark.asyncio
async def test_a_frame_that_overflows_the_backlog_never_reaches_the_client(
    monkeypatch: pytest.MonkeyPatch,
):
    """A frame whose send reports it unqueued stays off the wire and the backlog.

    The writer runs until teardown stops it, so a client that resumes reading
    in between must not get the frame its sender was told missed it.
    """

    class PausedWebSocket(FakeWebSocket):
        """A peer that stopped reading for now: writes wait until it resumes."""

        def __init__(self):
            """Initialize the fake websocket."""
            super().__init__()
            self.reading = asyncio.Event()

        async def send_text(self, text: str):
            """Record an outgoing frame once the peer reads again."""
            await self.reading.wait()
            await super().send_text(text)

    monkeypatch.setattr(event_namespace, "_MAX_SEND_BACKLOG", 10)
    websocket = PausedWebSocket()
    connection = _Connection(websocket)  # pyright: ignore[reportArgumentType]
    assert connection.send('["a"]') is True
    # The writer takes the first frame and waits on the paused peer.
    await _drain_tasks()
    assert connection.send('["b"]') is True
    assert connection.send('["overflow"]') is False
    assert connection.close_code == 1008
    assert connection._backlog == len('["b"]')

    websocket.reading.set()
    await _drain_tasks()
    connection.stop()

    assert websocket.sent == [["a"], ["b"]]
    assert connection._backlog == 0


@pytest.mark.asyncio
async def test_closing_a_connection_the_heartbeat_already_closed_is_not_an_error(
    namespace: WebsocketEventNamespace,
):
    """A close code decided over a frame may find the socket already gone.

    The heartbeat closes an unresponsive session from its own task, so the
    receive loop's own close can land on a connection starlette has already
    said goodbye on. Teardown still has to finish.
    """
    websocket = FakeWebSocket()
    # No channels, so a binary frame is a close-worthy protocol error.
    websocket.feed(b"\x00")
    websocket.refuse_close = True

    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()

    assert "tok1" not in namespace.token_to_sid


@pytest.mark.asyncio
async def test_handler_error_counters_do_not_outlive_their_sessions(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """Per-session error counters are dropped when the session goes away.

    A close hook runs after the disconnect bookkeeping, so a failing one logs
    through the budget once the counter it uses has already been dropped --
    recreating it for a session that no longer exists.
    """

    class FailingChannel(Channel):
        name = "probe"

        async def on_message(
            self, session: ChannelSession, event: str, data: Any, buffers: list[bytes]
        ) -> None:
            """Accept anything; only the close hook matters here."""

        async def on_close(self, session: ChannelSession) -> None:
            """Fail the way a buggy close hook would.

            Args:
                session: The session being closed.

            Raises:
                RuntimeError: Always.
            """
            message = "boom"
            raise RuntimeError(message)

    namespace_app._channels = {"probe": FailingChannel()}
    for index in range(3):
        websocket = FakeWebSocket(token=f"tok{index}")
        websocket.feed([OPEN_MESSAGE, None, "probe"])
        await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
        await _drain_tasks()

    assert namespace._handler_error_budget.counts == {}


def test_client_limits_match_the_protocol():
    """The client enforces the same caps the backend closes the connection over.

    Both ends declare them independently; a client cap that drifted above the
    backend's would turn a loud local error back into a dropped connection.
    """
    template = WEBSOCKET_JS_TEMPLATE.read_text()

    assert f"const MAX_MESSAGE_BUFFERS = {MAX_MESSAGE_BUFFERS};" in template
    assert f'const MAX_MESSAGE_SIZE_REASON = "{MAX_MESSAGE_SIZE_REASON}";' in template
    reserved = re.search(r"const LIFECYCLE_EVENTS = new Set\(\[([^\]]+)\]\);", template)
    assert reserved is not None
    assert {name.strip().strip('"') for name in reserved.group(1).split(",")} == set(
        RESERVED_EVENTS
    )


@pytest.mark.asyncio
async def test_large_metadata_is_bounded_only_by_the_message_limit(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """Metadata is limited by the frame size, not by a second hidden cap.

    The same metadata sent without attachments travels as a text frame, which
    only the message limit applies to; a binary frame that rejected it would
    close the connection over a payload the client had no way to know was too
    big -- the handshake advertises one limit. Driven through the receive path,
    because that is where such a frame would be turned into a close.
    """
    channel = RecordingChannel(accepts_binary=True)
    namespace_app._channels = {"probe": channel}
    # Far past any header-shaped cap, far under the 1 MB message limit.
    metadata = {"spec": "x" * (128 * 1024)}
    websocket = FakeWebSocket()
    websocket.feed(
        [OPEN_MESSAGE, None, "probe"],
        encode_channel_frame("payload", metadata, "probe", [b"\x00\x01"]),
    )

    await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
    await _drain_tasks()

    assert websocket.close_code is None
    assert channel.messages == [("payload", metadata, [b"\x00\x01"])]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "frame",
    [
        pytest.param(["event", {"name": "state.on_click", "payload": {}}], id="event"),
        pytest.param(["push", {"x": 1}, "probe"], id="channel"),
        pytest.param(None, id="channel-binary"),
    ],
)
async def test_frames_from_a_session_whose_token_went_away_close_it(
    namespace: WebsocketEventNamespace, namespace_app: Mock, caplog, frame: Any
):
    """A session that loses its token mid-connection is closed, whatever it sends.

    The token manager drops the mapping when a token moves to another socket
    or its record goes stale, while that socket stays open. Nothing it sends
    can be served after that: an event has no token to enqueue under, and a
    channel message would keep invoking handlers under a token that has moved
    on. The payload stays out of the log as well -- at warning level, per
    frame, it would be a log flood and an injection vector both.
    """
    channel = RecordingChannel(accepts_binary=True)
    namespace_app._channels = {"probe": channel}
    if frame is None:
        frame = encode_channel_frame(
            "push", {"x": "\n[fake] log line"}, "probe", [b"!"]
        )

    # Not on the frame after the connect frame: that one opens the channel,
    # and losing the token before it is dispatched would close the connection
    # over the open itself, leaving nothing for the frame under test to prove.
    websocket = TokenLosingWebSocket(namespace, 3)
    websocket.feed([OPEN_MESSAGE, None, "probe"], frame)

    # The reflex logger may carry a level of its own; capture below it too.
    with caplog.at_level(logging.DEBUG, logger="reflex"):
        await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
        await _drain_tasks()

    # The channel was open and serving when its token went away.
    assert len(channel.opened) == 1
    assert websocket.close_code == 1008
    namespace_app.event_processor.enqueue.assert_not_awaited()
    assert channel.messages == []
    # Nothing the client sent reached the log, at any level.
    assert logged_records(caplog, logging.DEBUG) == [
        (
            "reflex.event_namespace",
            logging.DEBUG,
            "Closing session <sid>: its token is gone.",
            None,
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("frame", "settled"),
    [
        pytest.param(
            ["result", {"rid": "r1", "json": "1"}],
            [unittest.mock.call("r1", {"rid": "r1", "json": "1"})],
            id="result",
        ),
        pytest.param(
            ["result", {"rid": "r1", "json": "1"}, "probe"],
            [],
            id="channel-message-named-result",
        ),
    ],
)
async def test_a_result_from_a_session_whose_token_went_away_settles_its_call(
    namespace: WebsocketEventNamespace,
    namespace_app: Mock,
    caplog,
    frame: list[Any],
    settled: list[Any],
):
    """A session whose token went away still settles a browser call, then is closed.

    The call went out to the tab before its token moved, and a result settles
    it from any session, as on the Socket.IO transport; dropped, the call
    would wait until it timed out. A channel message named like a result is
    no result, and reaches no channel.
    """
    channel = RecordingChannel()
    namespace_app._channels = {"probe": channel}
    websocket = TokenLosingWebSocket(namespace, 3)

    with caplog.at_level(logging.DEBUG, logger="reflex"):
        await serve(
            namespace, [OPEN_MESSAGE, None, "probe"], frame, websocket=websocket
        )

    assert len(channel.opened) == 1
    resolve = namespace_app.event_processor._browser_calls.resolve
    assert resolve.call_args_list == settled
    assert websocket.close_code == 1008
    assert channel.messages == []
    assert logged_records(caplog, logging.DEBUG) == [
        (
            "reflex.event_namespace",
            logging.DEBUG,
            "Closing session <sid>: its token is gone.",
            None,
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("hook", ["on_open", "on_message", "on_close"])
async def test_a_failing_channel_hook_cannot_flood_the_logs(
    namespace: WebsocketEventNamespace, namespace_app: Mock, caplog, hook: str
):
    """Tracebacks from any handler a client keeps breaking are budgeted.

    The connection survives a raising handler, which is what lets a client
    send the frame again; without a budget each repeat writes another
    traceback, whichever of the three hooks it lands in.
    """

    class BoomChannel(Channel):
        name = "boom"

        async def on_message(self, session, event, data, buffers) -> None:
            """Fail the way a handler meeting unexpected metadata would."""
            if hook == "on_message":
                raise KeyError(data)

        async def on_open(self, session) -> None:
            """Fail while setting the session up."""
            if hook == "on_open":
                raise KeyError(session.sid)

        async def on_close(self, session) -> None:
            """Fail while tearing the session down."""
            if hook == "on_close":
                raise KeyError(session.sid)

    namespace_app._channels = {"boom": BoomChannel()}
    attempts = namespace._MAX_CLIENT_ERRORS_PER_SID * 4
    # Reopening is what a client does after a failed open, and open/close is
    # the only way to reach on_close repeatedly.
    frames: list[Any] = []
    for _ in range(attempts):
        frames.append([OPEN_MESSAGE, None, "boom"])
        if hook == "on_message":
            frames.append(["go", {"n": 1}, "boom"])
        elif hook == "on_close":
            frames.append([CLOSE_MESSAGE, None, "boom"])
    websocket = FakeWebSocket()
    websocket.feed(*frames, ["ping"])

    with caplog.at_level(logging.DEBUG):
        await namespace.handle_websocket(websocket)  # pyright: ignore[reportArgumentType]
        await _drain_tasks()

    tracebacks = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(tracebacks) == namespace._MAX_CLIENT_ERRORS_PER_SID
    assert all(record.exc_info for record in tracebacks)
    # The connection is still serving: a channel bug is not the client's fault.
    assert websocket.close_code is None
    assert ["ping", "pong"] in websocket.sent


def test_decode_asgi_headers():
    """_decode_asgi_headers decodes raw ASGI header pairs into a str dict."""
    assert _decode_asgi_headers([]) == {}
    assert _decode_asgi_headers([
        (b"host", b"example.com"),
        (b"x-forwarded-for", b"10.0.0.1, 10.0.0.2"),
    ]) == {
        "host": "example.com",
        "x-forwarded-for": "10.0.0.1, 10.0.0.2",
    }
    # Repeated cookie fields are joined with "; " (RFC 9113 section 8.2.3).
    assert _decode_asgi_headers([
        (b"cookie", b"a=1"),
        (b"cookie", b"b=2"),
    ]) == {"cookie": "a=1; b=2"}
    # Any other repeated field is joined in order with ", " (RFC 9110 section 5.3).
    assert _decode_asgi_headers([
        (b"x-forwarded-for", b"10.0.0.1"),
        (b"accept", b"text/html"),
        (b"x-forwarded-for", b"10.0.0.2, 10.0.0.3"),
    ]) == {
        "x-forwarded-for": "10.0.0.1, 10.0.0.2, 10.0.0.3",
        "accept": "text/html",
    }
    # Names and values are decoded as UTF-8.
    assert _decode_asgi_headers([(b"x-name", "café".encode())]) == {"x-name": "café"}
    # Octets that are not UTF-8, in a name or a value, decode as Latin-1; the
    # other headers still decode as UTF-8.
    assert _decode_asgi_headers([
        (b"x-\xff", b"a"),
        (b"x-raw", b"\xfe"),
        ("x-café".encode(), "café".encode()),
    ]) == {"x-ÿ": "a", "x-raw": "þ", "x-café": "café"}
    # A repeated field is still joined when one of its values is not UTF-8.
    assert _decode_asgi_headers([
        (b"cookie", b"a=1"),
        (b"cookie", b"b=\xff"),
    ]) == {"cookie": "a=1; b=ÿ"}


def test_static_router_data_keeps_every_repeated_header_field(
    monkeypatch: pytest.MonkeyPatch,
):
    """Repeated cookie and x-forwarded-for fields all reach the router data."""
    monkeypatch.setattr(
        event_namespace, "get_config", lambda: Mock(trusted_proxy_hops=2)
    )
    router_data = event_namespace.build_static_router_data(
        "sid1",
        {
            "headers": [
                (b"cookie", b"sid=1"),
                (b"x-forwarded-for", b"203.0.113.7"),
                (b"cookie", b"other=2"),
                (b"x-forwarded-for", b"10.0.0.2"),
            ],
            "client": ("127.0.0.1", 1234),
        },
    )

    headers = router_data[constants.RouteVar.HEADERS]
    assert headers["cookie"] == "sid=1; other=2"
    assert headers["x-forwarded-for"] == "203.0.113.7, 10.0.0.2"
    # The original client hop comes first, not the proxy that added the second field.
    assert router_data[constants.RouteVar.CLIENT_IP] == "203.0.113.7"
    assert HeaderData.from_router_data(router_data).cookie == "sid=1; other=2"


@pytest.mark.parametrize(
    ("trusted_proxy_hops", "forwarded_for", "peer_ip", "expected_ip"),
    [
        (0, "6.6.6.6, 203.0.113.7", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7", "10.0.0.2", "203.0.113.7"),
        (2, "6.6.6.6, 203.0.113.7, 10.0.0.2", "127.0.0.1", "203.0.113.7"),
        (2, "203.0.113.7", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7:51234", "10.0.0.2", "203.0.113.7"),
        (1, "[2001:db8::1]:443", "10.0.0.2", "2001:db8::1"),
        (1, "[2001:db8::1]", "10.0.0.2", "2001:db8::1"),
        (1, "2001:db8:0:0:0:0:0:1", "10.0.0.2", "2001:db8::1"),
        (1, "6.6.6.6, not an ip <script>", "10.0.0.2", "10.0.0.2"),
        (1, "[2001:db8::1", "10.0.0.2", "10.0.0.2"),
        (1, "[2001:db8::1]junk", "10.0.0.2", "10.0.0.2"),
        (1, "[2001:db8::1]:", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7:garbage", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7:", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7:65536", "10.0.0.2", "10.0.0.2"),
        (1, "[2001:db8::1]:100000", "10.0.0.2", "10.0.0.2"),
        (1, "::ffff:203.0.113.7", "10.0.0.2", "203.0.113.7"),
        (1, "[::ffff:203.0.113.7]:443", "10.0.0.2", "203.0.113.7"),
        (1, "fe80::1%not an ip <script>", "10.0.0.2", "10.0.0.2"),
        (1, "[fe80::1%eth0]:443", "10.0.0.2", "10.0.0.2"),
    ],
)
def test_static_router_data_resolves_client_ip_from_trusted_proxy_hops(
    monkeypatch: pytest.MonkeyPatch,
    trusted_proxy_hops: int,
    forwarded_for: str,
    peer_ip: str,
    expected_ip: str,
):
    """Only configured rightmost forwarded hops determine the client IP."""
    monkeypatch.setattr(
        event_namespace,
        "get_config",
        lambda: Mock(trusted_proxy_hops=trusted_proxy_hops),
    )
    router_data = event_namespace.build_static_router_data(
        "sid1",
        {
            "headers": [(b"x-forwarded-for", forwarded_for.encode())],
            "client": (peer_ip, 1234),
        },
    )

    assert router_data[constants.RouteVar.CLIENT_IP] == expected_ip


def test_static_router_data_logs_ignored_forwarded_client_ip(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """A forwarded entry that is not an IP address is logged and ignored."""
    monkeypatch.setattr(
        event_namespace, "get_config", lambda: Mock(trusted_proxy_hops=1)
    )
    with caplog.at_level(logging.DEBUG, logger=event_namespace.__name__):
        router_data = event_namespace.build_static_router_data(
            "sid1",
            {
                "headers": [(b"x-forwarded-for", b"not an ip <script>")],
                "client": ("10.0.0.2", 1234),
            },
        )

    assert router_data[constants.RouteVar.CLIENT_IP] == "10.0.0.2"
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == event_namespace.__name__ and record.levelno == logging.DEBUG
    ] == ["Ignoring X-Forwarded-For entry 'not an ip <script>': not an IP address."]


@pytest.mark.asyncio
@pytest.mark.parametrize("owner", ["current", "replacement", "remote", "missing"])
async def test_disconnect_only_cancels_current_local_socket(
    namespace: WebsocketEventNamespace, namespace_app: Mock, owner: str
):
    """A stale disconnect must not cancel a replacement connection's page load.

    Args:
        namespace: The namespace.
        namespace_app: The mock app it serves.
        owner: The socket currently owning the client token.
    """
    manager = namespace._token_manager
    manager.sid_to_token["old-sid"] = "token"
    if owner != "missing":
        manager.token_to_socket["token"] = SocketRecord(
            instance_id="remote" if owner == "remote" else manager.instance_id,
            sid="new-sid" if owner == "replacement" else "old-sid",
        )
    manager.disconnect_token = AsyncMock()
    cleanup = namespace.handle_disconnect("old-sid")
    assert cleanup is not None
    await cleanup
    cancel = namespace_app._event_processor._on_disconnect
    if owner == "current":
        cancel.assert_called_once_with("token")
    else:
        cancel.assert_not_called()
    assert namespace.handle_disconnect("unknown-sid") is None


@pytest.mark.asyncio
async def test_browser_calls_follow_the_page_and_results_of_a_session(
    namespace: WebsocketEventNamespace, namespace_app: Mock
):
    """A session reports the page load it connects from and the results its scripts return.

    The browser calls of its token learn of the page as the session connects and
    leave their grace period once it is accepted; a result frame settles a call
    by its request id, and a malformed one is dropped.
    """
    namespace_app._event_processor = namespace_app.event_processor
    calls = namespace_app.event_processor._browser_calls
    outcome = {"rid": "r1", "json": "1"}
    await serve(
        namespace,
        [CONNECT_MESSAGE, {"page": "p1", "token": "tok1"}],
        ["result", outcome],
        ["result", {"rid": 1}],
        connect=False,
    )

    calls.connecting.assert_called_once_with("tok1", "p1", None)
    calls.connected.assert_called_once_with("tok1")
    calls.resolve.assert_called_once_with("r1", outcome)
    assert namespace._sid_pages == {}


@pytest.mark.asyncio
async def test_link_token_to_sid_records_the_connecting_identity(
    namespace: WebsocketEventNamespace,
    linked_state: Mock,
    monkeypatch: pytest.MonkeyPatch,
):
    """The session var carries the token the state was loaded under.

    Duplicate-token handling hands back a fresh token, and the state is loaded
    under it. Leaving `rx_router_session.client_token` empty until the first
    event would let anything reading it in between -- a background task, a
    shared-state link -- address the wrong state tree.
    """
    state = linked_state

    # No duplicate: the connecting token is recorded.
    await namespace.link_token_to_sid("sid1", "tok1")
    assert state.router_data[constants.RouteVar.CLIENT_TOKEN] == "tok1"
    assert state.rx_router_session.client_token == "tok1"
    assert state.rx_router_session.session_id == "sid1"

    # Duplicate: the *new* token is recorded, not the one the client sent.
    monkeypatch.setattr(
        namespace._token_manager,
        "link_token_to_sid",
        AsyncMock(return_value="a-fresh-token"),
    )
    await namespace.link_token_to_sid("sid2", "tok1")
    assert state.router_data[constants.RouteVar.CLIENT_TOKEN] == "a-fresh-token"
    assert state.rx_router_session.client_token == "a-fresh-token"
    assert state.rx_router_session.session_id == "sid2"


def test_client_error_constants_match_frontend():
    """The socket event and error types are duplicated as literals in the client.

    Nothing at runtime keeps the definitions in sync, so pin them here.
    """
    assert (
        "export const HYDRATION_PAYLOAD_TOO_LARGE = "
        f'"{constants.ClientErrorType.HYDRATION_PAYLOAD_TOO_LARGE}";'
        in WEBSOCKET_JS_TEMPLATE.read_text()
    )
    state_js = (WEB_TEMPLATE_ROOT / "utils/state.js").read_text()
    assert (
        f'const CLIENT_ERROR_EVENT = "{constants.SocketEvent.CLIENT_ERROR}"' in state_js
    )
    assert (
        f'const ERROR_TYPE_DISPATCH_MISSING = "{constants.ClientErrorType.DISPATCH_MISSING}"'
        in state_js
    )
    assert (
        f'const ERROR_TYPE_STATE_UPDATE = "{constants.ClientErrorType.STATE_UPDATE}"'
        in state_js
    )
