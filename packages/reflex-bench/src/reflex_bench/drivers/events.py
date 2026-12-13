"""An open-loop event generator that speaks reflex's event websocket over ``websockets``.

It measures what a user of a reflex app waits for: the time from the moment an
event *should* have been sent until the state delta that answers it arrives.

**Protocols.** One session is one websocket, one token and one state. reflex's
default transport is a plain JSON protocol at ``/_event``; releases before it,
from 0.8.23 on, and apps with ``transport="socketio"`` mount python-socketio at
``/_event/`` with the websocket transport only (engine.io 4, socket.io 5). A
:class:`Codec` frames each; :func:`detect_protocol` tells which one a backend
speaks, as a Socket.IO backend refuses the upgrade of ``/_event``. The plain
protocol::

    client  GET /_event?token=<uuid4>
    client  ["_connect",{"event":{"name":"...hydrate_and_load",...}}]   the boot event
    server  ["new_token","<token>"]  ["session_token","<credential>"]   (see below)
    server  ["_handshake",{"ping_interval":...,"protocol":2,...}]
    client  ["event",{"name":...,"payload":...,"router_data":...,"token":...}]
    server  ["event",{"delta":{...},"events":[...],"final":...}]
    server  ["_ping"]   client  ["_pong"]
    client  closes the websocket                  (the server closes with a code)

Socket.IO::

    client  GET /_event/?EIO=4&transport=websocket&token=<uuid4>
    server  0{"sid":...,"upgrades":[],"pingInterval":25000,"pingTimeout":...}
    client  40/_event,                            join the namespace
    server  40/_event,{"sid":...}                 (after "new_token" and "session_token")
    client  42/_event,["event",{"name":...,"payload":...,"router_data":...,"token":...}]
    server  42/_event,["event",{"delta":{...}}]   (0.8.23 adds "events" and "final")
    server  2   client  3                         engine.io ping and pong
    client  41/_event,                            leave the namespace

A session is primed like a page load until a delta sets ``is_hydrated``: on the
plain protocol its connect frame carries ``hydrate_and_load`` as the boot event,
as the frontend's does on a reconnect (an empty payload: the full state); on
Socket.IO it sends ``hydrate`` and ``on_load_internal`` once joined. Then it
sends the plan's :class:`LinkEvent` if it has one (joining a shared state
token), until a delta of the linked state acknowledges it. Every event carries
the token: 0.8.23 requires it, later releases ignore it.

A session is a browser's first visit: it holds no session cookie, and its
connect carries no token in its auth payload, the only place a backend with
browser sessions (0.12 on) reads one; the URL's token is for the releases
before. Such a backend gives the session a token (``new_token``) and a session
credential (``session_token``) before it acknowledges the connect, as it does a
new tab.

**Open, closed and fan-out loop.** In the open loop each session sends on a
fixed schedule whatever the server does, late events are sent at once (never
skipped), and latency counts from the *planned* send time, so a stall shows in
every event it delays: there is no coordinated omission. The closed loop sends
the next event when the previous one is answered; it measures capacity and
service time, never user latency. The fan-out loop is a closed loop of the
first session alone, whose event is answered once every session received its
delta: the service time is the broadcast time of a shared state.

**Correlation.** Each event carries a sequence number that the answering delta
echoes (:class:`EventShape`); per session the numbers increase. A delta for
``N`` while a lower number is outstanding counts as out of order, and the lower
numbers count as unanswered. Events without an answer by the end of the drain
count as unanswered; none is dropped. Sessions linked to one shared state
receive each other's deltas, so a shape with a ``client_var`` sends the
session's index as ``client`` and takes only the deltas echoing it as answers.

**Processes.** :class:`LoadRunner` shards the sessions round-robin over spawned
processes with one event loop each, starts their schedules together once every
session is primed, and merges what they measured into a :class:`LoadResult`.
:func:`open_sessions` primes sessions on the caller's loop without a load, for
measurements of idle sessions; :func:`hold_sessions` does the same in a spawned
process and keeps them open until told to close. Each pool of sessions detects
the protocol once, unless its :class:`Endpoint` names it.
"""

from __future__ import annotations

