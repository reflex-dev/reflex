"""Browser session transport against a real Granian ASGI server."""

import asyncio
import contextlib
import json
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Literal
from unittest.mock import Mock

import httpx
import pytest
import socketio
from granian.constants import Interfaces
from reflex_base.registry import RegistrationContext
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

import reflex as rx
from reflex.event_namespace import (
    CONNECT_MESSAGE,
    HANDSHAKE_MESSAGE,
    PING_MESSAGE,
    PONG_MESSAGE,
)
from reflex.istate.manager.memory import StateManagerMemory
from reflex.state import BaseState
from reflex.testing import EmbeddedGranian


class _EventSocket(ABC):
    """A client of the backend's event socket that queues what the server sends.

    Attributes:
        tokens: The client tokens that the server assigns.
        sessions: The exchange credentials that the server sends.
        updates: The state updates.
    """

    def __init__(self, namespace: str):
        """Prepare the queues of one client.

        Args:
            namespace: The event namespace, which is also its path.
        """
        self.namespace = namespace
        self.tokens: asyncio.Queue[str] = asyncio.Queue()
        self.sessions: asyncio.Queue[str] = asyncio.Queue()
        self.updates: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

    def _queue(self, name: str) -> asyncio.Queue | None:
        """Get the queue that collects a server message.

        Args:
            name: The message name.

        Returns:
            The queue, or None for a message that the test does not watch.
        """
        return {
            "new_token": self.tokens,
            "session_token": self.sessions,
            "event": self.updates,
        }.get(name)

    @abstractmethod
    async def connect(
        self, origin: str, token: str | None = None, cookie: str | None = None
    ) -> None:
        """Open the socket as a tab does.

        Args:
            origin: The backend origin, which the tab's page shares.
            token: The client token to present, if any.
            cookie: The session cookie to send, if any.
        """

    @abstractmethod
    async def emit(self, name: str, data: Any) -> None:
        """Send a message.

        Args:
            name: The message name.
            data: Its payload.
        """

    @abstractmethod
    async def disconnect(self) -> None:
        """Close the socket."""


class _SocketIOEventSocket(_EventSocket):
    """The Socket.IO transport's client."""

    def __init__(self, namespace: str):
        """Register the queued messages with a Socket.IO client.

        Args:
            namespace: The event namespace, which is also its path.
        """
        super().__init__(namespace)
        self._client = socketio.AsyncClient(reconnection=False)
        for name in ("new_token", "session_token", "event"):
            queue = self._queue(name)
            assert queue is not None
            self._client.on(name, queue.put_nowait, namespace=namespace)

    async def connect(
        self, origin: str, token: str | None = None, cookie: str | None = None
    ) -> None:
        """Connect the Socket.IO client and its namespace.

        Args:
            origin: The backend origin, which the tab's page shares.
            token: The client token to present, if any.
            cookie: The session cookie to send, if any.
        """
        headers = {"Origin": origin}
        if cookie is not None:
            headers["Cookie"] = cookie
        await self._client.connect(
            origin,
            headers=headers,
            auth={"token": token} if token else None,
            namespaces=[self.namespace],
            socketio_path=self.namespace,
            transports=["websocket"],
        )

    async def emit(self, name: str, data: Any) -> None:
        """Emit a Socket.IO event on the namespace.

        Args:
            name: The event name.
            data: Its payload.
        """
        await self._client.emit(name, data, namespace=self.namespace)

    async def disconnect(self) -> None:
        """Disconnect the Socket.IO client."""
        await self._client.disconnect()


class _WebsocketEventSocket(_EventSocket):
    """The plain WebSocket transport's client."""

    def __init__(self, namespace: str):
        """Prepare a client without a connection.

        Args:
            namespace: The event namespace, which is also its path.
        """
        super().__init__(namespace)
        self._ws: ClientConnection | None = None
        self._reader: asyncio.Task | None = None

    async def connect(
        self, origin: str, token: str | None = None, cookie: str | None = None
    ) -> None:
        """Dial the event websocket, send the connect frame and wait for the handshake.

        Args:
            origin: The backend origin, which the tab's page shares.
            token: The client token to present, if any.
            cookie: The session cookie to send, if any.
        """
        headers = {"Origin": origin}
        if cookie is not None:
            headers["Cookie"] = cookie
        url = re.sub(r"^http", "ws", origin) + f"{self.namespace}/"
        self._ws = await connect(url, additional_headers=headers, proxy=None)
        auth = {"token": token} if token else {}
        await self._ws.send(json.dumps([CONNECT_MESSAGE, auth]))
        handshake = asyncio.get_running_loop().create_future()
        self._reader = asyncio.create_task(self._read(self._ws, handshake))
        await asyncio.wait_for(handshake, 5)

    async def _read(self, ws: ClientConnection, handshake: asyncio.Future) -> None:
        """Queue the server's messages and answer its pings until the socket closes.

        Args:
            ws: The connection.
            handshake: Resolved once the server acknowledges the connect.
        """
        with contextlib.suppress(ConnectionClosed):
            async for frame in ws:
                name, *args = json.loads(frame)
                if name == HANDSHAKE_MESSAGE:
                    handshake.set_result(None)
                elif name == PING_MESSAGE:
                    await ws.send(json.dumps([PONG_MESSAGE]))
                elif (queue := self._queue(name)) is not None:
                    queue.put_nowait(args[0] if args else None)

    async def emit(self, name: str, data: Any) -> None:
        """Send a message frame.

        Args:
            name: The message name.
            data: Its payload.
        """
        assert self._ws is not None
        await self._ws.send(json.dumps([name, data]))

    async def disconnect(self) -> None:
        """Close the websocket and wait for the reader to finish."""
        if self._ws is not None:
            await self._ws.close()
        if self._reader is not None:
            await self._reader


