"""Socket.IO event transport (requires the optional python-socketio dependency)."""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.parse
from collections.abc import Awaitable, MutableMapping
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

from reflex_base import otel
from reflex_base.utils.types import ASGIApp, Message, Receive, Scope, Send
from socketio import ASGIApp as EngineIOApp
from socketio import AsyncNamespace, AsyncServer, packet
from starlette.datastructures import Headers

from reflex.event_namespace import (
    _CLIENT_ERROR,
    _EVENT,
    _PING,
    _RESULT,
    _SESSION_REFRESH,
    BaseEventNamespace,
    _dumps,
    _socket_policy,
    utf8_size,
)

if TYPE_CHECKING:
    from engineio import AsyncServer as AsyncEngineIOServer
    from engineio.async_socket import AsyncSocket
    from reflex_base.config import Config

    from reflex.app import App, _SocketOriginCheck


logger = logging.getLogger(__name__)


def _sio_dumps(obj: Any, **kwargs: Any) -> str:
    """Serialize an outgoing Socket.IO packet, recording its size when telemetry is on.

    Serialized like a plain transport frame: compact, with the non-finite
    float tokens the frontend revives, and valid UTF-8.

    Args:
        obj: The packet payload.
        **kwargs: Encoder options; socket.io only asks for compact separators.

    Returns:
        The JSON string.
    """
    data = _dumps(obj)
    if otel.enabled:
        otel.record_message_size(utf8_size(data), "transmit")
    return data


def _sio_loads(data: str | bytes, **kwargs: Any) -> Any:
    """Deserialize an incoming Socket.IO packet, recording its size when telemetry is on.

    Args:
        data: The JSON string.
        **kwargs: Options forwarded to the JSON decoder.

    Returns:
        The decoded payload.
    """
    if otel.enabled:
        otel.record_message_size(utf8_size(data), "receive")
    return json.loads(data, **kwargs)


# The JSON codec socket.io serializes packets with.
_SOCKET_JSON_CODEC = SimpleNamespace(
    dumps=staticmethod(_sio_dumps),
    loads=staticmethod(_sio_loads),
)


async def _end_connection(connection: AsyncSocket) -> None:
    """Close an engine.io connection, its websocket included.

    Args:
        connection: The engine.io socket.
    """
    # Not waiting until the close packet is sent, which a stalled client would
    # hold up.
    await connection.close(wait=False)
    # A websocket client ignores the close packet, and engine.io only closes
    # the websocket once its writer takes this end marker.
    await connection.queue.put(None)


