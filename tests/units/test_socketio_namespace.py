"""Tests for the Socket.IO event transport in reflex/socketio_namespace.py."""

import asyncio
import contextlib
import logging
import re
import unittest.mock
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any, cast
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio
from engineio import packet as engineio_packet
from engineio.async_socket import AsyncSocket
from pytest_mock import MockerFixture
from reflex_base import constants, otel
from reflex_base.constants import Templates
from reflex_base.event import Event
from reflex_base.event.context import EventContext
from reflex_base.event.processor import EventProcessor
from reflex_base.event.processor.browser_calls import ClientToken, PageId, RequestId
from reflex_base.registry import RegistrationContext
from reflex_base.session import SHARED_TOKEN_PREFIX, SessionTokenManager
from reflex_base.state.token import BaseStateToken
from reflex_base.utils import exceptions, format
from socketio import ASGIApp as EngineIOApp
from socketio import AsyncServer

import reflex as rx
from reflex.app import App
from reflex.event_namespace import BaseEventNamespace, _SocketSession
from reflex.istate.manager.memory import StateManagerMemory
from reflex.session_middleware import SessionMiddleware
from reflex.socketio_namespace import (
    EventNamespace,
    _DrainOversizedBodyMiddleware,
    _guard_packet_dispatch,
    _sio_dumps,
    _sio_loads,
)
from reflex.state import State, StateUpdate
from reflex.utils.token_manager import LocalTokenManager, SocketRecord, TokenManager

from .conftest import logged_records, metric_points
from .reflex_base.event.processor.test_browser_calls import PAGE_REPLACED


@pytest.fixture
def namespace(namespace_app: Mock) -> EventNamespace:
    """A namespace serving the mock app.

    Returns:
        The namespace.
    """
    return EventNamespace("/_event", namespace_app)


@pytest.mark.asyncio
async def test_connect_with_token_is_accepted(namespace: EventNamespace):
    """A client that authenticates keeps its connection and its ASGI scope."""
    scope = {"type": "websocket", "headers": []}
    accepted = await namespace.on_connect(
        "sid1", {"asgi.scope": scope}, {"token": "tok1"}
    )

    assert accepted is not False
    assert namespace.sid_to_token["sid1"] == "tok1"
    assert namespace._scopes["sid1"] is scope


@pytest.mark.asyncio
async def test_connect_without_token_gets_one_from_the_server(
    namespace: EventNamespace,
):
    """A tab with no saved token connects, and the server assigns it one."""
    emit = namespace.emit = AsyncMock()
    accepted = await namespace.on_connect("sid1", {"asgi.scope": {"type": "websocket"}})

    assert accepted is not False
    token = namespace.sid_to_token["sid1"]
    assert token
    emit.assert_awaited_once_with("new_token", token, to="sid1")