import array
import asyncio
import collections
import contextlib
import dataclasses
import json
import math
import multiprocessing
import multiprocessing.connection
import os
import select
import selectors
import signal
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
from abc import ABC, abstractmethod
from collections.abc import (
    AsyncIterator,
    Awaitable,
    Callable,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from dataclasses import dataclass
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from typing import Any, ClassVar, Literal

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from reflex_bench import stats

if sys.platform != "win32":
    import resource

Mode = Literal["open", "closed", "fanout"]
WireProtocol = Literal["websocket", "socketio"]

NAMESPACE = "/_event"
ROOT_STATE = "reflex___state____state"
HYDRATE_EVENT = f"{ROOT_STATE}.hydrate"
HYDRATE_AND_LOAD_EVENT = f"{ROOT_STATE}.hydrate_and_load"
ON_LOAD_EVENT = (
    f"{ROOT_STATE}.reflex___state____on_load_internal_state.on_load_internal"
)
HYDRATED_VAR = "is_hydrated_rx_state_"
# Message names of the plain protocol (reflex.event_namespace).
EVENT = "event"
CONNECT = "_connect"
HANDSHAKE = "_handshake"
PING = "_ping"
PONG = "_pong"
# The key of the boot event in the connect frame (CompileVars.CONNECT_AUTH_EVENT).
BOOT_KEY = "event"
# Socket.IO packets the plain protocol has no message for decode to these names.
OPENED = "_sio_open"
REFUSED = "_sio_refused"
DISCONNECTED = "_sio_disconnect"
CONTROL = frozenset({CONNECT, HANDSHAKE, PING, PONG, OPENED, REFUSED, DISCONNECTED})
# Socket.IO packets on reflex's namespace.
SIO_OPEN_PREFIX = "0"
SIO_CLOSE = "1"
SIO_PING = "2"
SIO_PONG = "3"
SIO_CONNECT_FRAME = f"40{NAMESPACE},"
SIO_DISCONNECT_FRAME = f"41{NAMESPACE},"
SIO_EVENT_PREFIX = f"42{NAMESPACE},"
SIO_CONNECT_ERROR_PREFIX = f"44{NAMESPACE},"
_COMPACT = (",", ":")

PRIME_TIMEOUT_S = 30.0
PRIME_CONCURRENCY = 64
MAX_FRAME_BYTES = 2**24
# Between the start signal and the first planned send, so every process gets it.
START_DELAY_S = 0.05
READY_MARGIN_S = 60.0
RESULT_MARGIN_S = 30.0
KILL_GRACE_S = 5.0

CPU_LIMIT = 0.75
LAG_FLOOR_S = 1e-3
LAG_SHARE = 0.1
SEND_RATE_SHARE = 0.98

HISTOGRAM_LO_S = 1e-5
HISTOGRAM_HI_S = 100.0
HISTOGRAM_BUCKETS = 120
RESPONSE_PERCENTILES = {"p50": 50, "p90": 90, "p99": 99, "p999": 99.9, "max": 100}
SERVICE_PERCENTILES = {"p50": 50, "p99": 99, "max": 100}
PRIME_PERCENTILES = {"p50": 50, "max": 100}


class ProtocolError(Exception):
    """The server sent a frame the generator does not speak."""


class LoadError(RuntimeError):
    """The load did not run: sessions could not start, a generator process failed, or it was stopped."""


def event(
    name: str,
    payload: Mapping[str, Any] | None,
    *,
    token: str,
    pathname: str = "/",
    query: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Build an event as the reflex frontend sends it.

    Args:
        name: The full event handler name.
        payload: The handler's arguments.
        token: The session's token.
        pathname: The page route the event comes from.
        query: The route's parameters, e.g. ``{"item_id": "42"}`` on
            ``/item/42`` of a ``/item/[item_id]`` page.

    Returns:
        The event.
    """
    router_data = {"pathname": pathname, "asPath": pathname, "query": dict(query or {})}
    return {
        "name": name,
        "payload": payload,
        "router_data": router_data,
        "token": token,
    }


def _message(text: str) -> list[Any] | None:
    """Decode a JSON message ``[name, *args]``.

    Args:
        text: The JSON.

    Returns:
        The message, or ``None`` when the text is not one.
    """
    try:
        message = json.loads(text)
    except ValueError:
        return None
    if isinstance(message, list) and message and isinstance(message[0], str):
        return message
    return None


def _ws_url(backend_url: str, path: str, query: Mapping[str, Any]) -> str:
    """Build a websocket URL on a backend.

    Args:
        backend_url: The backend's URL, e.g. ``http://localhost:8000``.
        path: The path below the backend's.
        query: The query parameters.

    Returns:
        The URL, ``wss`` for an ``https`` backend.
    """
    parts = urllib.parse.urlsplit(backend_url)
    return urllib.parse.urlunsplit((
        "wss" if parts.scheme == "https" else "ws",
        parts.netloc,
        f"{parts.path.rstrip('/')}{path}",
        urllib.parse.urlencode(query),
        "",
    ))


class Codec(ABC):
    """Frames reflex's event websocket in one protocol.

    Received frames decode to messages ``[name, *args]`` named as in the plain
    protocol; Socket.IO's open, refusal and disconnect packets, which it has
    no message for, decode to :data:`OPENED`, :data:`REFUSED` and
    :data:`DISCONNECTED`.
    """

    protocol: ClassVar[WireProtocol]
    # Whether the server greets with an engine.io open before the connect.
    greets: ClassVar[bool]
    # The hydration events to send once the server acknowledged the connect.
    load_events: ClassVar[tuple[str, ...]]
    # The frame that opens a session without hydrating it.
    join: ClassVar[str]
    # The server's keepalive.
    ping: ClassVar[str]
    # The answer to a ping.
    pong: ClassVar[str]
    # The frame that leaves the session before the websocket closes, if any.
    leave: ClassVar[str | None]

    @abstractmethod
    def url(self, backend_url: str, token: str | None = None) -> str:
        """Build the websocket URL of a session.

        Args:
            backend_url: The backend's URL, e.g. ``http://localhost:8000``.
            token: The session's token, which a reflex that reads it from the
                connect's auth payload ignores; None leaves it out.

        Returns:
            The URL.
        """

    @abstractmethod
    def join_frame(self, auth: Mapping[str, Any]) -> str:
        """Encode the frame that opens a session without hydrating it.

        Args:
            auth: The connect's auth payload, e.g. ``{"token": <token>}``.

        Returns:
            The frame.
        """

    @abstractmethod
    def emit(self, *args: Any) -> str:
        """Encode a message.

        Args:
            *args: The message name and its arguments.

        Returns:
            The frame.
        """

    @abstractmethod
    def parse(self, message: str | bytes) -> list[Any] | None:
        """Decode a received frame.

        Args:
            message: The frame.

        Returns:
            The message ``[name, *args]``, or ``None`` for a frame the
            protocol does not have.
        """

    @abstractmethod
    def connect_frame(
        self, *, token: str, pathname: str, query: Mapping[str, str] | None = None
    ) -> str:
        """Encode the frame that opens a session.

        Args:
            token: The session's token.
            pathname: The page route the session loads.
            query: The route's parameters.

        Returns:
            The frame; the plain protocol's carries the hydration as its boot
            event.
        """

    def event_frame(
        self,
        name: str,
        payload: Mapping[str, Any] | None,
        *,
        token: str,
        pathname: str = "/",
        query: Mapping[str, str] | None = None,
    ) -> str:
        """Encode an event as the reflex frontend sends it.

        Args:
            name: The full event handler name.
            payload: The handler's arguments.
            token: The session's token.
            pathname: The page route the event comes from.
            query: The route's parameters.

        Returns:
            The frame.
        """
        return self.emit(
            EVENT, event(name, payload, token=token, pathname=pathname, query=query)
        )


class WebsocketCodec(Codec):
    """reflex's plain protocol: every frame is a JSON message ``[name, *args]``."""

    protocol = "websocket"
    greets = False
    load_events = ()
    join = json.dumps([CONNECT, {}], separators=_COMPACT)
    ping = json.dumps([PING])
    pong = json.dumps([PONG])
    leave = None

    def url(self, backend_url: str, token: str | None = None) -> str:
        """Build the websocket URL of a session.

        Args:
            backend_url: The backend's URL, e.g. ``http://localhost:8000``.
            token: The session's token, None to leave it out.

        Returns:
            E.g. ``ws://localhost:8000/_event?token=<token>``.
        """
        return _ws_url(
            backend_url, NAMESPACE, {} if token is None else {"token": token}
        )

    def join_frame(self, auth: Mapping[str, Any]) -> str:
        """Encode the frame that opens a session without hydrating it.

        Args:
            auth: The connect's auth payload.

        Returns:
            ``["_connect",{...}]``.
        """
        return self.emit(CONNECT, dict(auth))

    def emit(self, *args: Any) -> str:
        """Encode a message.

        Args:
            *args: The message name and its arguments.

        Returns:
            ``[name, ...]``.
        """
        return json.dumps(args, separators=_COMPACT)

    def parse(self, message: str | bytes) -> list[Any] | None:
        """Decode a received frame.

        Args:
            message: The frame.

        Returns:
            The message, or ``None`` for a binary frame or one that is not a
            message.
        """
        return _message(message) if isinstance(message, str) else None

    def connect_frame(
        self, *, token: str, pathname: str, query: Mapping[str, str] | None = None
    ) -> str:
        """Encode the connect frame, with ``hydrate_and_load`` as its boot event.

        Args:
            token: The session's token.
            pathname: The page route the session loads.
            query: The route's parameters.

        Returns:
            ``["_connect",{"event":{...}}]``.
        """
        boot = event(
            HYDRATE_AND_LOAD_EVENT, {}, token=token, pathname=pathname, query=query
        )
        return self.emit(CONNECT, {BOOT_KEY: boot})


class SocketIOCodec(Codec):
    """python-socketio on reflex's namespace: engine.io 4 and socket.io 5 packets."""

    protocol = "socketio"
    greets = True
    load_events = (HYDRATE_EVENT, ON_LOAD_EVENT)
    join = SIO_CONNECT_FRAME
    ping = SIO_PING
    pong = SIO_PONG
    leave = SIO_DISCONNECT_FRAME

    def url(self, backend_url: str, token: str | None = None) -> str:
        """Build the websocket URL of a session.

        Args:
            backend_url: The backend's URL, e.g. ``http://localhost:8000``.
            token: The session's token, None to leave it out.

        Returns:
            E.g. ``ws://localhost:8000/_event/?EIO=4&transport=websocket&token=<token>``.
        """
        query: dict[str, Any] = {"EIO": 4, "transport": "websocket"}
        if token is not None:
            query["token"] = token
        return _ws_url(backend_url, f"{NAMESPACE}/", query)

    def join_frame(self, auth: Mapping[str, Any]) -> str:
        """Encode the namespace join, carrying the connect's auth payload.

        Args:
            auth: The connect's auth payload.

        Returns:
            ``40/_event,{...}``.
        """
        return self.join + json.dumps(auth, separators=_COMPACT)

    def emit(self, *args: Any) -> str:
        """Encode a socket.io event on reflex's namespace.

        Args:
            *args: The event name and its arguments.

        Returns:
            ``42/_event,[name, ...]``.
        """
        return SIO_EVENT_PREFIX + json.dumps(args, separators=_COMPACT)

    def parse(self, message: str | bytes) -> list[Any] | None:
        """Decode a received packet.

        Args:
            message: The frame.

        Returns:
            A socket.io event's arguments; :data:`PING` for an engine.io ping,
            :data:`HANDSHAKE` for the namespace ack, :data:`OPENED`,
            :data:`REFUSED` and :data:`DISCONNECTED` with the packet's data;
            ``None`` for anything else.
        """
        if not isinstance(message, str):
            return None
        if message.startswith(SIO_EVENT_PREFIX):
            return _message(message[len(SIO_EVENT_PREFIX) :])
        if message == SIO_PING:
            return [PING]
        if message.startswith(SIO_CONNECT_FRAME):
            return [HANDSHAKE, message[len(SIO_CONNECT_FRAME) :]]
        if message in {SIO_DISCONNECT_FRAME, SIO_CLOSE}:
            return [DISCONNECTED]
        if message.startswith(SIO_CONNECT_ERROR_PREFIX):
            return [REFUSED, message[len(SIO_CONNECT_ERROR_PREFIX) :]]
        if message.startswith(SIO_OPEN_PREFIX):
            return [OPENED, message[len(SIO_OPEN_PREFIX) :]]
        return None

    def connect_frame(
        self, *, token: str, pathname: str, query: Mapping[str, str] | None = None
    ) -> str:
        """Encode the namespace join; the hydration events follow its ack.

        Args:
            token: The session's token.
            pathname: The page route the session loads.
            query: The route's parameters.

        Returns:
            ``40/_event,``.
        """
        return self.join


CODECS: dict[WireProtocol, Codec] = {
    codec.protocol: codec for codec in (WebsocketCodec(), SocketIOCodec())
}


def end_reason(args: list[Any], frame: str | bytes) -> str | None:
    """Tell why a message ends the session, if it does.

    Args:
        args: The message.
        frame: Its raw frame.

    Returns:
        Why the server refused or disconnected the session, or ``None``.
    """
    name = args[0]
    if name == REFUSED:
        return f"the server refused {NAMESPACE}: {args[1]}"
    if name == DISCONNECTED:
        return f"the server disconnected the session ({frame!r})"
    return None


async def leave(ws: ClientConnection, codec: Codec) -> None:
    """Leave a session before its websocket closes, on a protocol that has a leave frame.

    Args:
        ws: The websocket.
        codec: Its protocol.
    """
    if codec.leave is not None:
        with contextlib.suppress(ConnectionClosed):
            await ws.send(codec.leave)


def is_hydrated(delta: Mapping[str, Any]) -> bool:
    """Tell whether a delta completes a hydration.

    Args:
        delta: The delta.

    Returns:
        Whether it sets the root state's ``is_hydrated``.
    """
    root = delta.get(ROOT_STATE)
    return root is not None and root.get(HYDRATED_VAR) is True


async def detect_protocol(
    backend_url: str, timeout: float = PRIME_TIMEOUT_S
) -> WireProtocol:
    """Find the protocol of a backend's event websocket.

    The plain protocol's endpoint accepts the websocket before the client
    sends anything; a Socket.IO backend refuses the upgrade of ``/_event``,
    its mount being ``/_event/``.

    Args:
        backend_url: The backend's URL, e.g. ``http://localhost:8000``.
        timeout: Seconds to wait for the websocket to open.

    Returns:
        ``websocket`` or ``socketio``.
    """
    try:
        async with connect(
            CODECS["websocket"].url(backend_url, str(uuid.uuid4())),
            proxy=None,
            open_timeout=timeout,
            ping_interval=None,
            close_timeout=1,
        ):
            return "websocket"
    except InvalidStatus:
        return "socketio"


async def resolve_codec(endpoint: Endpoint) -> Codec:
    """Find the codec of an endpoint's protocol, detecting it if the endpoint names none.

    Args:
        endpoint: The endpoint.

    Returns:
        The codec.
    """
    return CODECS[endpoint.protocol or await detect_protocol(endpoint.backend_url)]


def seq_payload(seq: int) -> dict[str, int]:
    """Build the payload of the playground's ``set_seq*`` handlers.

    Args:
        seq: The sequence number.

    Returns:
        ``{"seq": seq}``.
    """
    return {"seq": seq}


def schedule_ns(index: int, sessions: int, rate: float, span_ns: int) -> Iterator[int]:
    """Yield the planned send times of one session of an open loop.

    Sessions share the rate evenly and are offset by ``1 / rate``, so the
    events of all sessions together are evenly spaced.

    Args:
        index: The session's index.
        sessions: The number of sessions.
        rate: The total offered rate, in events per second.
        span_ns: The length of the schedule.

    Yields:
        Nanoseconds after the start, below ``span_ns``.
    """
    interval = sessions * 1e9 / rate
    offset = index * 1e9 / rate
    step = 0
    while (at := int(offset + step * interval)) < span_ns:
        yield at
        step += 1


def raise_fd_limit(connections: int) -> None:
    """Let this process, and the processes it starts, hold a socket per connection.

    Args:
        connections: How many sockets are needed, besides a margin.
    """
    if sys.platform == "win32":
        return
    wanted = connections + 256
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if soft != resource.RLIM_INFINITY and soft < wanted:
        limit = wanted if hard == resource.RLIM_INFINITY else min(wanted, hard)
        resource.setrlimit(resource.RLIMIT_NOFILE, (limit, hard))


@dataclass(frozen=True)
class EventShape:
    """What one benchmark event looks like on the wire.

    Attributes:
        name: The full event handler name, e.g.
            ``reflex___state____state.playground___state____bench_state.set_seq``.
        payload: Builds the payload from the sequence number. Plans are pickled
            into the generator processes, so it must be a module-level function,
            such as :func:`seq_payload`.
        delta_key: The state whose delta echoes the sequence number.
        seq_var: The var that echoes it, e.g. ``last_seq_rx_state_``.
        ordered: Whether the server answers a session's events in the order
            they were sent. Then an answer that overtakes an outstanding event
            means that event's answer was lost; background tasks, which may
            finish in any order, set it to ``False``.
        client_var: The var that echoes the payload's ``client``, e.g.
            ``last_client_rx_state_``. When set, every event carries the
            session's index as ``client``, and only a delta echoing it answers
            the session's events: the deltas a shared state fans out from other
            sessions carry their index instead.
    """

    name: str
    payload: Callable[[int], dict[str, Any]]
    delta_key: str
    seq_var: str
    ordered: bool = True
    client_var: str | None = None


@dataclass(frozen=True)
class LinkEvent:
    """An event every session sends once hydrated, before its load: joining a shared state.

    Attributes:
        name: The full event handler name, e.g.
            ``reflex___state____state.reflex___istate___shared____shared_state_base_internal.playground___state____board_state.join``.
        payload: The handler's arguments, e.g. ``{"token": "board-1"}``.
        delta_key: The linked state, whose next delta acknowledges the link.
    """

    name: str
    payload: Mapping[str, Any]
    delta_key: str


@dataclass(frozen=True)
class Endpoint:
    """Where sessions connect: a reflex backend and the page they load.

    Attributes:
        backend_url: The backend's URL, e.g. ``http://localhost:8000``.
        pathname: The page route the sessions hydrate and send events from.
        protocol: The protocol of its event websocket, or ``None`` to detect
            it (:func:`detect_protocol`) once per pool of sessions.
    """

    backend_url: str
    pathname: str = "/"
    protocol: WireProtocol | None = None


@dataclass(frozen=True, kw_only=True)
class LoadPlan:
    """One load run.

    Attributes:
        endpoint: The backend and page the sessions connect to.
        shape: The event every session sends.
        sessions: The number of sessions (browser tabs).
        mode: ``open`` sends on a schedule, ``closed`` after each answer, and
            ``fanout`` from the first session only, an event answered once
            every session received its delta.
        rate: The total offered rate of the open loop, in events per second;
            ``None`` for the other loops.
        warmup_s: Seconds of load before the measured window; not measured.
        duration_s: The measured window.
        drain_s: Seconds after the window to wait for outstanding answers.
        processes: The number of generator processes.
        cpus: The CPUs of the generator processes (Linux), or ``None``.
        link: An event every session sends once hydrated, before the load, or
            ``None``.
    """

    endpoint: Endpoint
    shape: EventShape
    sessions: int
    mode: Mode
    rate: float | None
    warmup_s: float
    duration_s: float
    drain_s: float = 5.0
    processes: int = 1
    cpus: Sequence[int] | None = None
    link: LinkEvent | None = None

    def __post_init__(self) -> None:
        """Check the plan.

        Raises:
            ValueError: On a rate that does not fit the mode, more processes than
                sessions, a fan-out over several processes, or negative times.
        """
        if self.mode == "open" and not (
            self.rate and self.rate > 0 and math.isfinite(self.rate)
        ):
            msg = "an open loop needs a finite positive rate"
            raise ValueError(msg)
        if self.mode != "open" and self.rate is not None:
            msg = (
                f"a {self.mode} loop sends as fast as it is answered and takes no rate"
            )
            raise ValueError(msg)
        if not 1 <= self.processes <= self.sessions:
            msg = f"{self.processes} processes for {self.sessions} sessions: need at least one session per process"
            raise ValueError(msg)
        if self.mode == "fanout" and self.processes != 1:
            msg = "a fan-out counts the arrivals at every session, so it runs in one process"
            raise ValueError(msg)
        if self.duration_s <= 0 or self.warmup_s < 0 or self.drain_s < 0:
            msg = "duration must be positive, warmup and drain not negative"
            raise ValueError(msg)


@dataclass(frozen=True)
class LoadResult:
    """What one load run measured; JSON-ready, without per-event data.

    Latencies are in seconds, as percentile maps (``p50``, ``p99``, ``max``, ...).
    Only events planned (open loop) or sent (closed loop) in the measured window
    count. The rates count what happened within the window; the drain after it
    only decides which events are ``unanswered``.

    In a fan-out, ``answered`` counts the events every session received, and
    ``service_s`` is the time until the last session had the delta.

    Attributes:
        sessions: The number of sessions.
        mode: ``open``, ``closed`` or ``fanout``.
        processes: The number of generator processes.
        cpus: The CPUs of the generator processes, or ``None``.
        warmup_s: The warmup before the window.
        duration_s: The length of the window.
        offered_rate: The planned rate (open loop), or ``None``.
        achieved_send_rate: Events sent within the window per second.
        answered_rate: Answers that arrived within the window per second: the
            throughput, ``sum(answered_per_second) / duration_s``.
        sent: The events sent.
        answered: The events answered by the end of the drain.
        answered_per_second: Answers that arrived in each second of the window:
            entry ``i`` counts those ``i`` to ``i + 1`` seconds after it
            started, merged over processes.
        unanswered: The events sent but not answered by the end of the drain.
        out_of_order: The answers that arrived while a lower sequence number
            was outstanding.
        session_errors: Why sessions failed, one entry per failed session.
        response_s: Answer time minus planned send time: the latency a user
            sees. Open loop only.
        service_s: Answer time minus actual send time.
        lag_s: Actual minus planned send time: how late the generator was.
            Open loop only.
        spread_s: Last minus first arrival of an event's delta over the
            sessions. Fan-out only.
        generator_cpu_fraction: The busiest generator process's CPU seconds per
            second of the window.
        prime_s: The time sessions took to connect, hydrate and link.
        histogram: Counts of the latencies in ``of`` (``response_s`` or
            ``service_s``) in log-spaced buckets from ``lo_s`` to ``hi_s``, so
            runs can be pooled for display.
        reply_frame: One raw frame that answered an event, for inspection.
    """

    sessions: int
    mode: Mode
    processes: int
    cpus: list[int] | None
    warmup_s: float
    duration_s: float
    offered_rate: float | None
    achieved_send_rate: float
    answered_rate: float
    sent: int
    answered: int
    answered_per_second: list[int]
    unanswered: int
    out_of_order: int
    session_errors: list[str]
    response_s: dict[str, float] | None
    service_s: dict[str, float] | None
    lag_s: dict[str, float] | None
    spread_s: dict[str, float] | None
    generator_cpu_fraction: float
    prime_s: dict[str, float] | None
    histogram: dict[str, Any]
    reply_frame: str | None

    def check(self) -> str | None:
        """Check that the generator kept up, so the result measures the server.

        The rules judge the generator alone: the send lag is actual minus
        planned send time, whatever the server did, and a lag tail inflates the
        response tail by as much.

        Returns:
            ``None``, or why the generator was saturated: a process used more
            than 75 % of a core, or, in the open loop, the send lag p99
            exceeded the larger of 1 ms and 10 % of the median response, or
            fewer than 98 % of the offered events went out in the window.
        """
        if self.generator_cpu_fraction > CPU_LIMIT:
            return (
                f"generator saturated: a generator process used"
                f" {100 * self.generator_cpu_fraction:.0f} % of a core"
                f" (limit {100 * CPU_LIMIT:.0f} %)"
            )
        if self.mode != "open":
            return None
        if self.lag_s is not None and self.response_s is not None:
            limit = max(LAG_FLOOR_S, LAG_SHARE * self.response_s["p50"])
            if self.lag_s["p99"] > limit:
                return (
                    f"generator saturated: send lag p99 {1e3 * self.lag_s['p99']:.2f} ms"
                    f" exceeds {1e3 * limit:.2f} ms (the larger of 1 ms and 10 % of"
                    " the median response)"
                )
        if (
            self.offered_rate is not None
            and self.achieved_send_rate < SEND_RATE_SHARE * self.offered_rate
        ):
            return (
                f"generator saturated: sent {self.achieved_send_rate:.0f} ev/s of the"
                f" {self.offered_rate:.0f} ev/s offered (under {100 * SEND_RATE_SHARE:.0f} %)"
            )
        return None

    def to_dict(self) -> dict[str, Any]:
        """Describe the result for a sample's extra data.

        Returns:
            Every field.
        """
        return dataclasses.asdict(self)

    def summary(self) -> dict[str, Any]:
        """Describe the result without its arrays.

        Returns:
            Every field but the histogram and the per-second counts.
        """
        return {
            name: value
            for name, value in self.to_dict().items()
            if name not in {"histogram", "answered_per_second"}
        }


class GeneratorSaturated(RuntimeError):  # noqa: N818 - the name states the verdict
    """The generator fell behind, so its result would measure the generator, not the server."""

    def __init__(self, reason: str, result: LoadResult) -> None:
        """Describe the failure with the result attached.

        Args:
            reason: What :meth:`LoadResult.check` found.
            result: The result.
        """
        super().__init__(f"{reason}; result: {json.dumps(result.summary())}")
        self.result = result


class _Frames:
    """Encodes a session's events; only the payload changes between them."""

    def __init__(
        self, codec: Codec, shape: EventShape, token: str, pathname: str, index: int
    ) -> None:
        """Split the event frame around its payload.

        Args:
            codec: The protocol's codec.
            shape: The event.
            token: The session's token.
            pathname: The page route.
            index: The session's index, sent as ``client`` for a shape with a
                ``client_var``.
        """
        self._payload = shape.payload
        self._client = {"client": index} if shape.client_var is not None else {}
        template = codec.event_frame(shape.name, None, token=token, pathname=pathname)
        head, marker, self._tail = template.partition('"payload":null')
        self._head = head + marker.removesuffix("null")

    def event(self, seq: int) -> str:
        """Encode one event.

        Args:
            seq: Its sequence number.

        Returns:
            The frame.
        """
        payload = json.dumps(
            {**self._payload(seq), **self._client}, separators=_COMPACT
        )
        return f"{self._head}{payload}{self._tail}"


class _Session:
    """One simulated browser tab: a websocket, a token and the events it sent.

    The arrays hold one entry per sent event, indexed by sequence number - 1;
    ``answered`` is 0 until the answering delta arrives.
    """

    def __init__(
        self,
        index: int,
        endpoint: Endpoint,
        shape: EventShape | None,
        link: LinkEvent | None = None,
    ) -> None:
        """Prepare the session; :meth:`prime` connects it.

        Args:
            index: The session's index among all sessions.
            endpoint: Where to connect.
            shape: The event it sends, or ``None`` for a session that only
                hydrates and stays open.
            link: The event it sends once hydrated, or ``None``.
        """
        self.index = index
        self.endpoint = endpoint
        self.shape = shape
        self.link = link
        self.token = str(uuid.uuid4())
        self.codec: Codec | None = None
        self.frames: _Frames | None = None
        self.ws: ClientConnection | None = None
        self.error: str | None = None
        self.prime_ns: int | None = None
        self.reply_frame: str | None = None
        self.planned = array.array("q")
        self.sent = array.array("q")
        self.answered = array.array("q")
        self.outstanding: collections.deque[int] = collections.deque()
        self.first_measured = sys.maxsize
        self.out_of_order = 0
        self.fanout: _Fanout | None = None
        self._hydrated = asyncio.Event()
        self._linked = asyncio.Event()
        self._idle = asyncio.Event()
        self._reader: asyncio.Task[None] | None = None
        self._closing = False

    def _frames(self) -> _Frames | None:
        """Encode the session's events with its current token.

        Returns:
            The encoder, or ``None`` for a session without events.
        """
        if self.shape is None:
            return None
        assert self.codec is not None
        return _Frames(
            self.codec, self.shape, self.token, self.endpoint.pathname, self.index
        )

    def _fail(self, reason: str) -> None:
        """Mark the session failed and wake whatever waits on it.

        Args:
            reason: Why; only the first reason is kept.
        """
        if self.error is None:
            self.error = reason
        self._hydrated.set()
        self._linked.set()
        self._idle.set()

    async def prime(self, gate: asyncio.Semaphore, codec: Codec) -> None:
        """Connect, open the session, hydrate like a page load and link; failures are recorded.

        Args:
            gate: Limits how many sessions connect at once.
            codec: The endpoint's protocol.
        """
        self.codec = codec
        self.frames = self._frames()
        async with gate:
            try:
                await asyncio.wait_for(self._open(codec), PRIME_TIMEOUT_S)
            except TimeoutError:
                step = "linked" if self._hydrated.is_set() else "hydrated"
                self._fail(f"not {step} within {PRIME_TIMEOUT_S:g} s")
            except Exception as exc:
                self._fail(f"could not connect: {type(exc).__name__}: {exc}")

    async def _open(self, codec: Codec) -> None:
        """Run the handshake, the hydration and the link event.

        Args:
            codec: The endpoint's protocol.

        Raises:
            ProtocolError: When the server does not open or refuses the session.
            ConnectionError: When the session failed while hydrating or linking.
        """
        started = time.perf_counter_ns()
        ws = self.ws = await connect(
            codec.url(self.endpoint.backend_url, self.token),
            proxy=None,
            open_timeout=None,
            max_size=MAX_FRAME_BYTES,
            ping_interval=None,
            close_timeout=1,
        )
        pathname = self.endpoint.pathname
        if codec.greets:
            greeting = await ws.recv()
            opened = codec.parse(greeting)
            if opened is None or opened[0] != OPENED:
                msg = f"the server did not open an engine.io session: {greeting[:40]!r}"
                raise ProtocolError(msg)
        await ws.send(codec.connect_frame(token=self.token, pathname=pathname))
        while True:
            message = await ws.recv()
            args = codec.parse(message)
            if args is None:
                msg = f"unexpected frame in the handshake: {message[:40]!r}"
                raise ProtocolError(msg)
            name = args[0]
            if name == HANDSHAKE:
                break
            if name == PING:
                await ws.send(codec.pong)
            elif name in CONTROL:
                msg = end_reason(args, message) or (
                    f"unexpected frame in the handshake: {message[:40]!r}"
                )
                raise ProtocolError(msg)
            else:
                # Events of the connect come first, e.g. a new token.
                self._on_emit(args, message, 0)
        self._reader = asyncio.create_task(self._read(ws, codec))
        for name in codec.load_events:
            await ws.send(
                codec.event_frame(name, {}, token=self.token, pathname=pathname)
            )
        await self._hydrated.wait()
        if self.error is not None:
            raise ConnectionError(self.error)
        if (link := self.link) is not None:
            await ws.send(
                codec.event_frame(
                    link.name, link.payload, token=self.token, pathname=pathname
                )
            )
            await self._linked.wait()
            if self.error is not None:
                raise ConnectionError(self.error)
        self.prime_ns = time.perf_counter_ns() - started

    async def _read(self, ws: ClientConnection, codec: Codec) -> None:
        """Receive frames until the websocket closes: answers, pings, tokens and disconnects.

        Args:
            ws: The websocket.
            codec: Its protocol.
        """
        parse = codec.parse
        try:
            async for message in ws:
                now = time.perf_counter_ns()
                args = parse(message)
                if args is None:
                    self._fail(f"unexpected frame: {message[:40]!r}")
                    return
                name = args[0]
                if name == PING:
                    await ws.send(codec.pong)
                elif name in CONTROL:
                    self._fail(
                        end_reason(args, message)
                        or f"unexpected frame: {message[:40]!r}"
                    )
                    return
                else:
                    self._on_emit(args, message, now)
        except ConnectionClosed as exc:
            if not self._closing:
                self._fail(f"the websocket closed: {exc}")
        else:
            if not self._closing:
                self._fail("the websocket closed")

    def _on_emit(self, args: list[Any], frame: str | bytes, now: int) -> None:
        """Handle a message from the server.

        Args:
            args: The message name and arguments.
            frame: The raw frame.
            now: When it arrived.
        """
        name = args[0]
        if name == EVENT:
            delta = args[1].get("delta")
            if not delta:
                return
            shape = self.shape
            if (
                shape is not None
                and (state := delta.get(shape.delta_key)) is not None
                and (seq := state.get(shape.seq_var))
                and (
                    shape.client_var is None
                    or state.get(shape.client_var) == self.index
                )
            ):
                if self.reply_frame is None and isinstance(frame, str):
                    self.reply_frame = frame
                if self.fanout is None:
                    self._answer(seq, now)
                else:
                    self.fanout.arrival(self.index, seq, now)
            # The linked state's delta acknowledges the link; the hydration
            # delta carries the state too, but comes before the link is sent.
            if (
                self._hydrated.is_set()
                and not self._linked.is_set()
                and self.link is not None
                and self.link.delta_key in delta
            ):
                self._linked.set()
            if not self._hydrated.is_set() and is_hydrated(delta):
                self._hydrated.set()
        elif name == "new_token":
            # reflex hands out a new token: the session presented none it owns,
            # or its token was in use by another session.
            self.token = args[1]
            self.frames = self._frames()
        elif name == "reload":
            # 0.8.23: the server lost the session's state and dropped the event.
            self._fail("the server asked the page to reload")

    def _answer(self, seq: int, now: int) -> None:
        """Match an answer to the outstanding event with its sequence number.

        Args:
            seq: The echoed sequence number.
            now: When the answer arrived.
        """
        outstanding = self.outstanding
        if not outstanding or seq < outstanding[0] or seq > len(self.sent):
            # A late answer to an event already counted as unanswered, or a repeat.
            return
        if seq == outstanding[0]:
            outstanding.popleft()
        else:
            assert self.shape is not None
            if self.shape.ordered:
                # The events before it lost their answers.
                while outstanding[0] != seq:
                    outstanding.popleft()
                outstanding.popleft()
            elif seq in outstanding:
                # It finished before an earlier event, which stays outstanding.
                outstanding.remove(seq)
            else:
                return
            if seq >= self.first_measured:
                self.out_of_order += 1
        self.answered[seq - 1] = now
        if not outstanding:
            self._idle.set()

    def _record(self, seq: int, planned: int, sent: int, measure_from: int) -> None:
        """Record an event about to be sent.

        Args:
            seq: Its sequence number.
            planned: When it was planned.
            sent: When it is sent.
            measure_from: The start of the measured window.
        """
        if planned >= measure_from and seq < self.first_measured:
            self.first_measured = seq
        self.planned.append(planned)
        self.sent.append(sent)
        self.answered.append(0)
        self.outstanding.append(seq)

    async def run(
        self, plan: LoadPlan, t0: int, measure_from: int, end: int, drain_until: int
    ) -> None:
        """Send the events of the plan's loop, then wait for the outstanding answers.

        Args:
            plan: The load plan.
            t0: The start of the schedule.
            measure_from: The start of the measured window.
            end: The end of the window, when sending stops.
            drain_until: When to stop waiting for answers.
        """
        try:
            if plan.mode == "open":
                await self._send_open(plan, t0, measure_from, end)
            else:
                timeout = (drain_until - time.perf_counter_ns()) / 1e9
                await asyncio.wait_for(
                    self._send_closed(t0, measure_from, end), timeout
                )
            await self._drain(drain_until)
        except TimeoutError:
            # The closed loop's last event stays unanswered.
            pass
        except ConnectionClosed as exc:
            self._fail(f"the websocket closed: {exc}")

    async def _send_open(
        self, plan: LoadPlan, t0: int, measure_from: int, end: int
    ) -> None:
        """Send on the session's schedule; late events go out at once.

        Args:
            plan: The load plan.
            t0: The start of the schedule.
            measure_from: The start of the measured window.
            end: The end of the window.
        """
        assert plan.rate is not None
        ws = self.ws
        frames = self.frames
        assert ws is not None
        assert frames is not None
        clock = time.perf_counter_ns
        schedule = schedule_ns(self.index, plan.sessions, plan.rate, end - t0)
        for seq, offset in enumerate(schedule, start=1):
            planned = t0 + offset
            now = clock()
            while now < planned:
                await asyncio.sleep((planned - now) / 1e9)
                now = clock()
            if self.error is not None:
                return
            self._record(seq, planned, now, measure_from)
            await ws.send(frames.event(seq))

    async def _send_closed(self, t0: int, measure_from: int, end: int) -> None:
        """Send the next event once the previous one is answered, until the window ends.

        Args:
            t0: The start.
            measure_from: The start of the measured window.
            end: The end of the window.
        """
        ws = self.ws
        frames = self.frames
        assert ws is not None
        assert frames is not None
        idle = self._idle
        clock = time.perf_counter_ns
        await asyncio.sleep(max(0, t0 - clock()) / 1e9)
        seq = 0
        while self.error is None and (now := clock()) < end:
            seq += 1
            self._record(seq, now, now, measure_from)
            idle.clear()
            await ws.send(frames.event(seq))
            await idle.wait()

    async def _drain(self, until: int) -> None:
        """Wait until every sent event is answered, the session fails or time is up.

        Args:
            until: When to give up.
        """
        while self.outstanding and self.error is None:
            remaining = (until - time.perf_counter_ns()) / 1e9
            if remaining <= 0:
                return
            self._idle.clear()
            if not self.outstanding:
                return
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._idle.wait(), remaining)

    async def close(self) -> None:
        """Leave the session and close the websocket."""
        self._closing = True
        ws, codec = self.ws, self.codec
        if ws is not None:
            assert codec is not None
            if self.error is None:
                await leave(ws, codec)
            await ws.close()
        if self._reader is not None:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reader


class SessionPool:
    """Sessions on the running event loop, primed together and closed together.

    Priming connects each session and hydrates it like a page load; a session
    that fails records why instead of raising. Between :meth:`prime` and
    :meth:`close` the sessions stay open and answer the server's pings.
    """

    def __init__(
        self,
        endpoint: Endpoint,
        indices: Iterable[int],
        shape: EventShape | None = None,
        link: LinkEvent | None = None,
    ) -> None:
        """Prepare the sessions; nothing connects yet.

        Args:
            endpoint: Where they connect.
            indices: Their indices among all sessions of a load.
            shape: The event they send, or ``None`` for idle sessions.
            link: The event they send once hydrated, or ``None``.
        """
        self.endpoint = endpoint
        self.sessions = [_Session(index, endpoint, shape, link) for index in indices]

    @property
    def errors(self) -> list[str]:
        """Describe the sessions that failed.

        Returns:
            ``session <index>: <reason>`` per failed session, so far.
        """
        return [f"session {s.index}: {s.error}" for s in self.sessions if s.error]

    async def prime(self) -> None:
        """Find the protocol, then connect, hydrate and link every session, up to ``PRIME_CONCURRENCY`` at a time."""
        try:
            codec = await resolve_codec(self.endpoint)
        except Exception as exc:
            for session in self.sessions:
                session._fail(f"could not connect: {type(exc).__name__}: {exc}")
            return
        gate = asyncio.Semaphore(PRIME_CONCURRENCY)
        await asyncio.gather(*(session.prime(gate, codec) for session in self.sessions))

    async def close(self) -> None:
        """Leave the sessions and close every websocket."""
        await asyncio.gather(*(session.close() for session in self.sessions))


@contextlib.asynccontextmanager
async def open_sessions(
    endpoint: Endpoint, count: int, shape: EventShape | None = None
) -> AsyncIterator[SessionPool]:
    """Prime sessions on the running loop and close them when the context ends.

    Args:
        endpoint: Where they connect.
        count: How many.
        shape: The event they send, or ``None`` for idle sessions.

    Yields:
        The primed pool; check its ``errors``.
    """
    pool = SessionPool(endpoint, range(count), shape)
    try:
        await pool.prime()
        yield pool
    finally:
        await pool.close()


@dataclass
class _Shard:
    """What one generator process measured, sent back to the parent.

    Attributes:
        sessions: The number of sessions.
        errors: Why sessions failed.
        prime_ns: The priming times of the primed sessions.
        sent: The measured events sent.
        sent_in_window: Those sent before the window ended.
        answered: Those answered.
        answered_per_second: Those answered before the window ended, per second
            of the window.
        out_of_order: Answers that overtook an outstanding event.
        response_ns: Answer minus planned send time, per answered event.
        service_ns: Answer minus actual send time, per answered event.
        lag_ns: Actual minus planned send time, per sent event.
        spread_ns: Last minus first arrival over the sessions, per answered
            event of a fan-out.
        cpu_fraction: The process's CPU seconds per second of the window.
        reply_frame: One frame that answered an event.
    """

    sessions: int
    errors: list[str]
    prime_ns: list[int]
    sent: int = 0
    sent_in_window: int = 0
    answered: int = 0
    answered_per_second: list[int] = dataclasses.field(default_factory=list)
    out_of_order: int = 0
    response_ns: array.array = dataclasses.field(
        default_factory=lambda: array.array("q")
    )
    service_ns: array.array = dataclasses.field(
        default_factory=lambda: array.array("q")
    )
    lag_ns: array.array = dataclasses.field(default_factory=lambda: array.array("q"))
    spread_ns: array.array = dataclasses.field(default_factory=lambda: array.array("q"))
    cpu_fraction: float = 0.0
    reply_frame: str | None = None

    def add(self, session: _Session, measure_from: int, end: int) -> None:
        """Add a session's measured events.

        Args:
            session: The session.
            measure_from: The start of the measured window.
            end: Its end.
        """
        self.out_of_order += session.out_of_order
        if self.reply_frame is None:
            self.reply_frame = session.reply_frame
        planned, sent, answered = session.planned, session.sent, session.answered
        per_second = self.answered_per_second
        for index in range(session.first_measured - 1, len(sent)):
            sent_at = sent[index]
            self.sent += 1
            self.sent_in_window += sent_at < end
            self.lag_ns.append(sent_at - planned[index])
            if received := answered[index]:
                self.answered += 1
                self.service_ns.append(received - sent_at)
                self.response_ns.append(received - planned[index])
                if received < end:
                    per_second[(received - measure_from) // 1_000_000_000] += 1


async def _run_sessions(
    plan: LoadPlan,
    indices: Iterable[int],
    start: Callable[[list[str]], Awaitable[int | None]],
) -> _Shard:
    """Prime some sessions, run them from a common start, and measure them.

    Args:
        plan: The load plan.
        indices: The sessions of this process.
        start: Given the priming errors, returns the start of the schedule
            (a ``perf_counter_ns`` time), or ``None`` to stop.

    Returns:
        The measurements.
    """
    pool = SessionPool(plan.endpoint, indices, plan.shape, plan.link)
    await pool.prime()
    sessions = pool.sessions
    shard = _Shard(
        sessions=len(sessions),
        errors=[],
        prime_ns=[s.prime_ns for s in sessions if s.prime_ns is not None],
        answered_per_second=[0] * math.ceil(plan.duration_s),
    )
    try:
        t0 = await start(pool.errors)
        if t0 is not None:
            measure_from = t0 + int(plan.warmup_s * 1e9)
            end = measure_from + int(plan.duration_s * 1e9)
            drain_until = end + int(plan.drain_s * 1e9)
            fanout = _Fanout(sessions) if plan.mode == "fanout" else None
            if fanout is None:
                senders = sessions
                work = asyncio.gather(
                    *(s.run(plan, t0, measure_from, end, drain_until) for s in sessions)
                )
            else:
                senders = sessions[:1]
                work = fanout.sender.run(plan, t0, measure_from, end, drain_until)
            shard.cpu_fraction = await _measure_cpu(work, measure_from, end)
            for session in senders:
                shard.add(session, measure_from, end)
            if fanout is not None:
                shard.spread_ns.extend(fanout.measured_spread())
    finally:
        await pool.close()
    shard.errors = pool.errors
    return shard


class _Fanout:
    """The arrivals of one sender's deltas at every session, answering an event once all have it.

    The sender runs the closed loop, so one event is in flight at a time; its
    delta reaches the sender like any other session's.
    """

    def __init__(self, sessions: Sequence[_Session]) -> None:
        """Route every session's arrivals here.

        Args:
            sessions: The linked sessions; the first one sends.
        """
        self.sender = sessions[0]
        self._sessions = len(sessions)
        self._spread = array.array("q")
        self._seq = 0
        self._first = 0
        self._pending = 0
        self._got = bytearray(self._sessions)
        for session in sessions:
            session.fanout = self

    def arrival(self, index: int, seq: int, now: int) -> None:
        """Count a session's arrival of the event in flight.

        Args:
            index: The session.
            seq: The sequence number the delta echoes.
            now: When it arrived.
        """
        sender = self.sender
        if seq != len(sender.sent):
            # A late delta of an event the loop gave up on.
            return
        if seq != self._seq:
            self._seq, self._first, self._pending = seq, now, self._sessions
            self._got[:] = bytes(self._sessions)
            self._spread.extend([0] * (seq - len(self._spread)))
        if self._got[index]:
            return
        self._got[index] = 1
        self._pending -= 1
        if self._pending == 0:
            self._spread[seq - 1] = now - self._first
            sender._answer(seq, now)

    def measured_spread(self) -> Iterator[int]:
        """Yield the spread of each answered event of the measured window.

        Yields:
            Last minus first arrival, in nanoseconds.
        """
        sender = self.sender
        for index in range(sender.first_measured - 1, len(self._spread)):
            if sender.answered[index]:
                yield self._spread[index]


async def _measure_cpu(work: Awaitable[Any], start: int, end: int) -> float:
    """Run work and measure this process's CPU use between two times.

    Args:
        work: The work.
        start: The start of the measured window.
        end: Its end.

    Returns:
        CPU seconds per second of the window (or of the part that ran).
    """
    loop = asyncio.get_running_loop()
    marks: list[tuple[int, float]] = []

    def mark() -> None:
        marks.append((time.perf_counter_ns(), time.process_time()))

    now = time.perf_counter_ns()
    handles = [loop.call_later(max(0, at - now) / 1e9, mark) for at in (start, end)]
    try:
        await work
    finally:
        for handle in handles:
            handle.cancel()
    if not marks:
        return 0.0
    if len(marks) == 1:
        mark()
    (wall0, cpu0), (wall1, cpu1) = marks
    return (cpu1 - cpu0) / ((wall1 - wall0) / 1e9) if wall1 > wall0 else 0.0


if sys.platform == "linux":

    class _PreciseEpollSelector(selectors.EpollSelector):
        """An epoll selector whose timeouts have microsecond precision.

        ``epoll_wait`` counts whole milliseconds, so asyncio timers would fire
        up to a millisecond late; ``select`` on the epoll descriptor counts
        microseconds and wakes on the same readiness.
        """

        def select(
            self, timeout: float | None = None
        ) -> list[tuple[selectors.SelectorKey, int]]:
            """Wait for readiness or the timeout.

            Args:
                timeout: Seconds to wait; ``None`` waits forever.

            Returns:
                The ready keys and events.
            """
            if timeout is not None and timeout > 0:
                select.select([self.fileno()], [], [], timeout)
                timeout = 0
            return super().select(timeout)


def event_loop() -> asyncio.AbstractEventLoop:
    """Create an event loop for sessions.

    Returns:
        On Linux, a loop whose timers keep microsecond precision; elsewhere the
        default loop (kqueue's timeouts are already precise).
    """
    if sys.platform == "linux":
        return asyncio.SelectorEventLoop(_PreciseEpollSelector())
    return asyncio.new_event_loop()


def _merge(plan: LoadPlan, shards: Sequence[_Shard]) -> LoadResult:
    """Merge what the generator processes measured.

    Args:
        plan: The load plan.
        shards: One measurement per process.

    Returns:
        The result.
    """
    open_loop = plan.mode == "open"
    response = [v for shard in shards for v in shard.response_ns]
    service = [v for shard in shards for v in shard.service_ns]
    latencies = response if open_loop else service
    sent = sum(shard.sent for shard in shards)
    answered = sum(shard.answered for shard in shards)
    answered_per_second = [
        sum(counts)
        for counts in zip(*(s.answered_per_second for s in shards), strict=True)
    ]
    return LoadResult(
        sessions=sum(shard.sessions for shard in shards),
        mode=plan.mode,
        processes=len(shards),
        cpus=None if plan.cpus is None else list(plan.cpus),
        warmup_s=plan.warmup_s,
        duration_s=plan.duration_s,
        offered_rate=plan.rate,
        achieved_send_rate=sum(s.sent_in_window for s in shards) / plan.duration_s,
        answered_rate=sum(answered_per_second) / plan.duration_s,
        sent=sent,
        answered=answered,
        answered_per_second=answered_per_second,
        unanswered=sent - answered,
        out_of_order=sum(shard.out_of_order for shard in shards),
        session_errors=[error for shard in shards for error in shard.errors],
        response_s=_summary(response, RESPONSE_PERCENTILES) if open_loop else None,
        service_s=_summary(service, SERVICE_PERCENTILES),
        lag_s=(
            _summary([v for s in shards for v in s.lag_ns], SERVICE_PERCENTILES)
            if open_loop
            else None
        ),
        spread_s=(
            _summary([v for s in shards for v in s.spread_ns], SERVICE_PERCENTILES)
            if plan.mode == "fanout"
            else None
        ),
        generator_cpu_fraction=max(shard.cpu_fraction for shard in shards),
        prime_s=_summary([v for s in shards for v in s.prime_ns], PRIME_PERCENTILES),
        histogram={
            "of": "response_s" if open_loop else "service_s",
            "lo_s": HISTOGRAM_LO_S,
            "hi_s": HISTOGRAM_HI_S,
            "counts": stats.log_histogram(
                (v / 1e9 for v in latencies),
                lo=HISTOGRAM_LO_S,
                hi=HISTOGRAM_HI_S,
                buckets=HISTOGRAM_BUCKETS,
            ),
        },
        reply_frame=next((s.reply_frame for s in shards if s.reply_frame), None),
    )


def _summary(
    values_ns: Sequence[int], spec: Mapping[str, float]
) -> dict[str, float] | None:
    """Summarize nanosecond values as percentiles in seconds.

    Args:
        values_ns: The values.
        spec: Name to percentile.

    Returns:
        Name to seconds, or ``None`` without values.
    """
    if not values_ns:
        return None
    found = stats.percentiles(values_ns, list(spec.values()))
    return {name: value / 1e9 for name, value in zip(spec, found, strict=True)}


async def wait_readable(conn: Connection) -> None:
    """Wait until a pipe has a message, or its other end closed.

    Args:
        conn: The pipe.
    """
    loop = asyncio.get_running_loop()
    readable = loop.create_future()
    fd = conn.fileno()
    loop.add_reader(fd, lambda: readable.done() or readable.set_result(None))
    try:
        await readable
    finally:
        loop.remove_reader(fd)


def spawn_process(
    target: Callable[..., None], *args: Any, name: str
) -> tuple[BaseProcess, Connection]:
    """Start a daemon process with a pipe to it.

    It is spawned, not forked: the harness runs hooks on threads.

    Args:
        target: The process's function; the child's end of the pipe is its
            last argument.
        *args: Its other arguments.
        name: The process's name.

    Returns:
        The started process and the parent's end of the pipe.
    """
    context = multiprocessing.get_context("spawn")
    conn, child = context.Pipe()
    proc = context.Process(target=target, args=(*args, child), name=name, daemon=True)
    proc.start()
    # Only the process holds the child's end now, so its exit closes the pipe.
    child.close()
    return proc, conn


def stop_processes(procs: Sequence[BaseProcess]) -> None:
    """Terminate started processes together, killing each one that does not exit in time.

    Args:
        procs: The processes.
    """
    for proc in procs:
        if proc.is_alive():
            proc.terminate()
    for proc in procs:
        proc.join(KILL_GRACE_S)
        if proc.is_alive():
            proc.kill()
            proc.join(KILL_GRACE_S)


def _ready_timeout(sessions: int) -> float:
    """Bound the wait for a process to prime its sessions.

    Args:
        sessions: The process's sessions.

    Returns:
        Seconds: a margin plus the prime timeout per batch of
        ``PRIME_CONCURRENCY`` sessions.
    """
    return READY_MARGIN_S + -(-sessions // PRIME_CONCURRENCY) * PRIME_TIMEOUT_S


def _check_started(errors: Sequence[str], sessions: int) -> None:
    """Fail when sessions could not start.

    Args:
        errors: Why sessions failed to prime.
        sessions: How many were to start.

    Raises:
        LoadError: With how many failed and the first reason.
    """
    if errors:
        msg = f"{len(errors)} of {sessions} sessions could not start; {errors[0]}"
        raise LoadError(msg)


def _report(conn: Connection, proc: BaseProcess, who: str) -> Any:
    """Receive a process's next report.

    Args:
        conn: The pipe to it, readable or closed.
        proc: The process.
        who: The process as messages name it, e.g. ``generator process 0``.

    Returns:
        The report's value.

    Raises:
        LoadError: When the process exited or reports a failure.
    """
    try:
        kind, value = conn.recv()
    except (EOFError, OSError):
        msg = f"{who} exited with code {proc.exitcode}"
        raise LoadError(msg) from None
    if kind == "error":
        msg = f"{who} failed:\n{value}"
        raise LoadError(msg)
    return value


def _serve(
    conn: Connection, sessions: int, main: Callable[[], Awaitable[None]]
) -> None:
    """Run a spawned process's work on a fresh loop, reporting a failure to the parent.

    Args:
        conn: The pipe to the parent.
        sessions: The sessions the work opens.
        main: Starts the work, which reports its results itself.
    """
    # The parent decides when to stop, also on Ctrl-C.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        raise_fd_limit(sessions)
        event_loop().run_until_complete(main())
    except BaseException:
        with contextlib.suppress(OSError):
            conn.send(("error", traceback.format_exc()))


async def _handshake(conn: Connection, errors: list[str]) -> int | None:
    """Report the primed sessions to the parent and wait for the start.

    From the start on, the pipe is watched: when the parent exits, however it
    exits, the run is cancelled and the process ends.

    Args:
        conn: The pipe to the parent.
        errors: Why sessions failed to prime.

    Returns:
        The start of the schedule, or ``None`` when the parent aborts.
    """
    conn.send(("ready", errors))
    await wait_readable(conn)
    kind, value = conn.recv()
    if kind != "go":
        return None
    # Anything more on the pipe means the parent stopped the run or died.
    loop = asyncio.get_running_loop()
    fd = conn.fileno()
    task = asyncio.current_task()
    assert task is not None

    def abort() -> None:
        loop.remove_reader(fd)
        task.cancel()

    loop.add_reader(fd, abort)
    return value


async def _load(plan: LoadPlan, indices: Sequence[int], conn: Connection) -> None:
    """Run a generator process's sessions on its CPUs and send the parent what they measured.

    Args:
        plan: The load plan.
        indices: The sessions of this process.
        conn: The pipe to the parent.
    """
    if plan.cpus is not None and hasattr(os, "sched_setaffinity"):
        os.sched_setaffinity(0, plan.cpus)
    shard = await _run_sessions(plan, indices, lambda errors: _handshake(conn, errors))
    conn.send(("result", shard))


def _worker(plan: LoadPlan, indices: Sequence[int], conn: Connection) -> None:
    """Run one generator process, reporting over a pipe.

    Args:
        plan: The load plan.
        indices: The sessions of this process.
        conn: The pipe to the parent.
    """
    _serve(conn, len(indices), lambda: _load(plan, indices, conn))


class LoadRunner:
    """Runs a load plan in spawned generator processes.

    :meth:`run` blocks until the result is in; :meth:`stop` kills the processes
    from any thread (a benchmark's ``conclude`` after a timed-out ``sample``),
    after which :meth:`run` raises. A runner runs once.
    """

    def __init__(self, plan: LoadPlan) -> None:
        """Plan the run; nothing starts yet.

        Args:
            plan: The load plan.
        """
        self.plan = plan
        self._lock = threading.Lock()
        self._procs: list[BaseProcess] = []
        self._conns: list[Connection] = []
        self._stopped = False

    def run(self, on_window: Callable[[str], None] | None = None) -> LoadResult:
        """Start the processes, prime every session, run the schedule and merge the results.

        Args:
            on_window: Called with ``"start"`` and ``"end"`` on this thread when
                the measured window starts and ends, e.g. to read the server's
                CPU counters.

        Returns:
            The merged result.

        Raises:
            LoadError: When sessions could not start, a process failed or timed
                out, or the runner was stopped.
        """
        plan = self.plan
        try:
            with self._lock:
                if self._stopped:
                    msg = "the load was stopped before it started"
                    raise LoadError(msg)
                for index in range(plan.processes):
                    proc, conn = spawn_process(
                        _worker,
                        plan,
                        range(index, plan.sessions, plan.processes),
                        name=f"reflex-bench-load-{index}",
                    )
                    self._procs.append(proc)
                    self._conns.append(conn)
            per_process = -(-plan.sessions // plan.processes)
            ready = self._collect("ready", _ready_timeout(per_process))
            _check_started(
                [error for errors in ready for error in errors], plan.sessions
            )
            t0 = time.perf_counter_ns() + int(START_DELAY_S * 1e9)
            for conn in self._conns:
                conn.send(("go", t0))
            measure_from = t0 + int(plan.warmup_s * 1e9)
            if on_window is not None:
                self._sleep_until(measure_from)
                on_window("start")
                self._sleep_until(measure_from + int(plan.duration_s * 1e9))
                on_window("end")
            shards = self._collect(
                "result",
                plan.warmup_s + plan.duration_s + plan.drain_s + RESULT_MARGIN_S,
            )
        finally:
            self.stop()
            for conn in self._conns:
                conn.close()
        return _merge(plan, shards)

    def _watched(self) -> list[Any]:
        """List what signals a message or a process exit.

        Returns:
            The pipes and the process sentinels.
        """
        return [*self._conns, *(proc.sentinel for proc in self._procs)]

    def _sleep_until(self, deadline: int) -> None:
        """Sleep until a time, or until a process reports or exits early.

        Args:
            deadline: A ``perf_counter_ns`` time.
        """
        while (remaining := deadline - time.perf_counter_ns()) > 0:
            if multiprocessing.connection.wait(self._watched(), remaining / 1e9):
                return

    def _collect(self, kind: str, timeout: float) -> list[Any]:
        """Receive one message of a kind from every process.

        Args:
            kind: ``ready`` or ``result``.
            timeout: Seconds to wait for all of them.

        Returns:
            The values, in process order.

        Raises:
            LoadError: When a process fails, exits, times out or is stopped.
        """
        deadline = time.monotonic() + timeout
        values: dict[int, Any] = {}
        while len(values) < len(self._conns):
            pending = [
                (index, conn)
                for index, conn in enumerate(self._conns)
                if index not in values
            ]
            remaining = deadline - time.monotonic()
            ready = multiprocessing.connection.wait(
                [conn for _, conn in pending]
                + [self._procs[index].sentinel for index, _ in pending],
                max(0.0, remaining),
            )
            if self._stopped:
                msg = "the load was stopped"
                raise LoadError(msg)
            if not ready:
                msg = f"generator processes sent no {kind} within {timeout:g} s"
                raise LoadError(msg)
            for index, conn in pending:
                proc = self._procs[index]
                if conn in ready or proc.sentinel in ready:
                    values[index] = _report(conn, proc, f"generator process {index}")
        return [values[index] for index in range(len(self._conns))]

    def stop(self) -> None:
        """Terminate the generator processes, killing those that do not exit.

        Safe to call from any thread and more than once.
        """
        with self._lock:
            self._stopped = True
            stop_processes(self._procs)


def run_load(
    plan: LoadPlan, on_window: Callable[[str], None] | None = None
) -> LoadResult:
    """Run a load plan in spawned generator processes.

    Args:
        plan: The load plan.
        on_window: Called with ``"start"`` and ``"end"`` at the edges of the
            measured window.

    Returns:
        The result; call :meth:`LoadResult.check` before trusting it.
    """
    return LoadRunner(plan).run(on_window)


async def _hold(endpoint: Endpoint, count: int, conn: Connection) -> None:
    """Prime idle sessions and keep them open until the parent closes them.

    Args:
        endpoint: Where they connect.
        count: How many.
        conn: The pipe to the parent.
    """
    async with open_sessions(endpoint, count) as pool:
        conn.send(("ready", pool.errors))
        # The parent asks to close, or its end of the pipe closes when it exits.
        await wait_readable(conn)
    conn.send(("closed", pool.errors))


def _hold_worker(endpoint: Endpoint, count: int, conn: Connection) -> None:
    """Run the process of a hold, reporting over a pipe.

    Args:
        endpoint: Where the sessions connect.
        count: How many.
        conn: The pipe to the parent.
    """
    _serve(conn, count, lambda: _hold(endpoint, count, conn))


class SessionHold:
    """Idle sessions in a spawned process: connected, hydrated and answering pings.

    The sessions send no events after priming, like browser tabs left open.
    :meth:`ready` waits until every session is primed, :meth:`close` leaves
    each session and closes its websocket, and :meth:`kill` ends the process from
    any thread (a benchmark's ``conclude`` after a timed-out ``sample``). A hold
    whose parent exits closes its sessions and ends.
    """

    def __init__(self, endpoint: Endpoint, count: int) -> None:
        """Plan the hold; nothing starts yet.

        Args:
            endpoint: Where the sessions connect.
            count: The number of sessions.
        """
        self.endpoint = endpoint
        self.count = count
        self._lock = threading.Lock()
        self._proc: BaseProcess | None = None
        self._conn: Connection | None = None
        self._stopped = False

    def start(self) -> SessionHold:
        """Spawn the process, which connects and primes the sessions.

        Returns:
            The hold.

        Raises:
            LoadError: When the hold was killed before it started.
        """
        with self._lock:
            if self._stopped:
                msg = "the hold was stopped before it started"
                raise LoadError(msg)
            self._proc, self._conn = spawn_process(
                _hold_worker, self.endpoint, self.count, name="reflex-bench-hold"
            )
        return self

    def ready(self) -> None:
        """Wait until every session is connected and hydrated.

        Raises:
            LoadError: When sessions could not start, with how many, or the
                process failed, timed out or was killed.
        """
        errors = self._receive("ready", _ready_timeout(self.count))
        _check_started(errors, self.count)

    def close(self) -> list[str]:
        """Leave every session and close its websocket, then end the process.

        Returns:
            Why sessions failed while they were held, e.g. because the server
            disconnected them.

        Raises:
            LoadError: When the process failed, did not answer or was killed.
        """
        try:
            with self._lock:
                if self._stopped or self._conn is None:
                    msg = "the hold was stopped"
                    raise LoadError(msg)
                self._conn.send(("close", None))
            return self._receive("closed", RESULT_MARGIN_S)
        finally:
            self.kill()
            if self._conn is not None:
                self._conn.close()

    def _receive(self, kind: str, timeout: float) -> list[str]:
        """Receive the process's next report.

        Args:
            kind: The report expected, ``ready`` or ``closed``.
            timeout: Seconds to wait.

        Returns:
            The session errors it carries.

        Raises:
            LoadError: When the process failed, exited, timed out or was killed.
        """
        conn, proc = self._conn, self._proc
        if conn is None or proc is None:
            msg = "the hold was not started"
            raise LoadError(msg)
        ready = multiprocessing.connection.wait([conn, proc.sentinel], timeout)
        if self._stopped:
            msg = "the hold was stopped"
            raise LoadError(msg)
        if not ready:
            msg = f"the hold sent no {kind} report within {timeout:g} s"
            raise LoadError(msg)
        return _report(conn, proc, "the hold's process")

    def kill(self) -> None:
        """Terminate the process, killing it if it does not exit.

        Safe to call from any thread and more than once.
        """
        with self._lock:
            self._stopped = True
            proc = self._proc
        if proc is not None:
            stop_processes([proc])


def hold_sessions(endpoint: Endpoint, count: int) -> SessionHold:
    """Connect and hydrate idle sessions in a spawned process, and hold them open.

    Call :meth:`SessionHold.ready` to wait for them, then :meth:`SessionHold.close`;
    :meth:`SessionHold.kill` must follow in any case.

    Args:
        endpoint: Where the sessions connect.
        count: The number of sessions.

    Returns:
        The started hold.
    """
    return SessionHold(endpoint, count).start()