class EventNamespace(AsyncNamespace, BaseEventNamespace):
    """The Socket.IO event namespace."""

    def __init__(self, namespace: str, app: App):
        """Initialize the event namespace.

        Args:
            namespace: The namespace.
            app: The application object.
        """
        AsyncNamespace.__init__(self, namespace)
        BaseEventNamespace.__init__(self, namespace, app)
        # ASGI scope per session, so the per-event path reaches the connection
        # state it caches without going through the Socket.IO server.
        self._scopes: dict[str, MutableMapping[str, Any]] = {}
        # Sessions whose boot event on_event is handling, which raises its failure.
        self._booting: set[str] = set()
        # Sessions on_connect undid when their connect raised. Socket.IO keeps
        # such a connect registered and runs its disconnect handler once the
        # socket closes, which then has nothing left to undo.
        self._undone: set[str] = set()

    async def on_connect(
        self, sid: str, environ: dict, auth: Any = None
    ) -> bool | None:
        """Event for when the websocket is connected.

        Args:
            sid: The Socket.IO session id.
            environ: The request information, including HTTP headers.
            auth: The payload of the CONNECT packet, carrying the client
                token, the boot event and the frontend state schema.

        Returns:
            False to refuse a session whose token moved to another socket
            while its connect was handled, or whose boot event failed, else
            None.
        """
        subprotocols = session = None
        if (scope := environ.get("asgi.scope")) is not None:
            self._scopes[sid] = scope
            subprotocols = scope.get("subprotocols")
            session = scope.get("reflex.session")
        try:
            linked, boot_event = await self._open_session(
                sid,
                auth,
                # The first offered, as the plain transport compares.
                subprotocols[0] if subprotocols else None,
                session,
            )
        except Exception:
            # Undone at once rather than when the socket closes, which may take
            # until the client gives up on the connect.
            self.on_disconnect(sid)
            self._undone.add(sid)
            raise
        # A failed boot event refuses the connect rather than raising, which
        # would keep the connect registered yet unanswered, or disconnecting,
        # which would acknowledge a session that never hydrated.
        if linked and (boot_event is None or await self._boot(sid, boot_event) is None):
            self._resume_browser_calls(sid)
            return None
        # Socket.IO runs no disconnect handler for a refused connect, so undo
        # this one here.
        self.on_disconnect(sid)
        return False

    async def _boot(self, sid: str, boot_event: Any) -> int | None:
        """Dispatch a connect's boot event through on_event, so its overrides see it.

        Args:
            sid: The Socket.IO session id.
            boot_event: The boot event.

        Returns:
            None once dispatched, else the close code the session failed with.
        """
        # Marked as booting, on_event raises a failure for the boot event's
        # policy instead of applying the per-event one.
        self._booting.add(sid)
        try:
            return await self._handle_boot_event(sid, self.on_event(sid, boot_event))
        finally:
            self._booting.discard(sid)

    def on_disconnect(self, sid: str) -> asyncio.Task | None:
        """Event for when the websocket disconnects.

        Args:
            sid: The Socket.IO session id.

        Returns:
            An asyncio Task for cleaning up the token, or None.
        """
        if sid in self._undone:
            self._undone.discard(sid)
            return None
        self._scopes.pop(sid, None)
        return self.handle_disconnect(sid)

    async def on_event(self, sid: str, data: Any):
        """Event for receiving front-end websocket events.

        A failing boot event raises, for on_connect to refuse the connect.

        Args:
            sid: The Socket.IO session id.
            data: The event data.
        """
        if sid not in self._token_manager.sid_to_token:
            # Another worker claimed the token, which drops its link here. As
            # the plain transport does, close the connection, for the client
            # to reconnect and get a token of its own.
            await self._close_connection(sid, "its token is gone")
            return
        # Inline rather than through _run_handler, which costs a coroutine
        # frame: this runs for every event.
        try:
            await self.handle_event(sid, data, self._scope(sid))
        except Exception as exc:
            if sid in self._booting:
                raise
            if self._handler_failed(sid, f"socket event {_EVENT!r}", exc):
                await self.disconnect(sid)

    async def _close_connection(self, sid: str, reason: str) -> None:
        """Close the engine.io connection of a session, for its client to reconnect.

        A namespace disconnect would tell the client that the server ended the
        session, which it does not retry.

        Args:
            sid: The Socket.IO session id.
            reason: Why the session closes, for the debug log.
        """
        # At debug level, as the plain transport logs it: a client drives it.
        logger.debug("Closing session %s: %s.", sid, reason)
        # Registered with the server, as a namespace receiving events is.
        server = cast("AsyncServer", self.server)
        eio_sid = server.manager.eio_sid_from_sid(sid, self.namespace)
        if (connection := server.eio.sockets.get(eio_sid)) is not None:
            await _end_connection(connection)

    async def _run_handler(self, sid: str, event: str, handler: Awaitable[None]):
        """Await a socket event handler under the shared failure policy.

        Raising into python-socketio would log a traceback per frame, outside
        the budget that bounds client-triggered error logs.

        Args:
            sid: The Socket.IO session id.
            event: The socket event name, for the log.
            handler: The handler's coroutine.
        """
        try:
            await handler
        except Exception as exc:
            if self._handler_failed(sid, f"socket event {event!r}", exc):
                await self.disconnect(sid)

    def _scope(self, sid: str) -> MutableMapping[str, Any]:
        """Get the ASGI scope of a session's connection.

        A plain function, not a coroutine: it runs for every event.

        Args:
            sid: The Socket.IO session id.

        Returns:
            The ASGI scope.

        Raises:
            RuntimeError: If the Socket.IO is badly initialized.
        """
        if (scope := self._scopes.get(sid)) is not None:
            return scope
        # The connection was not seen by on_connect (e.g. the namespace was
        # registered after the socket connected); ask the server.
        if self.app.sio is None:
            msg = "Socket.IO is not initialized."
            raise RuntimeError(msg)
        environ = self.app.sio.get_environ(sid, self.namespace)
        if environ is None:
            msg = "Socket.IO environ is not initialized."
            raise RuntimeError(msg)
        scope = self._scopes[sid] = environ["asgi.scope"]
        return scope

    async def on_ping(self, sid: str):
        """Event for testing the API endpoint.

        Args:
            sid: The Socket.IO session id.
        """
        await self._run_handler(sid, _PING, self.handle_ping(sid))

    async def on_session_refresh(self, sid: str):
        """Renew credentials for the session already authenticated by this socket.

        Args:
            sid: The Socket.IO session id.
        """
        await self._run_handler(sid, _SESSION_REFRESH, self.handle_session_refresh(sid))

    async def on_result(self, sid: str, data: Any = None):
        """Settle a browser call the backend awaits with the result the browser sent.

        Args:
            sid: The Socket.IO session id.
            data: ``{"rid": <request id>, "json": <the result as UTF-8 JSON
                bytes>}``, or ``{"rid": <request id>, "error": {...}}`` when
                the script failed.
        """
        await self._run_handler(sid, _RESULT, self.handle_result(sid, data))

    async def on_client_error(self, sid: str, data: Any = None):
        """Handle errors reported by the frontend.

        Args:
            sid: The Socket.IO session id.
            data: The error data from the client. Defaults to None because
                python-socketio dispatches a payload-less emit as
                ``on_client_error(sid)``; the malformed-payload guard then
                drops it without raising.
        """
        await self._run_handler(sid, _CLIENT_ERROR, self.handle_client_error(sid, data))