@pytest.mark.asyncio
async def test_a_token_gone_before_the_connect_finished_refuses_it(
    namespace: EventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """A connect whose token moved on while it was handled is refused."""
    handle_connect = namespace.handle_connect

    async def connect_and_lose_the_token(sid: str, *args: Any, **kwargs: Any) -> None:
        await handle_connect(sid, *args, **kwargs)
        # As when another socket takes the token over or its record lapses.
        del namespace._token_manager.sid_to_token[sid]

    monkeypatch.setattr(namespace, "handle_connect", connect_and_lose_the_token)

    assert await namespace.on_connect("sid1", {}, {"token": "tok1"}) is False


@pytest.mark.asyncio
async def test_refused_connect_is_not_counted_as_a_connection(
    namespace: EventNamespace,
    namespace_app: Mock,
    otel_metrics,
    boot_event: dict[str, Any],
):
    """A refused connection leaves the gauge where it was, not one above it."""
    namespace_app.event_processor.enqueue.side_effect = ValueError("bad boot event")
    await namespace.on_connect("sid1", {}, {"event": boot_event, "token": "tok1"})

    (connections,) = metric_points(otel_metrics, otel.METRIC_WEBSOCKET_CONNECTIONS)
    assert connections.value == 0


@pytest.mark.asyncio
async def test_connect_processes_boot_event_from_auth(
    namespace: EventNamespace,
    namespace_app: Mock,
    linked_state: Mock,
    boot_event: dict[str, Any],
):
    """The hydrate event carried in the CONNECT packet is processed on connect.

    As the connection's first event it records the new sid and token on the
    state, so the connect does not load and save the state tree for that; a
    connect without a boot event still does.
    """
    modify_state = namespace_app.state_manager.modify_state
    environ = {"asgi.scope": {"type": "websocket", "headers": []}}

    await namespace.on_connect("sid1", environ, {"event": boot_event, "token": "tok1"})

    token, event = namespace_app.event_processor.enqueue.await_args.args
    assert (token, event.name) == ("tok1", "state.hydrate_and_load")
    modify_state.assert_not_called()

    # Without a boot event nothing is processed, and the connect records the
    # new sid and token on the state itself.
    namespace_app.event_processor.enqueue.reset_mock()
    await namespace.on_connect("sid2", {}, {"token": "tok2"})
    await namespace.on_connect("sid3", {}, {"event": None, "token": "tok3"})
    namespace_app.event_processor.enqueue.assert_not_awaited()
    assert modify_state.call_count == 2
    assert linked_state.router_data[constants.RouteVar.SESSION_ID] == "sid3"
    assert linked_state.router_data[constants.RouteVar.CLIENT_TOKEN] == "tok3"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("environ", "auth", "kept"),
    [
        # The frontend sends the token in the CONNECT auth payload.
        ({}, {"token": "abc"}, True),
        # A URL token next to it is ignored.
        ({"QUERY_STRING": "token=url"}, {"token": "abc"}, True),
        # A token only in the URL is not read: the client gets a new one.
        ({"QUERY_STRING": "EIO=4&token=abc"}, None, False),
        ({"QUERY_STRING": "token=abc"}, {"event": None}, False),
        # A client-supplied token that is not a string is not used.
        ({}, {"token": 123}, False),
    ],
)
async def test_on_connect_reads_token_from_auth_payload(
    event_namespace_with_processor_mock: EventNamespace,
    monkeypatch: pytest.MonkeyPatch,
    environ: dict[str, str],
    auth: dict[str, Any] | None,
    kept: bool,
):
    """The client token comes from the CONNECT auth payload, never the socket URL.

    Warn mode keeps any presented token, so a replaced token means none was read.

    Args:
        event_namespace_with_processor_mock: The event namespace with session support.
        monkeypatch: The pytest monkeypatch fixture.
        environ: The handshake request information.
        auth: The CONNECT auth payload.
        kept: Whether the connect keeps the token "abc" instead of issuing one.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
    event_namespace = event_namespace_with_processor_mock
    sid_to_token: dict[str, str] = {}

    async def link(token: str, sid: str, **kwargs: Any) -> None:  # noqa: RUF029
        sid_to_token[sid] = token

    event_namespace._token_manager = Mock(
        sid_to_token=sid_to_token, link_token_to_sid=AsyncMock(side_effect=link)
    )
    event_namespace.app.state_manager.modify_state = Mock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=Mock(router_data={})))
    )

    await event_namespace.on_connect("new_sid", environ, auth)

    emitted = cast(AsyncMock, event_namespace.emit).await_args_list
    issued = [call.args[1] for call in emitted if call.args[0] == "new_token"]
    assert [call.args[0] for call in emitted] == (
        ["session_token"] if kept else ["new_token", "session_token"]
    )
    event_namespace._token_manager.link_token_to_sid.assert_awaited_once_with(
        "abc" if kept else issued[0],
        "new_sid",
        token_factory=unittest.mock.ANY,
        page="",
    )


@pytest.mark.asyncio
async def test_connect_reports_state_schema_mismatch(
    namespace: EventNamespace,
    namespace_app: Mock,
    caplog: pytest.LogCaptureFixture,
    boot_event: dict[str, Any],
):
    """A frontend compiled for another state tree is told on connect, and still hydrates.

    A schema of no schema's shape is reported as malformed, and its detail at
    debug sanitized and bounded.
    """
    backend, frontend = "0" * 32, "f" * 32
    namespace_app._state = Mock(_to_frontend_schema=Mock(return_value=backend))
    emit = namespace.emit = AsyncMock()

    def report(frontend: str) -> str:
        return (
            f"Frontend state schema {frontend} does not match the backend state "
            f"schema {backend} (1 connect so far)."
        )

    def detail(frontend: str, sid: str) -> str:
        return (
            f"Frontend state schema {frontend} for session {sid} does not match "
            f"the backend state schema {backend}."
        )

    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        await namespace.on_connect(
            "sid1",
            {"asgi.scope": {"headers": []}},
            {"event": boot_event, "state_schema": frontend, "token": "tok1"},
        )

        emit.assert_awaited_once_with(
            "state_mismatch",
            {"backend": backend, "reload_cooldown_ms": 10_000},
            to="sid1",
        )
        token, event = namespace_app.event_processor.enqueue.await_args.args
        assert (token, event.name) == ("tok1", "state.hydrate_and_load")

        await namespace.on_connect(
            "sid2",
            {"asgi.scope": {"headers": []}},
            {
                "event": boot_event,
                "state_schema": "x\nforged line [bold]" + "y" * 500,
                "token": "tok2",
            },
        )
        # Counted with the other malformed one, it is detailed only.
        await namespace.on_connect(
            "sid3",
            {"asgi.scope": {"headers": []}},
            {"event": boot_event, "state_schema": ["no", "hash"], "token": "tok3"},
        )

    assert logged_records(caplog, logging.DEBUG) == [
        ("reflex.event_namespace", logging.DEBUG, detail(frontend, "sid1"), None),
        ("reflex.event_namespace", logging.WARNING, report(frontend), None),
        (
            "reflex.event_namespace",
            logging.DEBUG,
            detail("x forged line \\[bold]" + "y" * 28 + "... (truncated)", "sid2"),
            None,
        ),
        ("reflex.event_namespace", logging.WARNING, report("<malformed>"), None),
        (
            "reflex.event_namespace",
            logging.DEBUG,
            detail("['no', 'hash']", "sid3"),
            None,
        ),
    ]


@pytest.mark.asyncio
async def test_connect_reports_the_first_offered_version(
    namespace: EventNamespace,
    caplog: pytest.LogCaptureFixture,
    boot_event: dict[str, Any],
):
    """The version compared is the first subprotocol offered, as on the plain transport."""
    with caplog.at_level(logging.WARNING, logger="reflex.event_namespace"):
        await namespace.on_connect(
            "sid1",
            {
                "HTTP_SEC_WEBSOCKET_PROTOCOL": "0.0.1, chat",
                "asgi.scope": {
                    "type": "websocket",
                    "headers": [(b"sec-websocket-protocol", b"0.0.1, chat")],
                    "subprotocols": ["0.0.1", "chat"],
                },
            },
            {"event": boot_event, "token": "tok1"},
        )

    assert logged_records(caplog, logging.WARNING) == [
        (
            "reflex.event_namespace",
            logging.WARNING,
            (
                "Frontend version 0.0.1 does not match the backend version "
                f"{constants.Reflex.VERSION} (1 connect so far)."
            ),
            None,
        )
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "auth",
    [
        pytest.param(
            {
                "event": {"name": "state.hydrate_and_load", "payload": {}},
                "state_schema": "same",
                "token": "tok1",
            },
            id="matching",
        ),
        pytest.param(
            {
                "event": {"name": "state.hydrate_and_load", "payload": {}},
                "token": "tok1",
            },
            id="old-frontend",
        ),
        pytest.param(None, id="no-auth"),
    ],
)
async def test_connect_sends_no_mismatch_without_one(
    namespace: EventNamespace,
    namespace_app: Mock,
    linked_state: Mock,
    auth: dict[str, Any] | None,
):
    """A matching or missing frontend schema sends nothing to the client."""
    namespace_app._state._to_frontend_schema = Mock(return_value="same")
    emit = namespace.emit = AsyncMock()

    await namespace.on_connect("sid1", {"asgi.scope": {"headers": []}}, auth)

    # A client without auth only gets a token, never a schema mismatch.
    assert [call.args[0] for call in emit.await_args_list] == (
        [] if auth else ["new_token"]
    )
    assert namespace_app.event_processor.enqueue.await_count == (1 if auth else 0)


@pytest.mark.asyncio
async def test_connect_whose_boot_event_fails_is_refused(
    namespace: EventNamespace,
    namespace_app: Mock,
    otel_metrics,
    caplog,
    boot_event: dict[str, Any],
):
    """A boot event that fails to process refuses the connect and undoes it.

    Raising instead would leave the session registered with Socket.IO yet
    unanswered, so the client would neither hydrate nor retry.
    """
    error = ValueError("bad boot event")
    namespace_app.event_processor.enqueue.side_effect = error
    environ = {"asgi.scope": {"type": "websocket", "headers": []}}

    with caplog.at_level(logging.ERROR, logger="reflex.event_namespace"):
        refused = await namespace.on_connect(
            "sid1", environ, {"event": boot_event, "token": "tok1"}
        )
    # Let the token cleanup task run.
    await asyncio.sleep(0)

    assert refused is False
    assert logged_records(caplog, logging.ERROR) == [
        (
            "reflex.event_namespace",
            logging.ERROR,
            "Error handling the boot event for session sid1.",
            error,
        )
    ]
    assert "sid1" not in namespace.sid_to_token
    assert "tok1" not in namespace.token_to_sid
    assert namespace._scopes == {}
    (connections,) = metric_points(otel_metrics, otel.METRIC_WEBSOCKET_CONNECTIONS)
    assert connections.value == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data", ['{"name": "state.on_click", "payload": {}, "router_data": {}}', 42]
)
async def test_undeserializable_event_disconnects_the_session(
    namespace: EventNamespace, namespace_app: Mock, caplog, data: object
):
    """A malformed event ends the session, as on the plain transport.

    Escaping into python-socketio, the error logged a traceback per frame,
    outside any error budget, and the session stayed open.
    """
    await namespace.on_connect(
        "sid1", {"asgi.scope": {"headers": []}}, {"token": "tok1"}
    )
    namespace.disconnect = AsyncMock()

    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        await namespace.on_event("sid1", data)

    namespace.disconnect.assert_awaited_once_with("sid1")
    namespace_app.event_processor.enqueue.assert_not_awaited()
    assert all(record.levelno <= logging.DEBUG for record in caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("handler", "args"),
    [
        ("on_event", lambda: (_client_event(),)),
        ("on_ping", tuple),
        ("on_session_refresh", tuple),
        ("on_client_error", lambda: ({"error_type": "error", "message": "failed"},)),
    ],
    ids=["event", "ping", "session_refresh", "client_error"],
)
async def test_a_message_from_a_socket_whose_token_moved_closes_its_connection(
    namespace: EventNamespace,
    namespace_app: Mock,
    caplog: pytest.LogCaptureFixture,
    handler: str,
    args: Callable[[], tuple[Any, ...]],
):
    """A socket whose token another socket claimed is closed instead of served.

    As the plain transport closes it with 1008. Closing its engine.io
    connection, unlike a namespace disconnect, which the client does not retry,
    makes the client reconnect, and its token is then a duplicate that gets
    replaced. Only a browser call's result is still taken from it.
    """
    sio = AsyncServer(async_mode="asgi")
    sio.register_namespace(namespace)
    # The asgi server's manager connects asynchronously.
    sid = await cast("Awaitable[str]", sio.manager.connect("eio", "/_event"))
    connection = sio.eio.sockets["eio"] = AsyncSocket(sio.eio, "eio")
    namespace.emit = AsyncMock()

    with caplog.at_level(logging.DEBUG, logger="reflex.socketio_namespace"):
        await getattr(namespace, handler)(sid, *args())

    assert connection.closed
    queued = [connection.queue.get_nowait() for _ in range(connection.queue.qsize())]
    # The close packet for a polling client, and the end of a websocket.
    assert [None if pkt is None else pkt.packet_type for pkt in queued] == [
        engineio_packet.CLOSE,
        None,
    ]
    namespace_app.event_processor.enqueue.assert_not_awaited()
    namespace.emit.assert_not_awaited()
    namespace_app.frontend_exception_handler.assert_not_called()
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == "reflex.socketio_namespace"
    ] == [f"Closing session {sid}: its token is gone."]


@pytest.mark.asyncio
async def test_an_event_naming_no_handler_keeps_the_session(
    namespace: EventNamespace, namespace_app: Mock, caplog: pytest.LogCaptureFixture
):
    """An event no handler is registered for is dropped without ending the session.

    A Socket.IO client the server disconnects does not reconnect on its own,
    so a click on a page left on an older version of the app would end its
    session for good.
    """
    namespace_app._registration_context = RegistrationContext()
    await namespace.on_connect(
        "sid1", {"asgi.scope": {"headers": []}}, {"token": "tok1"}
    )
    namespace.disconnect = AsyncMock()
    namespace.emit = AsyncMock()

    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        await namespace.on_event("sid1", {"name": "state.gone", "payload": {}})
        await namespace.on_event(
            "sid1", {"name": "state.gone", "payload": {}, "id": "r1"}
        )

    namespace.disconnect.assert_not_awaited()
    namespace_app.event_processor.enqueue.assert_not_awaited()
    assert namespace.emit.await_args_list == [
        unittest.mock.call(
            "event",
            StateUpdate(
                results=[
                    {
                        "id": "r1",
                        "error": "KeyError: 'No registered handler found for "
                        "event: state.gone'",
                    }
                ]
            ),
            to="sid1",
        )
    ]
    dropped = (
        "Dropped event state.gone from session sid1: no handler is registered "
        "under that name."
    )
    reported = (
        "Frontend event state.gone names no registered handler and is dropped "
        "(1 event so far). The frontend was likely built for another version "
        "of the app."
    )
    detail = ("reflex.event_namespace", logging.DEBUG, dropped, None)
    report = ("reflex.event_namespace", logging.WARNING, reported, None)
    assert logged_records(caplog, logging.DEBUG) == [detail, report, detail]


@pytest.mark.asyncio
async def test_connect_with_a_malformed_boot_event_is_refused(
    namespace: EventNamespace, namespace_app: Mock, caplog: pytest.LogCaptureFixture
):
    """A boot event that does not deserialize refuses the connect, quietly.

    Disconnecting from inside the connect handler, as a later malformed event
    does, would acknowledge a session that never hydrated. The input is
    client-controlled, so it is logged at debug level, as on the plain
    transport, rather than as a handler error with a traceback.
    """
    namespace.disconnect = AsyncMock()
    environ = {"asgi.scope": {"headers": []}}

    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        refused = await namespace.on_connect(
            "sid1", environ, {"event": "not an event", "token": "tok1"}
        )
    # Let the token cleanup task run.
    await asyncio.sleep(0)

    assert refused is False
    namespace.disconnect.assert_not_awaited()
    namespace_app.event_processor.enqueue.assert_not_awaited()
    assert "tok1" not in namespace.token_to_sid
    assert all(record.levelno <= logging.DEBUG for record in caplog.records)


@pytest.mark.asyncio
@pytest.mark.parametrize("handler", ["event", "ping", "client_error"])
async def test_a_failing_handler_is_logged_within_the_error_budget(
    namespace: EventNamespace,
    namespace_app: Mock,
    caplog: pytest.LogCaptureFixture,
    handler: str,
):
    """A server-side handler failure is logged within budget and keeps the session.

    Escaping into python-socketio, it would be logged with a traceback per
    frame, outside the budget that bounds client-triggered error logs.
    """
    await namespace.on_connect(
        "sid1", {"asgi.scope": {"headers": []}}, {"token": "tok1"}
    )
    namespace.disconnect = AsyncMock()
    failure = RuntimeError("server bug")
    namespace_app.event_processor.enqueue.side_effect = failure
    namespace_app.frontend_exception_handler = Mock(side_effect=failure)
    namespace.emit = AsyncMock(side_effect=failure)
    calls = {
        "event": lambda: namespace.on_event(
            "sid1", {"name": "state.on_click", "payload": {}, "router_data": {}}
        ),
        "ping": lambda: namespace.on_ping("sid1"),
        "client_error": lambda: namespace.on_client_error(
            "sid1", {"error_type": "x", "message": "y"}
        ),
    }

    with caplog.at_level(logging.ERROR, logger="reflex.event_namespace"):
        for _ in range(namespace._MAX_CLIENT_ERRORS_PER_SID + 2):
            await calls[handler]()

    assert len(caplog.records) == namespace._MAX_CLIENT_ERRORS_PER_SID
    assert all("server bug" in repr(record.exc_info) for record in caplog.records)
    namespace.disconnect.assert_not_awaited()


class AuditingNamespace(EventNamespace):
    """A namespace an app customized through on_event, recording what it is handed."""

    def __init__(self, namespace: str, app: Mock):
        """Initialize the namespace."""
        super().__init__(namespace, app)
        self.seen: list[Any] = []

    async def on_event(self, sid: str, data: Any):
        """Record the event, then handle it."""
        self.seen.append(data)
        await super().on_event(sid, data)


@pytest.fixture
def auditing_namespace(namespace_app: Mock) -> AuditingNamespace:
    """A namespace overriding on_event, serving the mock app.

    Returns:
        The namespace.
    """
    return AuditingNamespace("/_event", namespace_app)


@pytest.mark.asyncio
async def test_an_on_event_override_sees_the_boot_event_of_every_connect(
    auditing_namespace: AuditingNamespace,
    namespace_app: Mock,
    boot_event: dict[str, Any],
):
    """An on_event override sees the hydrate on connect and on reconnect.

    Apps override it for authorization checks, tenant routing or auditing,
    which the boot event must not bypass.
    """
    connected = await auditing_namespace.on_connect(
        "sid1", _connect_environ(), {"event": boot_event, "token": "tok1"}
    )
    cleanup = auditing_namespace.on_disconnect("sid1")
    assert cleanup is not None
    await cleanup
    reconnected = await auditing_namespace.on_connect(
        "sid2", _connect_environ(), {"event": boot_event, "token": "tok1"}
    )

    assert connected is None
    assert reconnected is None
    assert auditing_namespace.seen == [boot_event, boot_event]
    assert [
        call.args[0] for call in namespace_app.event_processor.enqueue.await_args_list
    ] == ["tok1", "tok1"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("malformed", "errors"),
    [
        pytest.param(
            False, ["Error handling the boot event for session sid1."], id="raising"
        ),
        pytest.param(True, [], id="malformed"),
    ],
)
async def test_a_failing_boot_event_refuses_the_connect_under_an_on_event_override(
    auditing_namespace: AuditingNamespace,
    namespace_app: Mock,
    caplog: pytest.LogCaptureFixture,
    boot_event: dict[str, Any],
    malformed: bool,
    errors: list[str],
):
    """A boot event failing inside an on_event override still refuses the connect.

    on_event swallows a later event's failure, but acknowledged, a session
    whose boot event failed would leave the client waiting for a hydrate that
    never comes. A malformed one is refused quietly, without the disconnect a
    later malformed event gets.
    """
    boot: Any = "not an event" if malformed else boot_event
    namespace_app.event_processor.enqueue.side_effect = ValueError("bad boot event")
    auditing_namespace.disconnect = AsyncMock()

    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        refused = await auditing_namespace.on_connect(
            "sid1", _connect_environ(), {"event": boot, "token": "tok1"}
        )
    # Let the token cleanup task run.
    await asyncio.sleep(0)

    assert refused is False
    assert auditing_namespace.seen == [boot]
    auditing_namespace.disconnect.assert_not_awaited()
    assert "tok1" not in auditing_namespace.token_to_sid
    assert auditing_namespace._scopes == {}
    assert [
        record.getMessage()
        for record in caplog.records
        if record.levelno > logging.DEBUG
    ] == errors


@pytest.mark.asyncio
async def test_later_events_keep_the_failure_policy_under_an_on_event_override(
    auditing_namespace: AuditingNamespace,
    namespace_app: Mock,
    caplog: pytest.LogCaptureFixture,
    boot_event: dict[str, Any],
):
    """Past the boot event, a failing event is logged and a malformed one disconnects.

    Only the boot event's failure is raised out of on_event; raised into
    python-socketio, a later one would log a traceback per frame, outside the
    session's error budget.
    """
    await auditing_namespace.on_connect(
        "sid1", _connect_environ(), {"event": boot_event, "token": "tok1"}
    )
    auditing_namespace.disconnect = AsyncMock()
    namespace_app.event_processor.enqueue.side_effect = RuntimeError("server bug")

    with caplog.at_level(logging.ERROR, logger="reflex.event_namespace"):
        await auditing_namespace.on_event(
            "sid1", {"name": "state.on_click", "payload": {}, "router_data": {}}
        )
    auditing_namespace.disconnect.assert_not_awaited()
    await auditing_namespace.on_event("sid1", 42)

    assert len(auditing_namespace.seen) == 3
    assert [
        record.getMessage()
        for record in caplog.records
        if record.levelno >= logging.ERROR
    ] == ["Error handling socket event 'event' for session sid1."]
    auditing_namespace.disconnect.assert_awaited_once_with("sid1")


@pytest.mark.asyncio
async def test_a_handle_event_override_sees_every_event(
    namespace_app: Mock, boot_event: dict[str, Any]
):
    """A handle_event override sees the hydrate on connect and every later event."""
    seen: list[str] = []

    class TenantNamespace(EventNamespace):
        async def handle_event(self, sid, data, asgi_scope):
            seen.append(data["name"])
            await super().handle_event(sid, data, asgi_scope)

    namespace = TenantNamespace("/_event", namespace_app)
    await namespace.on_connect(
        "sid1", _connect_environ(), {"event": boot_event, "token": "tok1"}
    )
    await namespace.on_event(
        "sid1", {"name": "state.on_click", "payload": {}, "router_data": {}}
    )

    assert seen == ["state.hydrate_and_load", "state.on_click"]


def test_packets_with_an_unpaired_surrogate_stay_valid_utf8():
    """A packet carrying an unpaired surrogate is escaped, as plain frames are.

    A non-UTF-8 file name decodes to one; written raw, the text frame cannot
    be encoded for sending and the update is lost.
    """
    data = _sio_dumps({"file": "bad\udcffname"}, separators=(",", ":"))

    data.encode()
    assert _sio_loads(data) == {"file": "bad\udcffname"}


@pytest.fixture
def frontend_errors(namespace: EventNamespace, namespace_app: Mock) -> list[str]:
    """Capture what a linked session's client_error reports route to the app.

    Returns:
        The reported messages.
    """
    namespace.sid_to_token["known_sid"] = "some_token"
    errors: list[str] = []
    namespace_app.frontend_exception_handler = lambda exc: errors.append(str(exc))
    return errors


def _connect_environ() -> dict[str, Any]:
    """The environ of a connecting client carrying two headers.

    Returns:
        The environ.
    """
    return {
        "asgi.scope": {
            "headers": [
                (b"origin", b"http://localhost:3000"),
                (b"user-agent", b"test-agent"),
            ],
            "client": ("127.0.0.1", 1234),
        },
    }


_LONGEST_BACKEND_URL = "https://app.example.com/" + "a" * 2023 + "/"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reported", "recorded"),
    [
        ("https://app.example.com/", "https://app.example.com/"),
        ("http://10.0.0.5:8000/api/", "http://10.0.0.5:8000/api/"),
        ("http://[::1]:8000/", "http://[::1]:8000/"),
        (_LONGEST_BACKEND_URL, _LONGEST_BACKEND_URL),
        (_LONGEST_BACKEND_URL + "a/", ""),
        ("https://app.example.com", ""),
        ("https://app.example.com/api", ""),
        ("https://app.example.com/?next=1", ""),
        ("https://app.example.com/#top", ""),
        ("https://app.example.com/?", ""),
        (None, ""),
        (8000, ""),
        ("", ""),
        ("/api/", ""),
        ("javascript:alert(1)//", ""),
        ("ws://app.example.com/", ""),
        ("https://user:pw@app.example.com/", ""),
        ("https:///api/", ""),
        ("http://[::1/", ""),
        ("http://app.example.com:65536/", ""),
        ("https://@app.example.com/", ""),
        ("https://app.example.com/\nforged log line", ""),
        ("https://app.example.com/a b", ""),
        ("https://app.ex\u00e4mple.com/", ""),
    ],
)
async def test_on_connect_records_reported_backend_url(
    token: str,
    event_namespace_with_processor_mock: EventNamespace,
    reported: Any,
    recorded: str,
):
    """The backend url the browser reports at connect reaches every event.

    Only an absolute http(s) url without credentials, as `URL.href` gives it,
    is kept; anything else records no url. An event's own router data cannot
    replace the url its connection reported.

    Args:
        token: A token.
        event_namespace_with_processor_mock: The event namespace fixture.
        reported: The backend url in the CONNECT auth packet, None for none.
        recorded: The backend url the events' router data carries.
    """
    event_namespace = event_namespace_with_processor_mock
    auth: dict[str, Any] = {"token": token}
    if reported is not None:
        auth[constants.CompileVars.CONNECT_AUTH_BACKEND_URL] = reported
    await event_namespace.on_connect("sid1", _connect_environ(), auth)

    payload = _client_event()
    payload["router_data"][constants.RouteVar.BACKEND_URL] = "https://forged.example/"
    await event_namespace.on_event("sid1", payload)

    enqueue_mock = cast(AsyncMock, event_namespace.app.event_processor.enqueue)
    _, event = enqueue_mock.call_args[0]
    assert event.router_data[constants.RouteVar.BACKEND_URL] == recorded


def _client_event() -> dict[str, Any]:
    """An event as the frontend sends it.

    Returns:
        The event payload.
    """
    return {
        "name": "state.hydrate",
        "router_data": {"pathname": "/", "query": {}, "asPath": "/"},
        "payload": {},
    }


def _enqueued(namespace_app: Mock) -> list[Any]:
    """The events the namespace handed to the event processor.

    Args:
        namespace_app: The mock app.

    Returns:
        The enqueued events, in order.
    """
    return [
        call.args[1] for call in namespace_app.event_processor.enqueue.await_args_list
    ]


@pytest.mark.asyncio
async def test_on_event_forwards_the_request_id(
    namespace: EventNamespace, namespace_app: Mock
):
    """The frontend's request id reaches the processor and stays off the Event."""
    await namespace.on_connect("sid1", _connect_environ(), {"token": "tok1"})
    await namespace.on_event("sid1", {**_client_event(), "id": "ab12:7"})
    await namespace.on_event("sid1", _client_event())

    calls = namespace_app.event_processor.enqueue.await_args_list
    assert [call.kwargs["request_id"] for call in calls] == ["ab12:7", None]
    with_id, without_id = _enqueued(namespace_app)
    assert not hasattr(with_id, "id")
    assert with_id.name == without_id.name == "state.hydrate"


