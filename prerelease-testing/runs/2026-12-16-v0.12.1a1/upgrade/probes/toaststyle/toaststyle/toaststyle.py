"""Toasts styled the way 0.12.0 apps style them (Radix theme tokens via rx.color / CSS vars), for the #8279 upgrade check."""

import reflex as rx


class State(rx.State):
    @rx.event
    def backend_toast(self):
        return rx.toast.success("backend styled", id="bt", style={"background": rx.color("accent", 9), "color": "white"})


def index() -> rx.Component:
    return rx.vstack(
        rx.heading("toast style probe"),
        rx.button("accent", id="t-accent", on_click=rx.toast("accent toast", id="ta",
                  style={"background": rx.color("accent", 9), "color": rx.color("accent", 1)})),
        rx.button("gray", id="t-gray", on_click=rx.toast("gray toast", id="tg",
                  style={"background": rx.color("gray", 3), "border_radius": "var(--radius-4)"})),
        rx.button("panel", id="t-panel", on_click=rx.toast("panel toast", id="tp",
                  style={"background": "var(--color-panel-solid)", "font_family": "var(--default-font-family)"})),
        rx.button("plain", id="t-plain", on_click=rx.toast("plain toast", id="tn")),
        rx.button("backend", id="t-backend", on_click=State.backend_toast),
        rx.dialog.root(
            rx.dialog.trigger(rx.button("dialog", id="open-dlg")),
            rx.dialog.content(rx.dialog.title("D"), rx.button("toast in dialog", id="t-dlg",
                              on_click=rx.toast("dialog toast", id="td"))),
        ),
    )


app = rx.App()
app.add_page(index)