class _HeaderMiddleware:
    """Echo the websocket subprotocol on accept, and complete engine.io's closes.

    engineio echoes no subprotocol. It closes a websocket from its writer
    while its reader waits for the client's next message, and a server may not
    complete a close sent while a receive is pending on it: granian then never
    tells the client, which only notices at its heartbeat timeout.
    """

    def __init__(self, app: ASGIApp):
        """Initialize the middleware.

        Args:
            app: The ASGI app to wrap.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        """Handle an ASGI connection.

        Args:
            scope: The ASGI scope.
            receive: The ASGI receive callable.
            send: The ASGI send callable.

        Returns:
            The result of the wrapped app.
        """
        if scope["type"] != "websocket":
            return await self.app(scope, receive, send)
        original_send = send
        original_receive = receive
        # The task waiting for the client's next message, if one is.
        receiving: asyncio.Task | None = None

        async def tracked_receive() -> Message:
            nonlocal receiving
            receiving = asyncio.current_task()
            try:
                return await original_receive()
            finally:
                receiving = None

        async def modified_send(message: Message):
            if message["type"] == "websocket.close" and receiving is not None:
                # engine.io's reader takes the cancellation as the end of the
                # connection.
                receiver = receiving
                receiver.cancel()
                await asyncio.wait([receiver])
            elif message["type"] == "websocket.accept":
                if scope.get("subprotocols"):
                    # The following *does* say "subprotocol" instead of "subprotocols", intentionally.
                    message["subprotocol"] = scope["subprotocols"][0]

                headers = dict(message.get("headers", []))
                header_key = b"sec-websocket-protocol"
                if subprotocol := headers.get(header_key):
                    message["headers"] = [
                        *message.get("headers", []),
                        (header_key, subprotocol),
                    ]

            return await original_send(message)

        return await self.app(scope, tracked_receive, modified_send)


class _DrainOversizedBodyMiddleware:
    """Drain an oversized polling POST, answer 400, and close its session.

    engine.io rejects a POST over ``max_http_buffer_size`` without reading its
    body, which strands the browser mid-send, and holds the 400 until a poll
    takes the session's CLOSE packet. This middleware reads the body first,
    answers itself, and closes the session without waiting for a poll.
    """

    def __init__(self, app: ASGIApp, eio: AsyncEngineIOServer) -> None:
        """Wrap the socket app.

        Args:
            app: The socket ASGI app.
            eio: The engine.io server whose buffer limit and sessions apply.
        """
        self.app = app
        self.eio = eio

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Drain and reject an oversized POST; pass other requests through.

        Args:
            scope: The ASGI connection scope.
            receive: The ASGI receive callable.
            send: The ASGI send callable.
        """
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or int(Headers(scope=scope).get("content-length", 0))
            <= self.eio.max_http_buffer_size
        ):
            await self.app(scope, receive, send)
            return
        while (await receive()).get("more_body"):
            pass
        await send({
            "type": "http.response.start",
            "status": 400,
            "headers": [(b"content-type", b"text/plain")],
        })
        await send({"type": "http.response.body", "body": b'"Bad Request"'})
        sid = urllib.parse.parse_qs(scope["query_string"].decode("latin-1")).get(
            "sid", [""]
        )[0]
        if socket := self.eio.sockets.get(sid):
            await socket.close(wait=False)


