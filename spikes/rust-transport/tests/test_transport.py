"""Tests of the Rust event socket through a real WebSocket client.

Build the extension first: see the README.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import pytest
import pytest_asyncio
import websockets
from reflex_rs_transport import RustSocketServer
from socketio import AsyncNamespace
from websockets.typing import Subprotocol

NAMESPACE = "/_event"
OPEN = '0{"sid":"<sid>","upgrades":[],"pingTimeout":<timeout>,"pingInterval":<interval>,"maxPayload":1000000}'


class Recorder(AsyncNamespace):
    """A namespace that records its calls and answers every event."""

    def __init__(self):
        """Create the namespace with no recorded call."""
        super().__init__(NAMESPACE)
        self.calls: list[tuple[Any, ...]] = []

    async def on_connect(self, sid: str, environ: dict, auth: Any) -> None:
        """Record a connect, refuse it when asked to, and greet the socket.

        Args:
            sid: The socket's id.
            environ: The environ of the upgrade request.
            auth: The payload of the connect packet.

        Raises:
            ConnectionRefusedError: If the auth asks for it.
        """
        self.calls.append((
            "connect",
            auth,
            environ.get("HTTP_X_TEST"),
            environ["asgi.scope"]["subprotocols"],
            environ["QUERY_STRING"],
        ))
        if auth and auth.get("refuse"):
            raise ConnectionRefusedError
        await self.emit("hello", {"to": auth}, to=sid)

    async def on_event(self, sid: str, data: dict) -> None:
        """Record an event and echo it, after a delay if it asks for one.

        Args:
            sid: The socket's id.
            data: The event's argument.
        """
        if delay := data.get("delay"):
            await asyncio.sleep(delay)
        self.calls.append(("event", data))
        await self.emit("event", {"echo": data}, to=sid)

    async def on_ping(self, sid: str) -> None:
        """Answer an event that has no argument.

        Args:
            sid: The socket's id.
        """
        await self.emit("ping", "pong", to=sid)

    def on_disconnect(self, sid: str, reason: str) -> None:
        """Record a disconnect.

        Args:
            sid: The socket's id.
            reason: Why the socket left.
        """
        self.calls.append(("disconnect", reason))


@pytest_asyncio.fixture(
    params=[frozenset(), frozenset({"json", "batch"})], ids=["python", "native"]
)
async def served(
    request: pytest.FixtureRequest,
) -> AsyncIterator[tuple[RustSocketServer, Recorder]]:
    """Serve a recorder namespace on a free port.

    Every test runs twice: with Python's JSON and one wake for each frame, and
    with the native JSON and batched frames.

    Args:
        request: The parts of the server to make native.

    Yields:
        The server and its namespace.
    """
    server = RustSocketServer(port=0, host="127.0.0.1", native=request.param)
    recorder = Recorder()
    server.register_namespace(recorder)
    async with server.lifespan():
        yield server, recorder


def url(server: RustSocketServer) -> str:
    """Get the URL the frontend would open.

    Args:
        server: The running server.

    Returns:
        The WebSocket URL of the event socket.
    """
    return f"ws://127.0.0.1:{server.port}/_event/?EIO=4&transport=websocket"


async def recv(socket: websockets.ClientConnection) -> str:
    """Receive one text frame, failing instead of waiting forever.

    Args:
        socket: The client connection.

    Returns:
        The frame.
    """
    frame = await asyncio.wait_for(socket.recv(), 5)
    assert isinstance(frame, str)
    return frame


async def join(socket: websockets.ClientConnection, auth: Any = None) -> str:
    """Open the Engine.IO session and connect to the namespace.

    Args:
        socket: The client connection.
        auth: The payload of the connect packet.

    Returns:
        The Socket.IO id the server gave the socket.
    """
    assert re.sub(r'"sid":"[\w-]{20}"', '"sid":"<sid>"', await recv(socket)) == (
        OPEN.replace("<timeout>", "120000").replace("<interval>", "25000")
    )
    await socket.send(f"40{NAMESPACE}," + (json.dumps(auth) if auth else ""))
    assert (
        await recv(socket)
        == f'42{NAMESPACE},["hello",{{"to":{json.dumps(auth, separators=(",", ":"))}}}]'
    )
    ack = await recv(socket)
    match = re.fullmatch(rf'40{NAMESPACE},\{{"sid":"([\w-]{{20}})"\}}', ack)
    assert match is not None, ack
    return match[1]


async def test_connect_event_disconnect(served: tuple[RustSocketServer, Recorder]):
    """A socket connects, exchanges events and leaves, frame for frame."""
    server, recorder = served
    async with websockets.connect(
        url(server),
        subprotocols=[Subprotocol("1.2.3")],
        additional_headers={"X-Test": "yes"},
    ) as socket:
        assert socket.subprotocol == "1.2.3"
        sid = await join(socket, {"token": "abc"})
        assert (environ := server.get_environ(sid)) is not None
        assert environ["HTTP_X_TEST"] == "yes"

        await socket.send(f'42{NAMESPACE},["event",{{"n":1,"text":"é,]"}}]')
        assert (
            await recv(socket)
            == f'42{NAMESPACE},["event",{{"echo":{{"n":1,"text":"é,]"}}}}]'
        )
        await socket.send(f'42{NAMESPACE},["ping"]')
        assert await recv(socket) == f'42{NAMESPACE},["ping","pong"]'
        # An engine.io ping from the client is answered without Python.
        await socket.send("2")
        assert await recv(socket) == "3"
        await socket.send(f"41{NAMESPACE},")
        # Frames are handled in order, so the disconnect is queued by now.
        await socket.send("2")
        assert await recv(socket) == "3"

    for _ in range(100):
        if recorder.calls[-1][0] == "disconnect":
            break
        await asyncio.sleep(0.01)
    assert recorder.calls == [
        ("connect", {"token": "abc"}, "yes", ["1.2.3"], "EIO=4&transport=websocket"),
        ("event", {"n": 1, "text": "é,]"}),
        ("disconnect", "client namespace disconnect"),
    ]
    assert server.get_environ(sid) is None
    assert server.stats()["connected"] == 0


async def test_events_of_a_socket_stay_in_order(
    served: tuple[RustSocketServer, Recorder],
):
    """A handler that suspends holds back the socket's later events."""
    server, recorder = served
    async with websockets.connect(url(server)) as socket:
        await join(socket)
        await socket.send(f'42{NAMESPACE},["event",{{"n":1,"delay":0.1}}]')
        await socket.send(f'42{NAMESPACE},["event",{{"n":2}}]')
        await socket.send(f'42{NAMESPACE},["event",{{"n":3,"delay":0.01}}]')
        await socket.send(f'42{NAMESPACE},["event",{{"n":4}}]')
        replies = [await recv(socket) for _ in range(4)]
    assert replies == [
        f'42{NAMESPACE},["event",{{"echo":{{"n":1,"delay":0.1}}}}]',
        f'42{NAMESPACE},["event",{{"echo":{{"n":2}}}}]',
        f'42{NAMESPACE},["event",{{"echo":{{"n":3,"delay":0.01}}}}]',
        f'42{NAMESPACE},["event",{{"echo":{{"n":4}}}}]',
    ]
    assert recorder.calls[1:5] == [
        ("event", {"n": 1, "delay": 0.1}),
        ("event", {"n": 2}),
        ("event", {"n": 3, "delay": 0.01}),
        ("event", {"n": 4}),
    ]


