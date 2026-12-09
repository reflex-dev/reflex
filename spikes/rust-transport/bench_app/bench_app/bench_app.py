"""The app the Rust transport spike is measured with.

`BENCH_TRANSPORT=rust` serves the event socket from Rust; anything else leaves
the app on python-socketio. Nothing else in the app differs.
"""

import os
from typing import Any

import reflex as rx


class State(rx.State):
    """A counter and a table, for a small and a large delta."""

    count: int = 0
    rows: rx.Field[list[dict[str, int | str]]] = rx.field(default_factory=list)

    @rx.event
    def increment(self):
        """Add one to the counter: the smallest useful event."""
        self.count += 1

    @rx.event
    def fill(self, n: int):
        """Replace the table with ``n`` rows: an event with a large delta.

        Args:
            n: The number of rows.
        """
        self.count += 1
        self.rows = [
            {"id": i, "name": f"row {i}", "value": i * self.count} for i in range(n)
        ]


def index() -> rx.Component:
    """The page.

    Returns:
        A counter with its button, and the table's row count.
    """
    return rx.vstack(
        rx.heading(State.count, id="count"),
        rx.button("increment", on_click=State.increment, id="increment"),
        rx.button("fill", on_click=State.fill(200), id="fill"),
        rx.text(State.rows.length(), id="rows"),
    )


sio: Any = None
if os.environ.get("BENCH_TRANSPORT") == "rust":
    from reflex_rs_transport import (  # pyright: ignore[reportMissingImports]
        RustSocketServer,
    )

    sio = RustSocketServer(
        port=int(os.environ.get("BENCH_SOCKET_PORT", "8000")),
        upstream_port=int(os.environ["BENCH_UPSTREAM_PORT"])
        if "BENCH_UPSTREAM_PORT" in os.environ
        else None,
        threads=int(os.environ.get("BENCH_SOCKET_THREADS", "2")),
    )

app = rx.App(sio=sio)
if sio is not None:
    app.register_lifespan_task(sio.lifespan)
app.add_page(index)