@pytest.mark.parametrize("transport", ["websocket", "socketio"])
async def test_granian_session_roundtrip(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    unused_tcp_port: int,
    transport: Literal["websocket", "socketio"],
):
    """Socket state works before cookie exchange and survives a bound reconnect.

    Args:
        monkeypatch: Environment and test-only compilation overrides.
        tmp_path: Isolated backend working directory.
        unused_tcp_port: Ephemeral port selected by pytest.
        transport: The event transport under test.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    monkeypatch.setenv("REFLEX_SECRET_KEY", "s" * 32)
    origin = f"http://127.0.0.1:{unused_tcp_port}"
    (tmp_path / "rxconfig.py").write_text(
        "import reflex as rx\nconfig = rx.Config("
        f"app_name='granian_session', api_url={origin!r}, transport={transport!r})\n",
        encoding="utf-8",
    )
    exchange_started, release_exchange = asyncio.Event(), asyncio.Event()

    def hold_exchange(asgi):
        """Delay only the HTTP credential exchange while WebSockets run.

        Args:
            asgi: The backend application.

        Returns:
            The gated ASGI application.
        """

        async def gated(scope, receive, send):
            """Run requests after any session exchange barrier.

            Args:
                scope: The request scope.
                receive: The request message receiver.
                send: The response message sender.
            """
            if scope["type"] == "http" and scope["path"] == "/_reflex/session":
                exchange_started.set()
                await release_exchange.wait()
            await asgi(scope, receive, send)

        return gated

    base_states = BaseState.__subclasses__()
    with RegistrationContext.ensure_context().fork() as registry:

        class CounterState(rx.State):
            """State served without a frontend build."""

            count: int = 0

            @rx.event
            def increment(self):
                """Increment the persisted counter."""
                self.count += 1

        app = rx.App(_state=CounterState, api_transformer=hold_exchange)
        app._state_manager = StateManagerMemory()
        monkeypatch.setattr(app, "_compile", Mock())
        server = EmbeddedGranian(
            app(), interface=Interfaces.ASGI, port=unused_tcp_port, log_enabled=False
        )
        server_task = asyncio.create_task(server.serve())
        namespace = registry.config.get_event_namespace()
        client = (
            _SocketIOEventSocket(namespace)
            if transport == "socketio"
            else _WebsocketEventSocket(namespace)
        )
        exchange_task = None

        async def increment(expected):
            """Wait for a real state event to return the expected delta.

            Args:
                expected: The expected counter value.
            """
            await client.emit(
                "event", {"name": f"{CounterState.get_full_name()}.increment"}
            )
            while True:
                update = await asyncio.wait_for(client.updates.get(), 5)
                if (
                    update["delta"]
                    .get(CounterState.get_full_name(), {})
                    .get("count_rx_state_")
                    == expected
                ):
                    return

        try:
            async with httpx.AsyncClient(base_url=origin) as http:
                for _ in range(200):
                    if server_task.done():
                        await server_task
                    try:
                        if (await http.get("/ping")).status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    await asyncio.sleep(0.025)
                else:
                    pytest.fail("Granian did not become ready")
                await client.connect(origin)
                token = await asyncio.wait_for(client.tokens.get(), 5)
                credential = await asyncio.wait_for(client.sessions.get(), 5)
                exchange_task = asyncio.create_task(
                    http.post(
                        "/_reflex/session",
                        json={"session_token": credential},
                        headers={"Origin": origin, "Reflex-Client-Token": token},
                    )
                )
                await asyncio.wait_for(exchange_started.wait(), 5)
                await increment(1)
                assert not exchange_task.done()
                release_exchange.set()
                response = await exchange_task
                assert response.status_code == 200, response.text
                assert response.json()["client_token"] == token
                # A loopback http:// page also gets the plain cookie, for Safari.
                set_cookies = response.headers.get_list("set-cookie")
                cookie = set_cookies[0].partition(";")[0]
                name = app._session_token_manager.cookie_name
                value = cookie.partition("=")[2]
                # The remaining lifetime depends on how long the exchange was held.
                assert [
                    re.sub(r"Max-Age=\d+", "Max-Age=N", header)
                    for header in set_cookies
                ] == [
                    (
                        f"__Host-{name}={value}; Path=/; Max-Age=N; HttpOnly; "
                        "SameSite=None; Secure; Partitioned"
                    ),
                    f"{name}={value}; Path=/; Max-Age=N; HttpOnly; SameSite=Lax",
                ]
                await client.disconnect()
                assert app.event_namespace is not None
                for _ in range(200):
                    if token not in app.event_namespace.token_to_sid:
                        break
                    await asyncio.sleep(0.025)
                else:
                    pytest.fail("Disconnected socket retained its client token")
                await client.connect(origin, token=token, cookie=cookie)
                await increment(2)
                assert client.tokens.empty()
                assert client.sessions.empty()
        finally:
            release_exchange.set()
            if exchange_task is not None:
                await asyncio.gather(exchange_task, return_exceptions=True)
            await client.disconnect()
            server.stop()
            await asyncio.wait_for(server_task, 10)

    # A later integration app must still satisfy production's base-state rules.
    assert BaseState.__subclasses__() == base_states