async def test_refused_connect(served: tuple[RustSocketServer, Recorder]):
    """A refused connect gets a connect error and never a disconnect."""
    server, recorder = served
    async with websockets.connect(url(server)) as socket:
        await recv(socket)
        await socket.send(f'40{NAMESPACE},{{"refuse":true}}')
        assert (
            await recv(socket)
            == f'44{NAMESPACE},{{"message":"Connection refused by server"}}'
        )
        # The socket is in no namespace: its events reach no handler.
        await socket.send(f'42{NAMESPACE},["event",{{"n":1}}]')
        await socket.send("2")
        assert await recv(socket) == "3"
    await asyncio.sleep(0.05)
    assert recorder.calls == [
        ("connect", {"refuse": True}, None, [], "EIO=4&transport=websocket")
    ]
    assert server.stats()["connected"] == 0


async def test_unknown_namespace(served: tuple[RustSocketServer, Recorder]):
    """A connect to a namespace the app did not register is refused in Rust."""
    server, recorder = served
    async with websockets.connect(url(server)) as socket:
        await recv(socket)
        await socket.send("40/other,")
        assert await recv(socket) == '44/other,"Unable to connect"'
    assert recorder.calls == []


async def test_bursts_from_many_sockets_are_all_answered(
    served: tuple[RustSocketServer, Recorder],
):
    """No message is left in the queue when many arrive around one wake.

    A wake lost between the Rust threads and the loop leaves a socket waiting
    for its reply. The race needs a message to arrive while the loop drains, so
    a server with that bug fails this test most times, not every time.
    """
    server, _ = served
    sockets, events = 64, 300

    async def client(index: int) -> list[str]:
        async with websockets.connect(url(server)) as socket:
            await join(socket)
            replies = []
            for n in range(events):
                await socket.send(f'42{NAMESPACE},["event",{{"s":{index},"n":{n}}}]')
                replies.append(await recv(socket))
            return replies

    results = await asyncio.wait_for(
        asyncio.gather(*(client(index) for index in range(sockets))), 30
    )
    assert results == [
        [
            f'42{NAMESPACE},["event",{{"echo":{{"s":{index},"n":{n}}}}}]'
            for n in range(events)
        ]
        for index in range(sockets)
    ]