@pytest.mark.asyncio
async def test_on_event_with_request_id_does_not_watch_for_a_dropped_result(
    namespace: EventNamespace, namespace_app: Mock
):
    """A frontend event with a request id gets its value back, so nothing is dropped."""
    namespace._warn_dropped_results = True
    futures = [Mock(), Mock()]
    namespace_app.event_processor.enqueue = AsyncMock(side_effect=futures)
    await namespace.on_connect("sid1", _connect_environ(), {"token": "tok1"})
    await namespace.on_event("sid1", {**_client_event(), "id": "ab12:7"})
    await namespace.on_event("sid1", _client_event())

    with_id, without_id = futures
    with_id.add_done_callback.assert_not_called()
    without_id.add_done_callback.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("request_id", [7, "", "x" * 65, ["a"]])
async def test_a_malformed_request_id_ends_the_session(
    namespace: EventNamespace, namespace_app: Mock, request_id: Any
):
    """A request id that is not a short non-empty string is a malformed event.

    Args:
        namespace: The namespace.
        namespace_app: The mock app.
        request_id: The malformed id.
    """
    await namespace.on_connect("sid1", _connect_environ(), {"token": "tok1"})
    event = {**_client_event(), "id": request_id}
    with pytest.raises(exceptions.EventDeserializationError) as raised:
        await namespace.handle_event("sid1", event, {})
    assert str(raised.value) == (
        "Event request id must be a non-empty string of at most 64 characters, "
        f"got {request_id!r}."
    )
    namespace.disconnect = AsyncMock()
    await namespace.on_event("sid1", event)
    namespace.disconnect.assert_awaited_once_with("sid1")
    namespace_app.event_processor.enqueue.assert_not_awaited()


def test_sio_json_records_message_sizes(otel_metrics):
    """Socket.IO packet serialization records UTF-8 sizes in both directions."""
    data = _sio_dumps({"a": "é"}, separators=(",", ":"))
    assert data == '{"a":"é"}'
    assert _sio_loads(data) == {"a": "é"}
    assert _sio_loads(data.encode()) == {"a": "é"}
    # ASCII payloads take the fast path that sizes without encoding a copy.
    ascii_data = _sio_dumps({"b": "x"}, separators=(",", ":"))
    assert _sio_loads(ascii_data) == {"b": "x"}
    points = {
        p.attributes[otel.ATTR_NETWORK_IO_DIRECTION]: p.sum
        for p in metric_points(otel_metrics, otel.METRIC_WEBSOCKET_MESSAGE_SIZE)
    }
    size = len(data.encode())
    assert size == len(data) + 1
    assert points == {
        "transmit": size + len(ascii_data),
        "receive": 2 * size + len(ascii_data),
    }


