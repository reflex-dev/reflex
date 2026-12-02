"""Protocol-aware Socket.IO client used by scheduled load tests."""

from __future__ import annotations

import asyncio
import concurrent.futures
import dataclasses
import functools
import json
import time
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote

import socketio
from socketio.exceptions import TimeoutError as SocketTimeoutError

# Silence window that marks the connection quiescent while draining the extra
# deltas the first event on a fresh token emits (hydrate + on_load_internal).
_PRIME_DRAIN_TIMEOUT = 0.5


@dataclasses.dataclass(frozen=True)
class ClientSession:
    """Server-issued credentials for one benchmark client and its reconnects."""

    token: str
    cookie: str = dataclasses.field(repr=False)


def create_session(url: str, timeout: float = 10) -> ClientSession:
    """Acquire session credentials before starting a measured connection.

    Args:
        url: Backend URL, including any backend path prefix.
        timeout: Maximum HTTP request wait in seconds.

    Returns:
        The bound client token and its session cookie.
    """
    request = urllib.request.Request(
        f"{url.rstrip('/')}/_reflex/session",
        data=b"{}",
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
        cookie = "; ".join(
            value.partition(";")[0]
            for value in response.headers.get_all("Set-Cookie", [])
        )
    return ClientSession(token=payload["client_token"], cookie=cookie)


@dataclasses.dataclass(frozen=True)
class ClientLoadResult:
    """Latency observations and failures for one load client."""

    token: str
    latencies_ms: tuple[float, ...]
    errors: tuple[str, ...]
    payload_bytes: tuple[int, ...] = ()


@dataclasses.dataclass(frozen=True)
class ReconnectResult:
    """Connection and first-response observations for one reconnect client."""

    token: str
    connect_ms: float
    first_response_ms: float
    errors: tuple[str, ...]


def _payload_size(response: Any) -> int:
    """Approximate the wire size of a received update payload.

    Args:
        response: Decoded ``[event, payload]`` message from the client.

    Returns:
        Compact JSON byte length of the payload, excluding Socket.IO framing.
    """
    payload = response[1] if len(response) > 1 else None
    return len(json.dumps(payload, separators=(",", ":"), default=str))


def _connect(
    client: socketio.SimpleClient,
    url: str,
    token: str | ClientSession,
    namespace: str,
    timeout: float,
) -> None:
    """Connect a client the way the Reflex frontend does.

    The token rides in the CONNECT auth payload, as the frontend sends it. It
    also goes in the URL for a baseline server that predates the auth payload.

    Args:
        client: Blocking Socket.IO client.
        url: Backend Socket.IO URL.
        token: Session credentials, or a legacy token for a baseline server.
        namespace: Reflex Socket.IO namespace.
        timeout: Maximum connection wait.
    """
    separator = "&" if "?" in url else "?"
    headers = {"Origin": url}
    if isinstance(token, ClientSession):
        headers["Cookie"] = token.cookie
        token = token.token
    client.connect(
        f"{url}{separator}token={quote(token)}",
        auth={"token": token},
        transports=["websocket"],
        socketio_path="_event",
        headers=headers,
        namespace=namespace,
        wait_timeout=max(1, int(timeout)),
    )


def _drain(client: socketio.SimpleClient, timeout: float) -> None:
    """Consume buffered responses until the socket is quiet for ``timeout``.

    Args:
        client: Blocking Socket.IO client.
        timeout: Silence window that marks the connection quiescent.
    """
    while True:
        try:
            client.receive(timeout=timeout)
        except SocketTimeoutError:
            return


def _prime(
    client: socketio.SimpleClient,
    event_name: str,
    payload: Mapping[str, Any],
    timeout: float,
) -> None:
    """Hydrate a fresh token so later events observe a clean 1:1 response.

    The first application event on a fresh token triggers the rehydrate path,
    which emits extra full-state and ``on_load_internal`` deltas under the same
    ``event`` message name. Sending one warmup event and draining every response
    keeps the measured loop from reading those deltas as if they answered later
    events, which would otherwise report each latency pipelined two events deep.

    Args:
        client: Blocking Socket.IO client.
        event_name: Socket event name used for requests.
        payload: Event payload emitted to trigger hydration.
        timeout: Maximum wait bounding the drain silence window.
    """
    client.emit(event_name, dict(payload))
    _drain(client, min(timeout, _PRIME_DRAIN_TIMEOUT))


async def run_socket_client(
    url: str,
    token: str | ClientSession,
    payload: Mapping[str, Any],
    events: int,
    *,
    event_name: str = "event",
    response_name: str = "event",
    namespace: str = "/_event",
    timeout: float = 10,
    executor: concurrent.futures.Executor | None = None,
) -> ClientLoadResult:
    """Send events sequentially and measure matching socket responses.

    Args:
        url: Backend Socket.IO URL.
        token: Session credentials, or a legacy token for a baseline server.
        payload: Event payload emitted for each operation.
        events: Number of operations.
        event_name: Socket event name used for requests.
        response_name: Socket event name carrying state updates.
        namespace: Reflex Socket.IO namespace.
        timeout: Maximum response wait per operation.
        executor: Optional executor that owns the blocking socket client.

    Returns:
        Per-operation latency and error observations.
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        executor,
        functools.partial(
            _run_socket_client_sync,
            url,
            token,
            payload,
            events,
            event_name,
            response_name,
            namespace,
            timeout,
        ),
    )


def _run_socket_client_sync(
    url: str,
    token: str | ClientSession,
    payload: Mapping[str, Any],
    events: int,
    event_name: str,
    response_name: str,
    namespace: str,
    timeout: float,
) -> ClientLoadResult:
    """Run a load client with the websocket-client transport.

    Args:
        url: Backend Socket.IO URL.
        token: Session credentials, or a legacy token for a baseline server.
        payload: Event payload emitted for each operation.
        events: Number of operations.
        event_name: Socket event name used for requests.
        response_name: Socket event name carrying state updates.
        namespace: Reflex Socket.IO namespace.
        timeout: Maximum response wait per operation.

    Returns:
        Per-operation latency and error observations.
    """
    client = socketio.SimpleClient(logger=False)
    latencies: list[float] = []
    payload_sizes: list[int] = []
    errors: list[str] = []

    try:
        _connect(client, url, token, namespace, timeout)
        _prime(client, event_name, payload, timeout)
        for _ in range(events):
            started = time.perf_counter_ns()
            client.emit(event_name, dict(payload))
            try:
                response = client.receive(timeout=timeout)
                while response and response[0] != response_name:
                    response = client.receive(timeout=timeout)
            except SocketTimeoutError:
                errors.append("response_timeout")
                continue
            latencies.append((time.perf_counter_ns() - started) / 1_000_000)
            payload_sizes.append(_payload_size(response))
    except Exception as err:
        errors.append(f"{type(err).__name__}: {err}")
    finally:
        if client.connected:
            client.disconnect()

    return ClientLoadResult(
        token.token if isinstance(token, ClientSession) else token,
        tuple(latencies),
        tuple(errors),
        tuple(payload_sizes),
    )


async def run_reconnect_client(
    url: str,
    token: str | ClientSession,
    payload: Mapping[str, Any],
    *,
    event_name: str = "event",
    response_name: str = "event",
    namespace: str = "/_event",
    timeout: float = 10,
    executor: concurrent.futures.Executor | None = None,
) -> ReconnectResult:
    """Connect, send one event, and measure connect and first-response time.

    Args:
        url: Backend Socket.IO URL.
        token: Session credentials, or a legacy token for a baseline server.
        payload: Event payload emitted after connecting.
        event_name: Socket event name used for the request.
        response_name: Socket event name carrying state updates.
        namespace: Reflex Socket.IO namespace.
        timeout: Maximum connection and response wait.
        executor: Optional executor that owns the blocking socket client.

    Returns:
        Connect and first-response observations.
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(
        executor,
        functools.partial(
            _run_reconnect_client_sync,
            url,
            token,
            payload,
            event_name,
            response_name,
            namespace,
            timeout,
        ),
    )


def _run_reconnect_client_sync(
    url: str,
    token: str | ClientSession,
    payload: Mapping[str, Any],
    event_name: str,
    response_name: str,
    namespace: str,
    timeout: float,
) -> ReconnectResult:
    """Run one reconnect client with the websocket-client transport.

    Args:
        url: Backend Socket.IO URL.
        token: Session credentials, or a legacy token for a baseline server.
        payload: Event payload emitted after connecting.
        event_name: Socket event name used for the request.
        response_name: Socket event name carrying state updates.
        namespace: Reflex Socket.IO namespace.
        timeout: Maximum connection and response wait.

    Returns:
        Connect and first-response observations.
    """
    client = socketio.SimpleClient(logger=False)
    connect_ms = 0.0
    first_response_ms = 0.0
    errors: list[str] = []

    try:
        started = time.perf_counter_ns()
        _connect(client, url, token, namespace, timeout)
        connect_ms = (time.perf_counter_ns() - started) / 1_000_000
        started = time.perf_counter_ns()
        client.emit(event_name, dict(payload))
        response = client.receive(timeout=timeout)
        while response and response[0] != response_name:
            response = client.receive(timeout=timeout)
        first_response_ms = (time.perf_counter_ns() - started) / 1_000_000
    except SocketTimeoutError:
        errors.append("response_timeout")
    except Exception as err:
        errors.append(f"{type(err).__name__}: {err}")
    finally:
        if client.connected:
            client.disconnect()

    return ReconnectResult(
        token.token if isinstance(token, ClientSession) else token,
        connect_ms,
        first_response_ms,
        tuple(errors),
    )


async def run_clients(
    clients: int,
    factory: Callable[[int, concurrent.futures.Executor], Any],
) -> list[Any]:
    """Run a parameterized set of clients concurrently.

    Args:
        clients: Number of clients.
        factory: Callable returning an awaitable for a client index and executor.

    Returns:
        Client results in index order.
    """
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=max(1, clients))
    try:
        return list(
            await asyncio.gather(
                *(factory(index, executor) for index in range(clients))
            )
        )
    finally:
        executor.shutdown(wait=True)
