"""Minimal repro: reload while a long on_load event chain runs (prod + Redis, several workers)."""

import asyncio
import os

import reflex as rx


class QState(rx.State):
    ticks: int = 0
    n: int = 0
    armed: bool = False
    pid: str = ""

    @rx.event
    def arm(self):
        self.armed = True

    @rx.event
    def maybe_backlog(self):
        self.pid = str(os.getpid())
        if not self.armed:
            return None
        self.armed = False
        return [QState.tick for _ in range(1500)]

    @rx.event
    async def tick(self):
        await asyncio.sleep(0.02)
        self.ticks += 1

    @rx.event
    def bump(self):
        self.n += 1


def queue_page():
    return rx.vstack(
        rx.heading("queue", id="queue-heading"),
        rx.text(QState.ticks, id="q-ticks"),
        rx.text(QState.n, id="q-n"),
        rx.text(QState.pid, id="q-pid"),
        rx.text(QState.armed, id="q-armed"),
        rx.button("arm", id="q-arm", on_click=QState.arm),
        rx.button("bump", id="q-bump", on_click=QState.bump),
    )


app = rx.App()
app.add_page(queue_page, route="/queue", on_load=QState.maybe_backlog)