@pytest.mark.asyncio
async def test_client_error_dispatch_missing_reports_actionable_error(
    namespace: EventNamespace, frontend_errors: list[str]
):
    """A dispatch_function_missing error reports the substate and the remedy."""
    await namespace.on_client_error(
        "known_sid",
        {
            "error_type": constants.ClientErrorType.DISPATCH_MISSING,
            "message": "Cannot process state update",
            "substate": "reflex___state____state.my___state____my_state",
        },
    )
    (message,) = frontend_errors
    assert "reflex___state____state.my___state____my_state" in message
    assert "skipped" in message.lower()
    assert "rebuild" in message.lower()


@pytest.mark.asyncio
async def test_client_error_generic_reports_type_and_message(
    namespace: EventNamespace, frontend_errors: list[str]
):
    """A generic client error reports the error type and message."""
    await namespace.on_client_error(
        "known_sid",
        {"error_type": constants.ClientErrorType.STATE_UPDATE, "message": "boom"},
    )
    (message,) = frontend_errors
    assert constants.ClientErrorType.STATE_UPDATE in message
    assert "boom" in message


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", ["not a dict", None, ["list"], 42])
async def test_client_error_malformed_payload_is_ignored(
    namespace: EventNamespace, frontend_errors: list[str], payload: Any
):
    """Non-dict payloads are dropped without raising or reporting errors."""
    await namespace.on_client_error("known_sid", payload)
    assert not frontend_errors


@pytest.mark.asyncio
@pytest.mark.parametrize("sid", ["known_sid", "unknown_sid"])
async def test_client_error_no_argument_emit_is_ignored(
    namespace: EventNamespace,
    frontend_errors: list[str],
    caplog: pytest.LogCaptureFixture,
    sid: str,
):
    """A payload-less client_error emit is dropped like any malformed payload.

    python-socketio dispatches ``emit("client_error")`` without a payload as
    ``on_client_error(sid)``, so a missing ``data`` argument must not raise a
    TypeError before the anti-abuse guards run.
    """
    # An unknown session's connection is closed, which takes the server.
    AsyncServer(async_mode="asgi").register_namespace(namespace)
    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        await namespace.on_client_error(sid)
    assert not frontend_errors
    assert all(record.levelno <= logging.DEBUG for record in caplog.records)


@pytest.mark.asyncio
async def test_client_error_unknown_sid_does_not_report_error(
    namespace: EventNamespace,
    frontend_errors: list[str],
    caplog: pytest.LogCaptureFixture,
):
    """Errors from sockets without a linked token are not reported."""
    # Its connection is closed instead, which takes the server.
    AsyncServer(async_mode="asgi").register_namespace(namespace)
    with caplog.at_level(logging.DEBUG, logger="reflex.event_namespace"):
        await namespace.on_client_error(
            "unknown_sid",
            {
                "error_type": constants.ClientErrorType.STATE_UPDATE,
                "message": "spam from unauthenticated socket",
            },
        )
    assert not frontend_errors
    assert all(record.levelno < logging.ERROR for record in caplog.records)


@pytest.mark.asyncio
async def test_client_error_values_are_sanitized_and_truncated(
    namespace: EventNamespace, frontend_errors: list[str]
):
    """Control characters are stripped and long messages truncated before reporting."""
    evil = "\x1b[31mINJECT\x1b[0m\nFAKE LOG LINE\t" + "A" * 5000
    await namespace.on_client_error(
        "known_sid", {"error_type": "custom_type", "message": evil}
    )
    # Each control character becomes a space, within the 500 character bound.
    assert frontend_errors == [
        "[SID: known_sid] custom_type:  [31mINJECT [0m FAKE LOG LINE "
        + "A" * 455
        + "... (truncated)"
    ]


@pytest.mark.asyncio
async def test_client_error_reporting_is_rate_limited_per_sid(
    namespace: EventNamespace, frontend_errors: list[str]
):
    """A single session cannot flood the backend logs with error reports."""
    for _ in range(20):
        await namespace.on_client_error(
            "known_sid", {"error_type": "custom_type", "message": "spam"}
        )
    assert len(frontend_errors) == EventNamespace._MAX_CLIENT_ERRORS_PER_SID
    # Disconnecting removes the counter so the mapping cannot grow unboundedly.
    if (task := namespace.on_disconnect("known_sid")) is not None:
        await task
    assert "known_sid" not in namespace._client_error_budget.counts


@pytest.mark.asyncio
async def test_client_error_reporting_bounded_across_reconnects(
    namespace: EventNamespace,
    frontend_errors: list[str],
    caplog: pytest.LogCaptureFixture,
):
    """Reconnecting with fresh SIDs does not grant an unlimited report budget."""
    with caplog.at_level(logging.WARNING, logger="reflex.event_namespace"):
        for reconnect in range(50):
            sid = f"sid_{reconnect}"
            namespace.sid_to_token[sid] = f"token_{reconnect}"
            for _ in range(5):
                await namespace.on_client_error(
                    sid, {"error_type": "custom_type", "message": "spam"}
                )
    assert len(frontend_errors) == EventNamespace._MAX_CLIENT_ERRORS_PER_WINDOW
    # Suppression is not silent: one warning is logged when the cap trips, so
    # a flooding client cannot invisibly starve reports from other sessions.
    assert ["suppressing" in r.getMessage() for r in caplog.records] == [True]
    # Once the window elapses, errors are reported again (not silenced forever).
    namespace._client_error_budget.window_start -= (
        EventNamespace._CLIENT_ERROR_WINDOW_SECONDS + 1
    )
    namespace.sid_to_token["sid_fresh"] = "token_fresh"
    await namespace.on_client_error(
        "sid_fresh", {"error_type": "custom_type", "message": "after window"}
    )
    assert len(frontend_errors) == EventNamespace._MAX_CLIENT_ERRORS_PER_WINDOW + 1


def test_client_error_event_name_matches_handler():
    """python-socketio dispatches events to on_<event> methods by name.

    This pins the handler to SocketEvent.CLIENT_ERROR.
    """
    assert (
        f"on_{constants.SocketEvent.CLIENT_ERROR}"
        == EventNamespace.on_client_error.__name__
    )


@pytest.mark.asyncio
async def test_on_event_uses_connection_scoped_router_data(
    token: str, namespace: EventNamespace, namespace_app: Mock
):
    """on_event merges the connection-scoped router_data into every event.

    Headers, client IP, and session id cannot change for the lifetime of a
    connection, so the decode is cached on the ASGI scope and never repeated
    per event.
    """
    environ = _connect_environ()
    await namespace.on_connect("sid1", environ, {"token": token})

    await namespace.on_event("sid1", _client_event())

    (event,) = _enqueued(namespace_app)
    assert namespace_app.event_processor.enqueue.await_args.args[0] == token
    assert event.router_data[constants.RouteVar.CLIENT_TOKEN] == token
    assert event.router_data[constants.RouteVar.SESSION_ID] == "sid1"
    assert event.router_data[constants.RouteVar.CLIENT_IP] == "127.0.0.1"
    assert event.router_data[constants.RouteVar.HEADERS] == {
        "origin": "http://localhost:3000",
        "user-agent": "test-agent",
        "asgi-scope-client": "127.0.0.1",
    }
    assert event.router_data[constants.RouteVar.PATH] == "/404"
    assert event.router_data[constants.RouteVar.QUERY] == {}

    # A later event on the same connection reuses the decoded headers.
    environ["asgi.scope"]["headers"] = [(b"origin", b"decoded-again")]
    await namespace.on_event("sid1", _client_event())
    next_event = _enqueued(namespace_app)[-1]
    assert (
        next_event.router_data[constants.RouteVar.HEADERS]["origin"]
        == "http://localhost:3000"
    )


@pytest.mark.asyncio
async def test_on_event_does_not_share_the_cached_headers(
    token: str, namespace: EventNamespace, namespace_app: Mock
):
    """Each event gets its own headers mapping, not the cached one.

    The headers reach `state.router_data`, a plain mutable dict, so sharing
    the cached mapping would let a handler mutating it corrupt the connection
    cache for every later event on the socket.
    """
    environ = _connect_environ()
    await namespace.on_connect("sid1", environ, {"token": token})

    await namespace.on_event("sid1", _client_event())
    (event,) = _enqueued(namespace_app)
    event_headers = event.router_data[constants.RouteVar.HEADERS]
    cached_headers = environ["asgi.scope"]["_reflex_static_router_data"][
        constants.RouteVar.HEADERS
    ]

    assert event_headers == cached_headers
    assert event_headers is not cached_headers
    # Mutating what the handler sees must not reach the connection cache.
    event_headers["user-agent"] = "mutated"
    assert cached_headers["user-agent"] == "test-agent"

    await namespace.on_event("sid1", _client_event())
    next_event = _enqueued(namespace_app)[-1]
    assert (
        next_event.router_data[constants.RouteVar.HEADERS]["user-agent"] == "test-agent"
    )


@pytest.mark.asyncio
async def test_on_event_builds_router_data_without_connect(
    token: str, namespace: EventNamespace, namespace_app: Mock
):
    """on_event derives the connection data from the environ if connect was missed."""
    await namespace._token_manager.link_token_to_sid(token, "sid1")
    environ = _connect_environ()
    namespace_app.sio = Mock(get_environ=Mock(return_value=environ))

    await namespace.on_event("sid1", _client_event())
    await namespace.on_event("sid1", _client_event())

    # The connection-scoped entries are derived once and cached on the scope.
    assert environ["asgi.scope"]["_reflex_static_router_data"] == {
        constants.RouteVar.SESSION_ID: "sid1",
        constants.RouteVar.CLIENT_IP: "127.0.0.1",
        constants.RouteVar.HEADERS: {
            "origin": "http://localhost:3000",
            "user-agent": "test-agent",
            "asgi-scope-client": "127.0.0.1",
        },
        constants.RouteVar.BACKEND_URL: "",
    }
    events = _enqueued(namespace_app)
    assert len(events) == 2
    for event in events:
        assert event.router_data[constants.RouteVar.SESSION_ID] == "sid1"
        assert (
            event.router_data[constants.RouteVar.HEADERS]["user-agent"] == "test-agent"
        )


@contextlib.asynccontextmanager
async def _managed_tokens(manager: TokenManager) -> AsyncGenerator[None, None]:
    """Remove shared tokens and stop Redis subscriptions on the test's loop.

    Args:
        manager: The original manager, even if the test replaces it.

    Yields:
        Control to the namespace test.
    """
    async with contextlib.AsyncExitStack() as stack:
        stack.push_async_callback(manager.close)
        stack.push_async_callback(manager.disconnect_all)
        yield


@pytest_asyncio.fixture
async def app_namespace() -> AsyncGenerator[EventNamespace, None]:
    """A namespace serving a real app whose event processor is mocked.

    Yields:
        The namespace.
    """
    app = App()
    app._event_processor = Mock(enqueue=AsyncMock())
    namespace = EventNamespace("/event", app)
    async with _managed_tokens(namespace._token_manager):
        yield namespace


