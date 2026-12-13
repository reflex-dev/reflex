"""Bare Starlette websocket server mirroring Reflex's event socket substrate.

Serves the stack Reflex runs its default transport on (granian, a Starlette
websocket route at ``/_event`` and ``/_event/``, JSON frames ``[name, payload]``)
with a handler that answers every event with a canned state-update payload.
Round-trip latency against this server isolates the substrate cost, so the
difference against a real Reflex app is the framework's own event-pipeline
overhead.
"""

from __future__ import annotations

import json
import threading
from typing import Any

from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from reflex.event_namespace import HANDSHAKE_MESSAGE, PROTOCOL_VERSION
from reflex.testing import _EmbeddedServer


def _frame(*message: Any) -> str:
    """Encode a message as Reflex does, without separator whitespace.

    Args:
        *message: The message name and its arguments.

    Returns:
        The text frame.
    """
    return json.dumps(message, separators=(",", ":"))


class BaselineSocketServer:
    """Context manager serving the bare substrate on an ephemeral port."""

    def __init__(self, response: dict[str, Any]):
        """Configure the server without starting it.

        Args:
            response: Payload emitted back for every received event.
        """
        handshake = _frame(
            HANDSHAKE_MESSAGE,
            {
                "ping_interval": 25,
                "ping_timeout": 120,
                "protocol": PROTOCOL_VERSION,
                "max_message_size": 1_000_000,
            },
        )
        reply = _frame("event", response)

        async def serve(websocket: WebSocket) -> None:
            """Acknowledge the connect frame, then answer every event.

            Args:
                websocket: The client's websocket.
            """
            await websocket.accept()
            try:
                await websocket.receive_text()
                await websocket.send_text(handshake)
                while True:
                    if (await websocket.receive_text()).startswith('["event",'):
                        await websocket.send_text(reply)
            except WebSocketDisconnect:
                pass

        app = Starlette(
            routes=[WebSocketRoute(path, serve) for path in ("/_event", "/_event/")]
        )
        self._server = _EmbeddedServer(app)
        self._thread = threading.Thread(target=self._run_server, daemon=True)
        self._exception: BaseException | None = None
        self.url = self._server.url

    def _run_server(self) -> None:
        """Run the server, capturing a crash for the startup path."""
        try:
            self._server.run()
        except BaseException as exception:  # surfaced by __enter__
            self._exception = exception

    def __enter__(self) -> BaselineSocketServer:
        """Start the server.

        Returns:
            The running server.

        Raises:
            TimeoutError: If the server crashes or does not serve within ten
                seconds; a crash is chained and quoted in the message.
        """
        self._thread.start()
        try:
            self._server.wait_started(10)
        except (TimeoutError, RuntimeError) as error:
            self._server.should_exit = True
            self._thread.join(timeout=1)
            msg = (
                f"Baseline socket server crashed during startup: {self._exception!r}"
                if self._exception is not None
                else "Baseline socket server did not start within 10 seconds."
            )
            raise TimeoutError(msg) from self._exception or error
        return self

    def __exit__(self, *exc_info) -> None:
        """Stop the server and join its thread.

        Args:
            exc_info: Exception information, intentionally unused.
        """
        self._server.should_exit = True
        self._thread.join(timeout=10)