async def test_server_disconnect(served: tuple[RustSocketServer, Recorder]):
    """The app closes a socket, whose handler hears of it."""
    server, recorder = served
    async with websockets.connect(url(server)) as socket:
        sid = await join(socket)
        await server.disconnect(sid)
        with pytest.raises(websockets.ConnectionClosed):
            await recv(socket)
    for _ in range(100):
        if len(recorder.calls) == 2:
            break
        await asyncio.sleep(0.01)
    assert recorder.calls == [
        ("connect", None, None, [], "EIO=4&transport=websocket"),
        ("disconnect", "server namespace disconnect"),
    ]


async def test_heartbeat():
    """The server pings, and drops a socket that does not answer in time."""
    server = RustSocketServer(
        port=0, host="127.0.0.1", ping_interval=0.1, ping_timeout=0.3
    )
    recorder = Recorder()
    server.register_namespace(recorder)
    async with server.lifespan(), websockets.connect(url(server)) as socket:
        assert re.sub(r'"sid":"[\w-]{20}"', '"sid":"<sid>"', await recv(socket)) == (
            OPEN.replace("<timeout>", "300").replace("<interval>", "100")
        )
        await socket.send(f"40{NAMESPACE},")
        assert await recv(socket) == f'42{NAMESPACE},["hello",{{"to":null}}]'
        await recv(socket)
        # Answered pings keep the socket well past the timeout.
        for _ in range(5):
            assert await recv(socket) == "2"
            await socket.send("3")
        assert recorder.calls == [
            ("connect", None, None, [], "EIO=4&transport=websocket")
        ]
        # Unanswered ones end it.
        with pytest.raises(websockets.ConnectionClosed):
            for _ in range(10):
                assert await recv(socket) == "2"
        await asyncio.sleep(0.05)
        assert recorder.calls == [
            ("connect", None, None, [], "EIO=4&transport=websocket"),
            ("disconnect", "ping timeout"),
        ]


async def test_other_requests_reach_the_upstream():
    """A connection that is not for the event socket goes upstream untouched."""
    requests: list[bytes] = []

    async def upstream(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        requests.append(await reader.readuntil(b"\r\n\r\n"))
        writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\n"pong"')
        await writer.drain()
        writer.close()

    backend = await asyncio.start_server(upstream, "127.0.0.1", 0)
    upstream_port = backend.sockets[0].getsockname()[1]
    server = RustSocketServer(port=0, host="127.0.0.1", upstream_port=upstream_port)
    recorder = Recorder()
    server.register_namespace(recorder)
    async with backend, server.lifespan():
        reader, writer = await asyncio.open_connection("127.0.0.1", server.port)
        request = b"GET /ping HTTP/1.1\r\nHost: example\r\n\r\n"
        writer.write(request)
        assert await asyncio.wait_for(reader.read(), 5) == (
            b'HTTP/1.1 200 OK\r\nContent-Length: 6\r\n\r\n"pong"'
        )
        writer.close()
        assert requests == [request]
        # The event socket on the same port is still the Rust server's.
        async with websockets.connect(url(server)) as socket:
            await join(socket)
        assert server.stats()["proxied"] == 1