def _dropped_result_warning(label: str) -> str:
    """The full warning for a frontend event whose return value is dropped.

    Args:
        label: How the warning names the handler.

    Returns:
        The expected warning message.
    """
    return (
        f"Event handler {label} returned a value, but it was triggered from the "
        "frontend, so the value is dropped: only backend code that awaits the "
        "handler receives its return value. Return None or events to chain from "
        "a handler used as an event trigger."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "warns"),
    [
        (42, True),
        ({"rows": []}, True),
        (None, False),
        ([], False),
        ("raise", False),
        ("cancel", False),
    ],
)
async def test_on_event_warns_once_in_dev_when_a_frontend_result_is_dropped(
    token: str,
    clean_registration_context: RegistrationContext,
    app_namespace: EventNamespace,
    mocker: MockerFixture,
    outcome: Any,
    warns: bool,
):
    """A value returned by a handler the frontend triggered warns, once per handler.

    Only backend code awaiting a handler receives its return value. ``[]`` is
    how a handler said "no events" before return values were results, so it
    does not warn.

    Args:
        token: A token.
        clean_registration_context: Keeps the test's state out of the shared
            registration context; the app below is created inside it.
        app_namespace: The event namespace fixture.
        mocker: pytest-mock fixture.
        outcome: What the event's future resolves to, or how it ends.
        warns: Whether the dropped value is warned about.
    """

    class DroppedResultState(rx.State):
        @rx.event
        def handler(self):
            pass

    namespace = app_namespace
    assert namespace.app._registration_context is clean_registration_context
    await namespace._token_manager.link_token_to_sid(token, "sid1")
    namespace.app.sio = Mock(get_environ=Mock(return_value=_connect_environ()))
    warn = mocker.patch("reflex.event_namespace.logger.warning")
    loop = asyncio.get_running_loop()
    futures = [loop.create_future(), loop.create_future()]
    enqueue_mock = cast(AsyncMock, namespace.app.event_processor.enqueue)
    enqueue_mock.side_effect = futures
    payload = {
        **_client_event(),
        "name": format.format_event_handler(
            DroppedResultState.event_handlers["handler"]
        ),
    }
    for future in futures:
        await namespace.on_event("sid1", payload)
        if outcome == "raise":
            future.set_exception(ValueError("handler failed"))
        elif outcome == "cancel":
            future.cancel()
        else:
            future.set_result(outcome)
    await asyncio.sleep(0)

    if not warns:
        warn.assert_not_called()
        return
    warn.assert_called_once_with(
        _dropped_result_warning(
            "test_on_event_warns_once_in_dev_when_a_frontend_result_is_dropped"
            ".<locals>.DroppedResultState.handler"
        )
    )