def create_socketio_app(
    app: App,
    config: Config,
    cors_allowed_origins: list[str] | _SocketOriginCheck,
) -> ASGIApp:
    """Create the Socket.IO server for an app and return its ASGI app.

    Creates ``app.sio`` if the user did not supply their own server.

    Args:
        app: The Reflex app.
        config: The app configuration.
        cors_allowed_origins: The origins that may open the event websocket.

    Returns:
        The ASGI app serving the Socket.IO server.

    Raises:
        RuntimeError: If a custom ``sio`` server does not use asgi mode.
    """
    if not app.sio:
        polling = config.transport == "polling"
        policy = _socket_policy()
        app.sio = AsyncServer(
            async_mode="asgi",
            # An empty list disables CORS handling; engineio reads "*" among
            # the origins as allowing any.
            cors_allowed_origins=[] if polling else cors_allowed_origins,
            cors_credentials=not polling,
            max_http_buffer_size=policy.max_message_size,
            ping_interval=policy.ping_interval,
            ping_timeout=policy.ping_timeout,
            json=_SOCKET_JSON_CODEC,
            allow_upgrades=False,
            transports=["polling" if polling else "websocket"],
            # Handlers here only parse and enqueue (or emit a pong), so run
            # them inline on the socket's receive loop instead of paying a
            # task creation and a loop hop per incoming message.
            async_handlers=False,
        )
    elif getattr(app.sio, "async_mode", "") != "asgi":
        msg = f"Custom `sio` must use `async_mode='asgi'`, not '{app.sio.async_mode}'."
        raise RuntimeError(msg)

    # Create the socket app. Note event endpoint constant replaces the default 'socket.io' path.
    socket_app = EngineIOApp(app.sio, socketio_path="")
    # Drain oversized polling POST bodies before engine.io rejects them, so
    # the 400 response does not strand a half-sent request on the client.
    return _HeaderMiddleware(_DrainOversizedBodyMiddleware(socket_app, app.sio.eio))


# The packet types python-socketio passes to a namespace's handlers.
_DISPATCHED_PACKET_TYPES = frozenset({
    packet.CONNECT,
    packet.DISCONNECT,
    packet.EVENT,
    packet.ACK,
    packet.BINARY_EVENT,
    packet.BINARY_ACK,
})


def _addressed_elsewhere(sio: AsyncServer, data: Any, own: str) -> bool:
    """Whether a packet that failed dispatch was for another namespace on the server.

    That namespace's handlers report their own failures, as python-socketio does.

    Args:
        sio: The Socket.IO server.
        data: The engine.io message that carried the packet.
        own: The Reflex event namespace.

    Returns:
        Whether the failure is another namespace's.
    """
    if len(sio.namespace_handlers) == 1 and not sio.handlers:
        return False
    if not isinstance(data, str):
        # An attachment, whose namespace this cannot tell.
        return True
    try:
        pkt = sio.packet_class(encoded_packet=data)  # pyright: ignore[reportCallIssue]
    except Exception:
        return False
    return pkt.packet_type in _DISPATCHED_PACKET_TYPES and (pkt.namespace or "/") != own


def _guard_packet_dispatch(sio: AsyncServer, namespace: BaseEventNamespace) -> None:
    """Close a socket whose packet python-socketio fails to dispatch.

    engine.io logs each such failure with its traceback and keeps the socket
    open, so a client could repeat a malformed packet without limit. The
    namespace handlers catch their own failures, so what reaches this is a
    packet that does not decode or a connect that raised.

    Args:
        sio: The Socket.IO server the namespace is registered with.
        namespace: The event namespace, whose handler error budget bounds the log.
    """
    dispatch = sio.eio.handlers["message"]

    async def guarded_dispatch(eio_sid: str, data: Any) -> None:
        try:
            await dispatch(eio_sid, data)
        except Exception as exc:
            if _addressed_elsewhere(sio, data, namespace.namespace):
                raise
            socket = sio.eio.sockets.get(eio_sid)
            # A polling payload carries several packets, and engine.io passes
            # on those after one that closed its socket.
            if socket is None or socket.closing or socket.closed:
                return
            sid = sio.manager.sid_from_eio_sid(eio_sid, namespace.namespace) or eio_sid
            namespace._log_handler_failure(
                sid, f"Error handling a Socket.IO packet for session {sid}.", exc
            )
            await _end_connection(socket)
            # A socket that never connected the namespace gets no disconnect
            # handler to drop its count.
            namespace._handler_error_budget.forget(sid)

    sio.eio.on("message", guarded_dispatch)
