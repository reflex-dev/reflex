"""1210/F-014 real-server check: a fire-and-forget task looping `async with self` (0.5 s inside each block)."""
import asyncio
import os

import reflex as rx

GAP = float(os.environ.get("EV14_GAP", "-1"))  # <0: no await between blocks; else asyncio.sleep(GAP)


class S(rx.State):
    n: int = 0
    ticks: int = 0

    @rx.event
    def inc(self):
        self.n += 1

    @rx.event
    async def start(self):
        async def worker():
            for _ in range(int(os.environ.get("EV14_ROUNDS", "30"))):
                async with self:
                    self.ticks += 1
                    await asyncio.sleep(0.5)
                if GAP >= 0:
                    await asyncio.sleep(GAP)

        asyncio.create_task(worker(), name="EV14-WORKER")
        await asyncio.sleep(0.05)


def index():
    return rx.vstack(
        rx.button("start", id="start", on_click=S.start),
        rx.button("inc", id="inc", on_click=S.inc),
        rx.text(S.n, id="n"),
        rx.text(S.ticks, id="ticks"),
    )


app = rx.App()
app.add_page(index)
