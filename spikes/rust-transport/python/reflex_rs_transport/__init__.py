"""Spike: the Reflex event socket served from Rust.

`RustSocketServer` stands in for the `socketio.AsyncServer` an app holds in
`App.sio`. The app's `EventNamespace` is unchanged: it still receives
`on_connect`, `on_event` and `on_disconnect`, and still calls `emit`. What moves
out of Python is everything between the TCP socket and those calls: the
WebSocket, the Engine.IO heartbeat and the Socket.IO framing.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import functools
import logging
from collections import deque
from typing import TYPE_CHECKING, Any

from reflex.app import _sio_dumps, _sio_loads, _socket_cors_allowed_origins
from reflex.session_middleware import SessionMiddleware
from reflex_base import constants, otel
from reflex_base.config import get_config
from reflex_base.environment import environment
from reflex_base.utils import format as format_module
from socketio.exceptions import ConnectionRefusedError as SocketConnectionRefusedError

from . import accel
from ._native import CONNECT, EVENT, Server

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from socketio import AsyncNamespace

logger = logging.getLogger(__name__)

_REFUSED = '{"message":"Connection refused by server"}'


class RustSocketServer:
    """The part of `socketio.AsyncServer` that a Reflex app uses."""

    # `App` accepts a custom `sio` only in this mode.
    async_mode = "asgi"

    # The engine.io server of `socketio.AsyncServer`. Nothing reaches the ASGI
    # mount that reads it, because the event socket is not served from there.
    eio = None

    def __init__(
        self,
        port: int,
        host: str = "0.0.0.0",
        upstream_port: int | None = None,
        threads: int = 2,
        ping_interval: float | None = None,
        ping_timeout: float | None = None,
        native: frozenset[str] | None = None,
    ):
        """Configure the server. It starts with the app's lifespan.

        Args:
            port: The port of the event socket.
            host: The IP address to bind.
            upstream_port: A local port that receives every connection that is
                not for the event socket. With the app's backend there, the
                server is the only port a browser needs.
            threads: The number of threads that serve sockets.
            ping_interval: The seconds between two pings, by default the app's
                `REFLEX_SOCKET_INTERVAL`.
            ping_timeout: The seconds a client may take to answer a ping, by
                default the app's `REFLEX_SOCKET_TIMEOUT`.
            native: The parts of `accel` to use, by default those named in
                `REFLEX_RS_NATIVE`.
        """
        self._parts = accel.parts_from_env() if native is None else native
        accel.install(self._parts)
        # Telemetry measures payloads in the Python encoder and decoder.
        self._native_json = "json" in self._parts and not otel.enabled
        self._serialize = format_module._get_serialize()
        self.port = port
        self._ping_interval = ping_interval
        self._ping_timeout = ping_timeout
        self._port = port
        self._host = host
        self._upstream_port = upstream_port
        self._threads = threads
        self._native: Server | None = None
        self._namespace: AsyncNamespace | None = None
        self._environs: dict[str, dict[str, Any]] = {}
        # The contextvars each socket's handlers run in.
        self._contexts: dict[str, contextvars.Context] = {}
        self._session_middleware: SessionMiddleware | None = None
        self._captured: contextvars.Context | None = None
        # The messages of a socket that wait for its running handler.
        self._waiting: dict[str, deque[tuple[int, str, Any, Any]]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._origins: Any = []

    def register_namespace(self, namespace_handler: AsyncNamespace) -> None:
        """Register the namespace whose handlers receive the socket's events.

        Args:
            namespace_handler: The app's event namespace.
        """
        namespace_handler._set_server(self)
        self._namespace = namespace_handler
        if (app := getattr(namespace_handler, "app", None)) is not None:
            self._session_middleware = SessionMiddleware(
                self._capture_context, manager=app._session_token_manager
            )

    async def _capture_context(self, scope: Any, receive: Any, send: Any) -> None:
        """Keep the context the session middleware calls its app in.

        Args:
            scope: The scope of the upgrade request.
            receive: Not used.
            send: Not used.
        """
        self._captured = contextvars.copy_context()

    def _socket_context(self, scope: dict[str, Any]) -> contextvars.Context:
        """Make the context a socket's handlers run in.

        The app's own session middleware reads the session cookie of the
        upgrade request, as it does for a socket that ASGI serves: it leaves
        the session in the scope, takes the cookie out of the headers and sets
        the event context of the session.

        Args:
            scope: The scope of the upgrade request, which gains the session.

        Returns:
            The context, with the app's contexts set.

        Raises:
            RuntimeError: If the middleware waits for something.
        """
        middleware = self._session_middleware
        app = getattr(self._namespace, "app", None)
        if middleware is None or app is None:
            return contextvars.copy_context()

        def enter() -> None:
            app._set_contexts_internal()
            call = middleware(scope, None, None)  # pyright: ignore[reportArgumentType]
            try:
                call.send(None)
            except StopIteration:
                return
            call.close()
            msg = "The session middleware suspended on an upgrade request."
            raise RuntimeError(msg)

        contextvars.copy_context().run(enter)
        captured, self._captured = self._captured, None
        if captured is None:
            msg = "The session middleware did not call the app."
            raise RuntimeError(msg)
        return captured

    @contextlib.asynccontextmanager
    async def lifespan(self) -> AsyncIterator[None]:
        """Serve the event socket for as long as the app runs.

        Yields:
            Once the server listens.

        Raises:
            RuntimeError: If no namespace is registered.
        """
        if self._namespace is None:
            msg = "Pass the server to `rx.App(sio=...)` before the app starts."
            raise RuntimeError(msg)
        config = get_config()
        self._origins = _socket_cors_allowed_origins()
        self._native = native = Server(
            self._host,
            self._port,
            config.prepend_backend_path(str(constants.Endpoint.EVENT)),
            self._namespace.namespace,
            environment.REFLEX_SOCKET_INTERVAL.get().total_seconds()
            if self._ping_interval is None
            else self._ping_interval,
            environment.REFLEX_SOCKET_TIMEOUT.get().total_seconds()
            if self._ping_timeout is None
            else self._ping_timeout,
            environment.REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE.get(),
            self._threads,
            self._upstream_port,
            self._native_json,
            "batch" in self._parts,
        )
        self._loop = loop = asyncio.get_running_loop()
        wake_fd = native.wake_fd()
        loop.add_reader(wake_fd, self._on_wake)
        # Port 0 asks the system for a free port.
        self.port = native.start()
        try:
            yield
        finally:
            loop.remove_reader(wake_fd)
            native.stop()
            self._native = None

    async def shutdown(self) -> None:
        """Stop serving, as `socketio.AsyncServer.shutdown`."""
        if self._native is not None:
            self._native.stop()

    def stats(self) -> dict[str, int]:
        """Get the counters of the Rust server.

        Returns:
            The counters, empty before the server starts.
        """
        return {} if self._native is None else self._native.stats()

    def _on_wake(self) -> None:
        """Dispatch the messages the Rust threads queued since the last wake."""
        if self._native is None:
            return
        waiting = self._waiting
        for message in self._native.drain():
            if (queue := waiting.get(message[1])) is not None:
                queue.append(message)
            else:
                self._dispatch(message)

    def _dispatch(self, message: tuple[int, str, Any, Any]) -> None:
        """Run the handler of a message, keeping the socket's later ones in order.

        A handler that finishes without suspending costs no loop iteration. One
        that suspends holds back the socket's next messages until it is done, as
        python-socketio's `async_handlers=False` does.

        Args:
            message: The message `Server.drain` returned.
        """
        kind, sid, _, handshake = message
        if kind == CONNECT:
            # Made here, before the task that runs in it.
            environ = self._environs[sid] = _environ(*handshake)
            self._contexts[sid] = self._socket_context(environ["asgi.scope"])
            _add_http_headers(environ)
        task = self._start(message)
        if task.done():
            self._log_failure(task)
            return
        self._waiting[sid] = deque()
        self._tasks.add(task)
        task.add_done_callback(functools.partial(self._continue, sid))

    def _continue(self, sid: str, task: asyncio.Task[None]) -> None:
        """Run the messages that waited for a socket's handler.

        Args:
            sid: The socket's id.
            task: The handler that finished.
        """
        self._tasks.discard(task)
        self._log_failure(task)
        queue = self._waiting[sid]
        while queue:
            task = self._start(queue.popleft())
            if not task.done():
                self._tasks.add(task)
                task.add_done_callback(functools.partial(self._continue, sid))
                return
            self._log_failure(task)
        del self._waiting[sid]

    def _start(self, message: tuple[int, str, Any, Any]) -> asyncio.Task[None]:
        """Start the handler of a message in its socket's context.

        Args:
            message: The message `Server.drain` returned.

        Returns:
            The task, done already if the handler did not suspend.
        """
        return asyncio.Task(
            self._handle(*message),
            loop=self._loop,
            context=self._contexts.get(message[1]),
            # The handler runs until its first suspension right here: an event
            # whose handler only enqueues never reaches the loop's ready queue.
            eager_start=True,
        )

    @staticmethod
    def _log_failure(task: asyncio.Task[None]) -> None:
        """Log the exception of a handler, as engine.io does for its handlers.

        Args:
            task: A handler that finished.
        """
        if not task.cancelled() and (error := task.exception()) is not None:
            logger.error("Event socket handler failed", exc_info=error)

    async def _handle(self, kind: int, sid: str, data: Any, handshake: Any) -> None:
        """Call the namespace handler of one message.

        Args:
            kind: The kind of message.
            sid: The socket's id.
            data: The JSON of an event or of a connect's auth, or the reason of
                a disconnect.
            handshake: The upgrade request of a connect, or the decoded
                arguments of an event.
        """
        namespace = self._namespace
        native = self._native
        if namespace is None or native is None:
            return
        if kind == EVENT:
            # With native JSON the event arrives decoded, unless Python's
            # decoder has to decide what the frame is.
            args = _sio_loads(data) if handshake is None else handshake
            await namespace.trigger_event(args[0], sid, *args[1:])
        elif kind == CONNECT:
            environ = self._environs[sid]
            refusal = None
            if not self._origin_allowed(environ):
                refusal = '{"message":"Not an accepted origin."}'
            else:
                try:
                    accepted = await namespace.trigger_event(
                        "connect", sid, environ, _sio_loads(data) if data else None
                    )
                except SocketConnectionRefusedError as error:
                    refusal = _sio_dumps(error.error_args)
                except ConnectionRefusedError:
                    refusal = _REFUSED
                else:
                    if accepted is False:
                        refusal = _REFUSED
            if refusal is None:
                native.accept(sid)
            else:
                del self._environs[sid]
                del self._contexts[sid]
                native.refuse(sid, refusal)
        else:
            try:
                await namespace.trigger_event("disconnect", sid, data)
            finally:
                self._environs.pop(sid, None)
                self._contexts.pop(sid, None)

    def _origin_allowed(self, environ: dict[str, Any]) -> bool:
        """Check the origin of a connect against the app's allowed origins.

        Args:
            environ: The environ of the upgrade request.

        Returns:
            Whether the socket may connect.
        """
        origins = self._origins
        # An empty list is engine.io's "no origin check", and engine.io checks
        # no request that names no origin.
        if not origins or not (origin := environ.get("HTTP_ORIGIN")):
            return True
        if callable(origins):
            return bool(origins(origin, environ))
        return "*" in origins or origin in origins

    async def emit(
        self,
        event: str,
        data: Any = None,
        to: str | None = None,
        room: str | None = None,
        skip_sid: str | None = None,
        namespace: str | None = None,
        callback: Any = None,
        ignore_queue: bool = False,
    ) -> None:
        """Send an event to one socket.

        Args:
            event: The event name.
            data: The event's argument.
            to: The id of the socket.
            room: The id of the socket, as python-socketio's alias of `to`.
            skip_sid: Not supported: the app never broadcasts.
            namespace: The namespace, which is always the registered one.
            callback: Not supported: the app sends no acknowledged events.
            ignore_queue: Has no meaning without a message queue.

        Raises:
            NotImplementedError: If the event is a broadcast.
        """
        sid = to or room
        if sid is None:
            msg = "The Rust transport only sends to one socket."
            raise NotImplementedError(msg)
        native = self._native
        if native is None:
            return
        if (
            self._native_json
            and data is not None
            and native.emit_object(sid, event, data, self._serialize) is not None
        ):
            return
        native.emit(
            sid,
            event,
            None if data is None else _sio_dumps(data, separators=(",", ":")),
        )

    def get_environ(
        self, sid: str, namespace: str | None = None
    ) -> dict[str, Any] | None:
        """Get the environ of a socket's upgrade request.

        Args:
            sid: The socket's id.
            namespace: The namespace, which is always the registered one.

        Returns:
            The environ, or None for a socket that is not connected.
        """
        return self._environs.get(sid)

    async def disconnect(
        self, sid: str, namespace: str | None = None, ignore_queue: bool = False
    ) -> None:
        """Close the connection of a socket.

        Args:
            sid: The socket's id.
            namespace: The namespace, which is always the registered one.
            ignore_queue: Has no meaning without a message queue.
        """
        if self._native is not None:
            self._native.disconnect(sid)


def _environ(
    headers: list[tuple[bytes, bytes]],
    host: str,
    port: int,
    path: str,
    query: str,
    subprotocols: list[str],
) -> dict[str, Any]:
    """Build the environ engine.io would have built for an upgrade request.

    Args:
        headers: The request headers, names in lower case.
        host: The address of the peer.
        port: The port of the peer.
        path: The request path.
        query: The request query string.
        subprotocols: The subprotocols the client offered.

    Returns:
        The WSGI-style environ, with the ASGI scope the app reads headers from.
    """
    environ: dict[str, Any] = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "RAW_URI": f"{path}?{query}" if query else path,
        "SERVER_PROTOCOL": "HTTP/1.1",
        "REMOTE_ADDR": host,
        "REMOTE_PORT": str(port),
        "wsgi.url_scheme": "http",
        "asgi.scope": {
            "type": "websocket",
            "scheme": "ws",
            "path": path,
            "query_string": query.encode(),
            "headers": headers,
            "client": (host, port),
            "subprotocols": subprotocols,
        },
    }
    return environ


def _add_http_headers(environ: dict[str, Any]) -> None:
    """Add the `HTTP_` entries of an environ from the headers of its scope.

    They are added after the session middleware took the session cookie out of
    the scope, so the environ never holds it, as with engine.io.

    Args:
        environ: The environ of an upgrade request.
    """
    for name, value in environ["asgi.scope"]["headers"]:
        key = "HTTP_" + name.decode("latin-1").upper().replace("-", "_")
        text = value.decode("latin-1")
        environ[key] = f"{environ[key]},{text}" if key in environ else text


__all__ = ["RustSocketServer"]