@pytest.mark.asyncio
async def test_on_event_does_not_watch_frontend_results_in_prod(
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """In prod, a frontend event's future gets no callback: the check is dev only.

    Args:
        token: A token.
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.PROD.value)
    app = App()
    monkeypatch.setitem(
        app._registration_context.event_handlers, _client_event()["name"], Mock()
    )
    future = Mock()
    app._event_processor = Mock(enqueue=AsyncMock(return_value=future))
    namespace = EventNamespace("/event", app)
    async with _managed_tokens(namespace._token_manager):
        await namespace._token_manager.link_token_to_sid(token, "sid1")
        namespace.app.sio = Mock(get_environ=Mock(return_value=_connect_environ()))
        await namespace.on_event("sid1", _client_event())
    cast(AsyncMock, app.event_processor.enqueue).assert_awaited_once()
    future.add_done_callback.assert_not_called()


@pytest.mark.asyncio
async def test_dropped_result_warning_names_an_unregistered_event(  # noqa: RUF029
    app_namespace: EventNamespace,
    mocker: MockerFixture,
):
    """An event missing from the app's registry is named by its event name.

    Args:
        app_namespace: The event namespace fixture.
        mocker: pytest-mock fixture.
    """
    warn = mocker.patch("reflex.event_namespace.logger.warning")
    future = asyncio.get_running_loop().create_future()
    future.set_result(42)
    app_namespace._warn_dropped_result("unregistered_state.handler", future)
    warn.assert_called_once_with(_dropped_result_warning("unregistered_state.handler"))


def _polling_engine_app(max_size: int):
    """Build the socket ASGI app the way ``App._setup_state`` mounts it.

    Args:
        max_size: Value for engine.io's ``max_http_buffer_size``.

    Returns:
        A (socket.io ASGI app, engine.io server) pair for a fresh engine.io
        server.
    """
    sio = AsyncServer(
        async_mode="asgi",
        max_http_buffer_size=max_size,
        async_handlers=False,
    )
    return EngineIOApp(sio, socketio_path=""), sio.eio


async def _asgi_http_call(
    app,
    method: str,
    query_string: str,
    body: bytes = b"",
    chunk_size: int = 65536,
    path: str = "/",
):
    """Drive one HTTP request through an ASGI app with a chunked body.

    Args:
        app: The ASGI app to call.
        method: The HTTP method.
        query_string: The raw query string.
        body: The request body.
        chunk_size: Size of each http.request message body chunk.
        path: The request path.

    Returns:
        A tuple of (status, response body, request bytes consumed from receive).
    """
    chunks = [body[i : i + chunk_size] for i in range(0, len(body), chunk_size)] or [
        b""
    ]
    sent = []
    consumed = 0
    index = 0

    async def receive():  # noqa: RUF029
        """Yield the request body one chunk at a time, then disconnect.

        Returns:
            http.request messages for each chunk, then http.disconnect.
        """
        nonlocal consumed, index
        if index < len(chunks):
            chunk = chunks[index]
            index += 1
            consumed += len(chunk)
            return {
                "type": "http.request",
                "body": chunk,
                "more_body": index < len(chunks),
            }
        return {"type": "http.disconnect"}

    async def send(message):  # noqa: RUF029
        """Record an outgoing ASGI message.

        Args:
            message: The ASGI message sent by the app.
        """
        sent.append(message)

    headers = []
    if method == "POST":
        headers.append((b"content-length", str(len(body)).encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query_string.encode("latin-1"),
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }
    await app(scope, receive, send)
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    response_body = b"".join(
        m.get("body", b"") for m in sent if m["type"] == "http.response.body"
    )
    return status, response_body, consumed


async def _polling_handshake(app, path: str = "/") -> str:
    """Open an engine.io polling session.

    Args:
        app: The ASGI app serving engine.io.
        path: The request path.

    Returns:
        The query string that addresses the new session.
    """
    status, response_body, _ = await _asgi_http_call(
        app, "GET", "EIO=4&transport=polling", path=path
    )
    assert status == 200
    sid = re.search(r'"sid":"([^"]+)"', response_body.decode())
    assert sid is not None
    return f"EIO=4&transport=polling&sid={sid.group(1)}"


async def _oversized_post(app, query_string: str, path: str = "/"):
    """POST a 1000-byte body in 100-byte chunks, failing after 10 seconds.

    Args:
        app: The ASGI app serving engine.io.
        query_string: The query string that addresses the session.
        path: The request path.

    Returns:
        A tuple of (status, response body, request bytes consumed from receive).
    """
    return await asyncio.wait_for(
        _asgi_http_call(
            app, "POST", query_string, b"x" * 1000, chunk_size=100, path=path
        ),
        timeout=10,
    )


async def test_engineio_rejects_oversized_polling_post_without_draining_body():
    """Document the engine.io behavior _DrainOversizedBodyMiddleware works around.

    engine.io rejects a polling POST larger than max_http_buffer_size with 400
    without reading the request body, stranding the client mid-send.
    """
    app, _ = _polling_engine_app(max_size=100)
    query = await _polling_handshake(app)

    # Park a poll so engine.io can deliver its CLOSE packet and answer the POST.
    poll_task = asyncio.create_task(_asgi_http_call(app, "GET", query))
    await asyncio.sleep(0.1)

    status, _, consumed = await _oversized_post(app, query)
    poll_status, _, _ = await asyncio.wait_for(poll_task, timeout=5)
    assert status == 400
    assert poll_status == 200
    assert consumed < 1000


async def test_drain_oversized_body_middleware_drains_and_rejects_oversized_post():
    """Oversized polling POST bodies are drained so the client can finish sending."""
    socket_app, eio = _polling_engine_app(max_size=100)
    app = _DrainOversizedBodyMiddleware(socket_app, eio)
    query = await _polling_handshake(app)

    # A parked poll still receives the CLOSE packet of the rejected session.
    poll_task = asyncio.create_task(_asgi_http_call(app, "GET", query))
    await asyncio.sleep(0.1)

    status, _, consumed = await _oversized_post(app, query)
    poll_status, _, _ = await asyncio.wait_for(poll_task, timeout=5)
    assert status == 400
    assert poll_status == 200
    assert consumed == 1000

    # The reconnect handshake is served normally after the rejected POST.
    await _polling_handshake(app)


async def test_drain_oversized_body_middleware_answers_post_without_parked_poll():
    """The oversized POST is answered even when no poll is in flight.

    The rejection must not wait for a poll to consume the session CLOSE packet.
    """
    socket_app, eio = _polling_engine_app(max_size=100)
    app = _DrainOversizedBodyMiddleware(socket_app, eio)
    query = await _polling_handshake(app)

    status, response_body, consumed = await _oversized_post(app, query)
    assert status == 400
    assert response_body == b'"Bad Request"'
    assert consumed == 1000

    # A later poll learns the session is gone instead of the POST hanging.
    poll_status, _, _ = await asyncio.wait_for(
        _asgi_http_call(app, "GET", query), timeout=5
    )
    assert poll_status == 400


async def test_drain_oversized_body_middleware_closes_session_for_non_utf8_query():
    """A query string that is not UTF-8 still closes the rejected session."""
    socket_app, eio = _polling_engine_app(max_size=100)
    app = _DrainOversizedBodyMiddleware(socket_app, eio)
    query = await _polling_handshake(app)

    status, _, _ = await _oversized_post(app, f"{query}&x=\xff")
    assert status == 400
    assert eio.sockets[query.rpartition("=")[2]].closed


async def test_app_event_endpoint_drains_oversized_polling_post(
    monkeypatch: pytest.MonkeyPatch, forked_registration_context: RegistrationContext
):
    """The App's event endpoint drains and answers an oversized polling POST."""
    monkeypatch.setenv("REFLEX_TRANSPORT", "polling")
    app = App(
        enable_state=False,
        sio=AsyncServer(async_mode="asgi", max_http_buffer_size=100),
    )
    app._enable_state()
    assert app._api is not None
    path = f"{constants.Endpoint.EVENT}/"
    query = await _polling_handshake(app._api, path)

    status, _, consumed = await _oversized_post(app._api, query, path)
    assert status == 400
    assert consumed == 1000


async def test_a_packet_python_socketio_cannot_dispatch_ends_its_session_within_the_budget(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
    caplog: pytest.LogCaptureFixture,
):
    """A packet python-socketio fails on closes its socket, logged within the error budget.

    engine.io logged each failure with its traceback and kept the socket open
    for the next packet, so a client could fill the log without limit.
    """
    monkeypatch.setenv("REFLEX_TRANSPORT", "polling")
    app = App(enable_state=False)
    app._enable_state()
    assert app._api is not None
    assert app.sio is not None
    path = f"{constants.Endpoint.EVENT}/"
    sids = []

    with caplog.at_level(logging.WARNING):
        for _ in range(BaseEventNamespace._MAX_CLIENT_ERRORS_PER_WINDOW + 1):
            query = await _polling_handshake(app._api, path)
            sids.append(query.rpartition("=")[2])
            # Two engine.io messages, each a socket.io packet of unknown type:
            # the socket closes on the first, and the second is not reported.
            status, _, _ = await _asgi_http_call(
                app._api, "POST", query, b"49\x1e49", path=path
            )
            assert status == 200

    assert [
        (name, level, message, repr(error))
        for name, level, message, error in logged_records(caplog, logging.WARNING)
    ] == [
        *(
            (
                "reflex.event_namespace",
                logging.ERROR,
                f"Error handling a Socket.IO packet for session {sid}.",
                "ValueError('Unknown packet type.')",
            )
            for sid in sids[:-1]
        ),
        (
            "reflex.event_namespace",
            logging.WARNING,
            "More than 20 handler errors in 60s; suppressing further reports for this window.",
            "None",
        ),
    ]
    assert all(app.sio.eio.sockets[sid].closed for sid in sids)


async def test_a_packet_python_socketio_cannot_dispatch_ends_its_websocket(
    namespace: EventNamespace, caplog: pytest.LogCaptureFixture
):
    """The guard ends the websocket of the socket it closes, not only its session.

    A websocket client ignores the close packet, and engine.io only closes the
    websocket once its writer takes the end marker: without it, the client
    stayed connected until its heartbeat timed out.
    """
    sio = AsyncServer(async_mode="asgi")
    sio.register_namespace(namespace)
    _guard_packet_dispatch(sio, namespace)
    connection = sio.eio.sockets["eio"] = AsyncSocket(sio.eio, "eio")

    with caplog.at_level(logging.WARNING):
        # A socket.io packet of unknown type.
        await connection.receive(
            engineio_packet.Packet(engineio_packet.MESSAGE, data="9")
        )

    assert connection.closed
    queued = [connection.queue.get_nowait() for _ in range(connection.queue.qsize())]
    # The close packet for a polling client, and the end of a websocket.
    assert [None if pkt is None else pkt.packet_type for pkt in queued] == [
        engineio_packet.CLOSE,
        None,
    ]
    assert [
        (name, level, message, repr(error))
        for name, level, message, error in logged_records(caplog, logging.WARNING)
    ] == [
        (
            "reflex.event_namespace",
            logging.ERROR,
            "Error handling a Socket.IO packet for session eio.",
            "ValueError('Unknown packet type.')",
        )
    ]


async def test_a_failure_in_another_namespace_stays_python_socketios_to_report(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
    caplog: pytest.LogCaptureFixture,
):
    """A packet for another namespace on the server is not the Reflex guard's to close.

    Its handler's failure is reported as python-socketio does, and the socket
    stays open; a packet of unknown type still closes it.
    """
    monkeypatch.setenv("REFLEX_TRANSPORT", "polling")
    app = App(enable_state=False)
    app._enable_state()
    assert app._api is not None
    assert app.sio is not None

    def ping(sid: str, data: Any):
        raise RuntimeError(data)

    app.sio.on("ping", handler=ping, namespace="/custom")

    path = f"{constants.Endpoint.EVENT}/"
    query = await _polling_handshake(app._api, path)
    sid = query.rpartition("=")[2]

    with caplog.at_level(logging.WARNING):
        for body in (b"40/custom,", b'42/custom,["ping","custom failure"]'):
            status, _, _ = await _asgi_http_call(
                app._api, "POST", query, body, path=path
            )
            assert status == 200
        assert not app.sio.eio.sockets[sid].closed
        status, _, _ = await _asgi_http_call(app._api, "POST", query, b"49", path=path)
        assert status == 200

    assert [
        (name, level, message, repr(error))
        for name, level, message, error in logged_records(caplog, logging.WARNING)
    ] == [
        (
            "engineio.server",
            logging.ERROR,
            "message async handler error",
            "RuntimeError('custom failure')",
        ),
        (
            "reflex.event_namespace",
            logging.ERROR,
            f"Error handling a Socket.IO packet for session {sid}.",
            "ValueError('Unknown packet type.')",
        ),
    ]
    assert app.sio.eio.sockets[sid].closed


async def test_drain_oversized_body_middleware_passes_regular_requests_through():
    """Requests within the size limit reach the downstream app untouched."""
    received = []

    async def echo_app(scope, receive, send):
        """Echo app that records the first request body and replies 200.

        Args:
            scope: The ASGI connection scope.
            receive: The ASGI receive callable.
            send: The ASGI send callable.
        """
        received.append(await receive())
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    app = _DrainOversizedBodyMiddleware(echo_app, _polling_engine_app(100)[1])
    status, response_body, _ = await _asgi_http_call(app, "POST", "", b"hello")
    assert status == 200
    assert response_body == b"ok"
    assert received[0]["body"] == b"hello"

    status, _, _ = await _asgi_http_call(app, "GET", "", b"")
    assert status == 200


@pytest_asyncio.fixture
async def event_namespace_with_processor_mock(
    attached_mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncGenerator[EventNamespace, None]:
    """An EventNamespace whose app has a mocked event processor.

    Args:
        attached_mock_event_context: The active event context.
        monkeypatch: pytest monkeypatch fixture.

    Yields:
        The EventNamespace instance.
    """
    app = App()
    # The namespace only passes on events whose handler is registered.
    monkeypatch.setitem(
        app._registration_context.event_handlers, _client_event()["name"], Mock()
    )
    # State locks are taken through the event context, so the app shares its
    # state manager, as it does when the event processor creates the context.
    app._state_manager = attached_mock_event_context.state_manager
    app._event_processor = Mock(
        # Resolves to the event's future, whose methods `on_event` calls without
        # awaiting: an AsyncMock's would return coroutines nothing awaits.
        enqueue=AsyncMock(return_value=Mock(spec=asyncio.Future)),
        _root_context=EventContext(
            token="", state_manager=app.state_manager, enqueue_impl=AsyncMock()
        ),
    )
    app._session_token_manager = SessionTokenManager("test", secrets=(b"s" * 32,))
    event_namespace = EventNamespace("/event", app)
    event_namespace.emit = AsyncMock()
    async with _managed_tokens(event_namespace._token_manager):
        yield event_namespace


@pytest.mark.asyncio
async def test_link_token_to_sid_updates_a_state_an_earlier_event_held(
    token: str,
    event_namespace_with_processor_mock: EventNamespace,
):
    """Reconnecting updates the session of a state an earlier event had locked.

    The in-memory state manager hands back the same instance, still bound to
    the event context that last held its lock.

    Args:
        token: A token.
        event_namespace_with_processor_mock: The event namespace fixture.
    """
    event_namespace = event_namespace_with_processor_mock
    app = event_namespace.app
    assert app._state is not None
    state_token = BaseStateToken(ident=token, cls=app._state)
    async with app._event_processor._root_context.fork(token=token).modify_state(  # pyright: ignore[reportOptionalMemberAccess]
        state_token
    ):
        pass

    await event_namespace.link_token_to_sid("sid1", token)

    # Read as the next event does: with oplock, a lease holder writes back
    # lazily, so `get_state` could still read the stored copy.
    async with app.state_manager.modify_state(state_token) as state:
        assert state.rx_router_session.session_id == "sid1"
        assert state.rx_router_session.client_token == token


@pytest.mark.parametrize(
    "mode", ["off", "warn", "enforce", pytest.param(None, id="default")]
)
@pytest.mark.parametrize("cookie", ["missing", "invalid", "valid"])
@pytest.mark.parametrize("client", ["missing", "bound", "foreign", "shared"])
async def test_connect_session_authorization(
    event_namespace_with_processor_mock: EventNamespace,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
    mode: str | None,
    cookie: str,
    client: str,
):
    """Connection tokens are replaced before state access when enforcement requires it.

    A token in the namespace of shared states is replaced in every mode, so a
    client never connects to the state of a shared token.

    Args:
        event_namespace_with_processor_mock: The connected namespace fixture.
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
        mode: The authorization policy, or None to leave the default.
        cookie: The cookie validity.
        client: The incoming client token's binding.
    """
    if mode is None:
        monkeypatch.delenv("REFLEX_SESSION_TOKEN_MODE", raising=False)
        mode = "enforce"
    else:
        monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    browser_session = manager.create()
    if client == "missing":
        incoming = ""
    elif client == "shared":
        incoming = f"{SHARED_TOKEN_PREFIX}lobby"
    else:
        incoming = manager.create_client_token(
            browser_session if client == "bound" else manager.create()
        )
    state = Mock(router_data={})
    accesses = []

    @contextlib.asynccontextmanager
    async def modify_state(token):
        """Check authorization at the first state access.

        Args:
            token: The requested state token.

        Yields:
            A minimal mutable state.
        """
        context = EventContext.get()
        assert context.token == token.ident
        socket_session = namespace._sessions.get("sid")
        assert context.session_token is (
            socket_session.session if socket_session is not None else None
        )
        if mode == "enforce":
            assert context.session_token is not None
            assert context.session_token.authorizes(token.ident)
        accesses.append(token.ident)
        yield state

    mocker.patch.object(namespace.app.state_manager, "modify_state", modify_state)
    scope = _connect_environ()["asgi.scope"]
    scope["type"] = "websocket"
    if cookie != "missing":
        credential = manager.encode(browser_session) if cookie == "valid" else "invalid"
        scope["headers"].append((
            b"cookie",
            f"__Host-{manager.cookie_name}={credential}".encode(),
        ))

    async def connect(scope, receive, send):
        """Pass the validated handshake into Socket.IO."""
        await namespace.on_connect("sid", {"asgi.scope": scope}, {"token": incoming})

    await SessionMiddleware(connect, manager)(scope, AsyncMock(), AsyncMock())
    emitted = {
        call.args[0]: call.args[1]
        for call in cast(AsyncMock, namespace.emit).call_args_list
    }
    replacement_expected = client in ("missing", "shared") or (
        mode == "enforce" and (cookie != "valid" or client != "bound")
    )
    assert ("new_token" in emitted) is replacement_expected
    assert ("session_token" in emitted) is (mode != "off" and cookie != "valid")
    if mode != "off":
        session = namespace._sessions["sid"].session
        if cookie == "valid":
            assert session.id == browser_session.id
        if "session_token" in emitted:
            issued = manager.decode(emitted["session_token"], exchange=True)
            assert issued is not None
            assert issued.id == session.id
    else:
        assert not namespace._sessions
    token = emitted.get("new_token", incoming)
    assert accesses == ([token] if token else [])
    if token:
        assert namespace.sid_to_token["sid"] == token


async def test_link_rejects_foreign_client_before_state_access(
    event_namespace_with_processor_mock: EventNamespace,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
):
    """Direct token linking must not load or register an unauthorized client.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    namespace._sessions["sid"] = _SocketSession(manager.create(), 0, False)
    foreign_token = manager.create_client_token(manager.create())
    link = mocker.patch.object(
        namespace._token_manager, "link_token_to_sid", new_callable=AsyncMock
    )
    modify = mocker.patch.object(namespace.app.state_manager, "modify_state")
    with pytest.raises(exceptions.SessionAuthorizationError):
        await namespace.link_token_to_sid("sid", foreign_token)
    link.assert_not_called()
    modify.assert_not_called()


async def test_duplicate_client_stays_bound_to_session(
    event_namespace_with_processor_mock: EventNamespace,
    monkeypatch: pytest.MonkeyPatch,
):
    """Duplicate-tab replacement tokens retain the requesting session's binding.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        monkeypatch: Environment fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    session = manager.create()
    token = manager.create_client_token(session)
    environ = _connect_environ()
    environ["asgi.scope"]["reflex.session"] = session
    await namespace.on_connect("sid1", environ, {"token": token})
    await namespace.on_connect("sid2", environ, {"token": token})
    replacement = namespace.sid_to_token["sid2"]
    assert replacement != token
    assert session.authorizes(replacement)
    assert namespace.sid_to_token["sid1"] == token
    cast(AsyncMock, namespace.emit).assert_awaited_once_with(
        "new_token", replacement, to="sid2"
    )


async def test_session_refresh_notice_is_throttled(
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
):
    """A connection requests cookie refresh at the interval, preserving event context.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        mocker: Mock fixture.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    session = manager.create()
    token = manager.create_client_token(session)
    environ = _connect_environ()
    environ["asgi.scope"]["reflex.session"] = session
    await namespace.on_connect("sid", environ, {"token": token})
    now = mocker.patch(
        "reflex.event_namespace.time.time",
        return_value=session.issued_at + manager.refresh_interval - 1,
    )
    await namespace.on_event("sid", _client_event())
    cast(AsyncMock, namespace.emit).assert_not_called()
    now.return_value += 2
    await namespace.on_event("sid", _client_event())
    await namespace.on_event("sid", _client_event())
    cast(AsyncMock, namespace.emit).assert_awaited_once_with(
        "session_refresh", to="sid"
    )
    enqueue = cast(AsyncMock, namespace.app.event_processor.enqueue)
    assert all(
        call.kwargs["session_token"] is session for call in enqueue.call_args_list
    )
    task = namespace.on_disconnect("sid")
    if task is not None:
        await task
    assert "sid" not in namespace._sessions


async def test_socket_without_cookie_renews_its_session_in_band(
    event_namespace_with_processor_mock,
    mocker,
):
    """A socket that connected without a cookie renews through an exchange credential."""
    namespace = event_namespace_with_processor_mock
    # A refresh after the disconnect closes the connection, which takes the server.
    AsyncServer(async_mode="asgi").register_namespace(namespace)
    manager = namespace.app._session_token_manager
    # A cookie lifetime below the maximum session age leaves room to renew.
    mocker.patch.object(manager, "ttl", 100)
    await namespace.on_connect("sid", _connect_environ())
    session = namespace._sessions["sid"].session
    token = namespace.sid_to_token["sid"]
    emitted = cast(AsyncMock, namespace.emit)
    mocker.patch("reflex_base.session.time.time", return_value=session.expires_at + 1)
    assert manager.decode(manager.encode(session)) is None
    await namespace.on_session_refresh("sid")
    credential = emitted.call_args.args[1]
    # The socket credential is for one exchange and is not valid as a cookie.
    assert manager.decode(credential) is None
    renewed = manager.decode(credential, exchange=True)
    assert renewed is not None
    assert renewed.id == session.id
    assert renewed.authorizes(token)
    # The stored session has the full lifetime; the credential has one minute.
    stored = namespace._sessions["sid"].session
    assert stored.id == renewed.id
    assert stored.expires_at > renewed.expires_at
    emitted.reset_mock()
    task = namespace.on_disconnect("sid")
    if task is not None:
        await task
    await namespace.on_session_refresh("sid")
    emitted.assert_not_called()


async def test_socket_with_cookie_never_gets_a_credential(
    event_namespace_with_processor_mock,
    mocker,
):
    """A socket that connected with a cookie renews over HTTP, also after expiry.

    The backend keeps the session as it was at connect and cannot see later
    renewals of the cookie. The session endpoint can: it renews a valid cookie
    and issues a new session for an expired one.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    mocker.patch.object(manager, "ttl", 100)
    session = manager.create()
    environ = _connect_environ()
    environ["asgi.scope"]["reflex.session"] = session
    await namespace.on_connect(
        "sid", environ, {"token": manager.create_client_token(session)}
    )
    emitted = cast(AsyncMock, namespace.emit)
    emitted.reset_mock()
    mocker.patch(
        "reflex.event_namespace.time.time", return_value=session.expires_at + 1
    )

    await namespace.on_session_refresh("sid")

    emitted.assert_awaited_once_with("session_token", None, to="sid")
    assert namespace._sessions["sid"].session is session


@pytest.mark.parametrize("cookie", [True, False])
async def test_session_refresh_sends_credential_only_without_a_valid_cookie(
    event_namespace_with_processor_mock: EventNamespace,
    cookie: bool,
):
    """A socket that connected with a valid cookie renews it over HTTP.

    The browser holds that credential in an HttpOnly cookie, so the socket does
    not send it to page scripts. A socket that connected without a cookie gets
    the credential in-band, because the browser has no other copy.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        cookie: Whether the socket connected with a valid session cookie.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    environ = _connect_environ()
    session = manager.create() if cookie else None
    environ["asgi.scope"]["reflex.session"] = session
    await namespace.on_connect("sid", environ)
    emitted = cast(AsyncMock, namespace.emit)
    emitted.reset_mock()

    await namespace.on_session_refresh("sid")

    emitted.assert_awaited_once()
    event, credential = emitted.call_args.args
    assert event == "session_token"
    if cookie:
        assert credential is None
        assert namespace._sessions["sid"].session is session
    else:
        renewed = manager.decode(credential, exchange=True)
        assert renewed is not None
        assert renewed.id == namespace._sessions["sid"].session.id
    task = namespace.on_disconnect("sid")
    if task is not None:
        await task
    assert "sid" not in namespace._sessions


async def test_socket_sends_a_session_past_its_maximum_age_to_the_endpoint(
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
):
    """A socket whose session reached the maximum age renews at the session endpoint.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        mocker: Mock fixture.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    await namespace.on_connect("sid", _connect_environ())
    session = namespace._sessions["sid"].session
    emitted = cast(AsyncMock, namespace.emit)
    emitted.reset_mock()
    mocker.patch(
        "reflex.event_namespace.time.time",
        return_value=session.created_at + manager.max_age,
    )

    await namespace.on_session_refresh("sid")

    # The session endpoint issues the new session; the socket sends no credential.
    emitted.assert_awaited_once_with("session_token", None, to="sid")
    assert namespace._sessions["sid"].session is session


async def test_failed_token_link_leaves_no_socket_session(
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
    otel_metrics,
):
    """A connect that fails while linking its token keeps no session record.

    on_connect undoes it at once, its ASGI scope and its count as an open
    connection included, and the disconnect Socket.IO still runs once the
    socket closes undoes nothing a second time.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        mocker: Mock fixture.
        otel_metrics: The in-memory metric reader.
    """
    namespace = event_namespace_with_processor_mock
    mocker.patch.object(
        namespace, "link_token_to_sid", side_effect=RuntimeError("link failed")
    )
    with pytest.raises(RuntimeError) as error:
        await namespace.on_connect("sid", _connect_environ())
    assert str(error.value) == "link failed"
    assert namespace._sessions == {}
    assert namespace._scopes == {}
    (connections,) = metric_points(otel_metrics, otel.METRIC_WEBSOCKET_CONNECTIONS)
    assert connections.value == 0

    assert namespace.on_disconnect("sid") is None
    assert namespace._undone == set()
    (connections,) = metric_points(otel_metrics, otel.METRIC_WEBSOCKET_CONNECTIONS)
    assert connections.value == 0


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
async def test_connect_needs_no_event_context(
    monkeypatch: pytest.MonkeyPatch, mode: str
):
    """A socket connects when no event context is set.

    A harness that drives the namespace directly, such as the benchmarks, has
    no request scope.

    Args:
        monkeypatch: Environment fixture.
        mode: The session token mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    app = App(_state=State)
    app._state_manager = StateManagerMemory()
    app._session_token_manager = SessionTokenManager("connect", secrets=(b"s" * 32,))
    namespace = EventNamespace("/event", app)
    namespace._token_manager = LocalTokenManager()
    namespace.emit = AsyncMock()

    await namespace.on_connect("sid", _connect_environ())

    token = namespace.sid_to_token["sid"]
    assert namespace.token_to_sid == {token: "sid"}
    assert ("sid" in namespace._sessions) is (mode != "off")


STATE_JS = Templates.Dirs.WEB_TEMPLATE / "utils/state.js"


def test_result_event_matches_handler_and_frontend():
    """The result socket event reaches on_result, under the name state.js emits."""
    assert f"on_{constants.SocketEvent.RESULT}" == EventNamespace.on_result.__name__
    (frontend_name,) = re.findall(
        r'^const RESULT_EVENT = "(.*)";$', STATE_JS.read_text(), re.MULTILINE
    )
    assert frontend_name == constants.SocketEvent.RESULT


def test_connect_page_key_matches_frontend():
    """The page id rides in the connect auth under the key the namespace reads."""
    assert re.findall(r"^ {6}(\w+): PAGE_ID,$", STATE_JS.read_text(), re.MULTILINE) == [
        constants.CompileVars.CONNECT_AUTH_PAGE
    ]


def test_connect_token_key_matches_frontend():
    """The client token rides in the connect auth under the key the namespace reads."""
    assert re.findall(
        r"^ {6}(\w+): getToken\(\),$", STATE_JS.read_text(), re.MULTILINE
    ) == [constants.CompileVars.CONNECT_AUTH_TOKEN]


@pytest.mark.asyncio
async def test_on_result_settles_a_call_by_its_request_id(
    event_namespace_with_processor_mock: EventNamespace,
):
    """A result goes to the call with its rid from any socket; a malformed one is dropped.

    Args:
        event_namespace_with_processor_mock: Namespace with a mocked processor.
    """
    namespace = event_namespace_with_processor_mock
    resolve = cast(Mock, namespace.app.event_processor._browser_calls.resolve)
    outcome = {"rid": "r1", "json": "1"}
    # The tab may have been given a new token since, so the sid is not consulted.
    await namespace.on_result("unknown-sid", outcome)
    resolve.assert_called_once_with("r1", outcome)

    resolve.reset_mock()
    await namespace.on_result("sid1")
    await namespace.on_result("sid1", ["r1"])
    await namespace.on_result("sid1", {"rid": 1, "json": "1"})
    resolve.assert_not_called()


def test_page_of_only_for_a_live_socket_on_this_instance(
    event_namespace_with_processor_mock: EventNamespace,
):
    """Browser calls go only to a tab whose socket is live on this instance.

    Args:
        event_namespace_with_processor_mock: Namespace with a mocked processor.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace._token_manager
    manager.token_to_socket["local"] = SocketRecord(
        instance_id=manager.instance_id, sid="sid1"
    )
    manager.token_to_socket["remote"] = SocketRecord(instance_id="other", sid="sid2")
    namespace._sid_pages["sid1"] = PageId("p1")
    tokens = [ClientToken(token) for token in ("local", "remote", "missing")]
    assert [namespace._page_of(token) for token in tokens] == ["p1", None, None]
    # A socket that disconnected has no page, before its token is unlinked.
    namespace.on_disconnect("sid1")
    assert namespace._page_of(tokens[0]) is None


async def _start_browser_call(
    namespace: EventNamespace, processor: EventProcessor
) -> tuple[asyncio.Task[Any], RequestId]:
    """Start an awaited browser call to token ``tok`` and wait for its event to reach the socket.

    Args:
        namespace: The namespace the event is emitted on.
        processor: The event processor that makes the call.

    Returns:
        The task awaiting the call, and its request id.
    """
    sent = asyncio.Event()
    emit = cast(AsyncMock, namespace.emit_update)
    emit.reset_mock(side_effect=True)
    emit.side_effect = lambda *_args, **_kwargs: sent.set()
    assert processor._root_context is not None
    call_frontend = processor._root_context.call_frontend_impl
    assert call_frontend is not None
    task = asyncio.create_task(
        call_frontend(ClientToken("tok"), Event(name="_call_script", payload={}), None)
    )
    await sent.wait()
    (update,) = [call.kwargs["update"] for call in emit.await_args_list]
    return task, update.events[0].payload["rid"]


def _namespace_with_browser_calls() -> tuple[EventNamespace, EventProcessor]:
    """Make an event namespace whose app awaits browser calls with a real event processor.

    Returns:
        The namespace, with a recording emit, and the processor.
    """
    app = App()
    namespace = EventNamespace("/event", app)
    namespace._token_manager = LocalTokenManager()
    namespace.emit = AsyncMock()
    namespace.emit_update = AsyncMock()
    processor = app._event_processor = EventProcessor(browser_call_grace_period=5)
    processor.configure(event_namespace=namespace)
    return namespace, processor


async def _disconnect(namespace: EventNamespace, sid: str) -> None:
    """Disconnect a socket and wait for its token to be unlinked.

    Args:
        namespace: The event namespace.
        sid: The Socket.IO session id.
    """
    cleanup = namespace.on_disconnect(sid)
    assert cleanup is not None
    await cleanup


async def _refused_connect(
    namespace: EventNamespace,
    sid: str,
    page: str,
    during_boot: Callable[[], Awaitable[Any]] | None = None,
) -> None:
    """Connect token ``tok`` from a page with a boot event that fails, refusing the connect.

    Args:
        namespace: The event namespace.
        sid: The Socket.IO session id.
        page: The page load the socket connects from.
        during_boot: Run while the boot event is processed, before it fails.
    """

    async def refuse(sid: str, data: Any) -> None:
        if during_boot is not None:
            await during_boot()
        msg = "bad boot event"
        raise ValueError(msg)

    namespace.on_event = AsyncMock(side_effect=refuse)
    boot = {"name": "state.hydrate_and_load", "payload": {}, "router_data": {}}
    assert (
        await namespace.on_connect(
            sid, {}, {"token": "tok", "page": page, "event": boot}
        )
        is False
    )
    # The refused connect unlinks its token in a task of its own.
    await asyncio.sleep(0)
    assert sid not in namespace.sid_to_token


@pytest.mark.asyncio
async def test_browser_calls_follow_their_page_across_socket_connects():
    """An awaited call survives its page reconnecting, and fails at once when the page is gone.

    The socket's connect and disconnect handlers tell the event processor
    which page load each token's socket belongs to.
    """
    namespace, processor = _namespace_with_browser_calls()

    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok", "page": "p1"})
        reconnected, rid = await _start_browser_call(namespace, processor)
        # Another tab connecting with the token while its socket is live is a
        # duplicate, given a new token: it does not fail the first tab's call.
        await namespace.on_connect("dup", {}, {"token": "tok", "page": "p9"})
        assert namespace.sid_to_token["dup"] != "tok"
        await _disconnect(namespace, "sid1")
        await namespace.on_connect("sid2", {}, {"token": "tok", "page": "p1"})
        await namespace.on_result("sid2", {"rid": rid, "json": "1"})
        assert await reconnected == 1

        reloaded, _ = await _start_browser_call(namespace, processor)
        await _disconnect(namespace, "sid2")
        await namespace.on_connect("sid3", {}, {"token": "tok", "page": "p2"})
        with pytest.raises(exceptions.BrowserDisconnectedError) as exc_info:
            await reloaded
        assert str(exc_info.value) == PAGE_REPLACED

        # A reload connecting before its dropped socket is unlinked from the
        # token is given a new token, but its page is gone all the same.
        reloaded_early, _ = await _start_browser_call(namespace, processor)
        cleanup = namespace.on_disconnect("sid3")
        await namespace.on_connect("sid4", {}, {"token": "tok", "page": "p3"})
        assert namespace.sid_to_token["sid4"] != "tok"
        assert await _disconnected(reloaded_early) == (
            exceptions.BrowserDisconnectedError,
            PAGE_REPLACED,
        )
        assert cleanup is not None
        await cleanup
    assert processor._browser_calls._tabs == {}


async def _disconnected(task: asyncio.Task[Any]) -> tuple[type[BaseException], str]:
    """Wait for a browser call to fail, without hanging on one that never does.

    Args:
        task: The task awaiting the call.

    Returns:
        The type and message of the exception the call raised.
    """
    done, _ = await asyncio.wait([task], timeout=1)
    assert done == {task}
    exc = task.exception()
    assert exc is not None
    return type(exc), str(exc)


@pytest.mark.asyncio
async def test_a_frontend_without_a_page_id_fails_browser_calls_at_once():
    """A tab whose frontend predates awaited calls sends no page id, and a call to it fails at once.

    That frontend runs the script but never sends its result back, so the call
    would otherwise wait out its whole timeout.
    """
    namespace, processor = _namespace_with_browser_calls()
    assert processor._root_context is not None
    call_frontend = processor._root_context.call_frontend_impl
    assert call_frontend is not None
    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok"})
        emit = cast(AsyncMock, namespace.emit_update)
        emit.reset_mock()
        call = call_frontend(
            ClientToken("tok"), Event(name="_call_script", payload={}), None
        )
        with pytest.raises(exceptions.BrowserDisconnectedError) as exc_info:
            await asyncio.wait_for(call, 1)
    assert str(exc_info.value) == (
        "`_call_script` cannot run in the browser tab: the page runs a frontend "
        "built by an older version of Reflex, which cannot return a result. "
        "Rebuild the frontend (restart `reflex run`, or export the app again) "
        "and reload the page."
    )
    emit.assert_not_awaited()
    assert processor._browser_calls._futures == {}


@pytest.mark.asyncio
async def test_a_refused_reconnect_keeps_browser_calls_waiting_for_their_page():
    """A connect whose boot event fails counts as a disconnect for the tab's calls.

    A call can start while the boot event runs: the calls must still fail once
    another page connects with the token.
    """
    namespace, processor = _namespace_with_browser_calls()
    during_boot: list[asyncio.Task[Any]] = []

    async def start_call() -> None:
        during_boot.append((await _start_browser_call(namespace, processor))[0])

    replaced = (exceptions.BrowserDisconnectedError, PAGE_REPLACED)
    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok", "page": "p1"})
        before_drop, _ = await _start_browser_call(namespace, processor)
        await _disconnect(namespace, "sid1")
        await _refused_connect(namespace, "sid2", "p1")
        await namespace.on_connect("sid3", {}, {"token": "tok", "page": "p2"})
        assert await _disconnected(before_drop) == replaced

        await _disconnect(namespace, "sid3")
        await _refused_connect(namespace, "sid4", "p2", during_boot=start_call)
        await namespace.on_connect("sid5", {}, {"token": "tok", "page": "p3"})
        assert await _disconnected(during_boot[0]) == replaced
    assert processor._browser_calls._tabs == {}


@pytest.mark.asyncio
async def test_refused_reconnects_do_not_extend_the_grace_period():
    """The grace period runs from the disconnect until a connect is accepted.

    A tab whose connects keep being refused retries faster than the grace
    period: restarting it on each would keep its calls waiting forever.
    """
    namespace, processor = _namespace_with_browser_calls()
    tabs = processor._browser_calls._tabs
    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok", "page": "p1"})
        call, rid = await _start_browser_call(namespace, processor)
        await _disconnect(namespace, "sid1")
        timer = tabs[ClientToken("tok")].grace_timer
        assert timer is not None
        for sid in ("sid2", "sid3"):
            await _refused_connect(namespace, sid, "p1")
            assert tabs[ClientToken("tok")].grace_timer is timer
            assert not timer.cancelled()
        # A socket without a token is no tab coming back.
        await namespace.on_connect("no-token", {}, {"page": "p1"})
        assert not timer.cancelled()
        await namespace.on_connect("sid4", {}, {"token": "tok", "page": "p1"})
        assert timer.cancelled()
        assert tabs[ClientToken("tok")].grace_timer is None
        await namespace.on_result("sid4", {"rid": rid, "json": "1"})
        assert await call == 1
    assert tabs == {}


@pytest.mark.asyncio
async def test_a_tab_reconnecting_before_its_old_socket_dropped_keeps_its_token():
    """A tab whose old socket lingers half-open reconnects under its token, and its calls go on.

    The server still links the token to the old socket, but the reconnect
    comes from the same page load: it takes the token over, and the old socket
    is closed. Its disconnect then leaves the token alone.
    """
    namespace, processor = _namespace_with_browser_calls()
    processor.browser_call_grace_period = 0
    close_connection = AsyncMock()
    namespace._close_connection = close_connection
    emit = cast(AsyncMock, namespace.emit)
    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok", "page": "p1"})
        call, rid = await _start_browser_call(namespace, processor)
        await namespace.on_connect("sid2", {}, {"token": "tok", "page": "p1"})
        assert namespace.sid_to_token == {"sid2": "tok"}
        close_connection.assert_awaited_once_with(
            "sid1", "its tab reconnected as session sid2"
        )
        assert [
            sent.args[0] for sent in emit.await_args_list if sent.kwargs["to"] == "sid2"
        ] == ["session_token"]
        assert namespace.on_disconnect("sid1") is None
        await asyncio.sleep(0)
        assert not call.done()
        await namespace.on_result("sid2", {"rid": rid, "json": b"1"})
        assert await call == 1
    assert processor._browser_calls._tabs == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("has_processor", [True, False])
async def test_a_connect_that_raises_puts_its_browser_calls_in_their_grace_period(
    event_namespace_with_processor_mock: EventNamespace, has_processor: bool
):
    """A connect that raises after linking its token waits for the tab as a disconnect does.

    Args:
        event_namespace_with_processor_mock: The event namespace with session support.
        has_processor: Whether the app has an event processor.
    """
    namespace = event_namespace_with_processor_mock
    # Linked to the token before the failure, which the link raises after.
    namespace._token_manager = Mock(sid_to_token={"new_sid": "abc"})
    namespace._token_manager.disconnect_token = AsyncMock()
    namespace.link_token_to_sid = AsyncMock(side_effect=ValueError("link failed"))
    processor = Mock(browser_call_grace_period=5) if has_processor else None
    namespace.app._event_processor = processor

    with pytest.raises(ValueError, match=r"^link failed$"):
        await namespace.on_connect("new_sid", {}, {"token": "abc", "page": "p1"})
    assert namespace._token_manager.disconnect_token.await_args_list == [
        unittest.mock.call("abc", "new_sid")
    ]
    if processor is not None:
        assert processor._browser_calls.disconnect.call_args_list == [
            unittest.mock.call("abc", 5)
        ]
    assert "new_sid" not in namespace._sid_pages
