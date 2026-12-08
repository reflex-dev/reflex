import asyncio
import sys

import reflex as rx


class State(rx.State):
    count: int = 0
    bg: int = 0
    gil: str = ""

    @rx.event
    def inc(self):
        self.count += 1
        self.gil = f"gil={sys._is_gil_enabled()}"

    @rx.event(background=True)
    async def tick(self):
        for _ in range(5):
            await asyncio.sleep(0.1)
            async with self:
                self.bg += 1

    @rx.event
    async def to_thread(self):
        v = await asyncio.to_thread(lambda: 41 + 1)
        self.count = v


def index() -> rx.Component:
    return rx.vstack(
        rx.text("count:", State.count, id="count"),
        rx.text("bg:", State.bg, id="bg"),
        rx.text(State.gil, id="gil"),
        rx.button("inc", on_click=State.inc, id="inc"),
        rx.button("tick", on_click=State.tick, id="tick"),
        rx.button("thread", on_click=State.to_thread, id="thread"),
    )


app = rx.App()
app.add_page(index)
