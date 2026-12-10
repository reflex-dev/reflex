"""Smoke app for a published reflex final: counter state, two pages, markdown + radix select."""

import reflex as rx


class State(rx.State):
    count: int = 0
    choice: str = "a"

    @rx.event
    def inc(self):
        self.count += 1

    @rx.event
    def set_choice(self, value: str):
        self.choice = value


def index() -> rx.Component:
    return rx.vstack(
        rx.heading("Release smoke"),
        rx.text(State.count, id="count"),
        rx.button("Increment", id="inc", on_click=State.inc),
        rx.markdown("**bold** _markdown_"),
        rx.select(["a", "b", "c"], value=State.choice, on_change=State.set_choice),
        rx.text(State.choice, id="choice"),
        rx.link("Other", href="/other", id="lnk-other"),
    )


def other() -> rx.Component:
    return rx.vstack(
        rx.text("Other page", id="other"),
        rx.text(State.count, id="count2"),
        rx.link("Back", href="/", id="lnk-back"),
    )


app = rx.App()
app.add_page(index)
app.add_page(other, route="/other")
