"""A plain Radix-era app with no rx.ui: what the shell changes do to existing apps."""

import reflex as rx
import thirdparty_notify


class State(rx.State):
    count: int = 0
    clicks: int = 0

    @rx.event
    def inc(self):
        self.count += 1

    @rx.event
    def save(self):
        self.count += 1
        return thirdparty_notify.notify_saved("Profile")

    @rx.event
    def fail(self):
        return thirdparty_notify.notify_error("Upload")

    @rx.event
    def dismiss(self):
        return thirdparty_notify.dismiss_all()

    @rx.var
    def styled_dyn(self) -> rx.Component:
        return rx.box(
            rx.text(f"dynamic {self.count}"),
            padding="12px",
            background_color="rgb(1, 2, 3)",
            _hover={"background_color": "rgb(9, 9, 9)"},
            id="dyn",
        )


def index() -> rx.Component:
    return rx.vstack(
        rx.heading("legacy app", id="title"),
        rx.text("count: ", State.count, id="count"),
        rx.button("inc", on_click=State.inc, id="inc"),
        rx.button("save (toast via installed helper)", on_click=State.save, id="save"),
        rx.button("fail (error toast via helper)", on_click=State.fail, id="fail"),
        rx.button("dismiss", on_click=State.dismiss, id="dismiss"),
        State.styled_dyn,
        # things that act without scripts / non-React listeners
        rx.el.button("native popover toggle", custom_attrs={"popovertarget": "pop"}, id="pop-btn", type="button"),
        rx.el.div("I am a native popover", custom_attrs={"popover": "auto"}, id="pop"),
        rx.el.div("doc clicks: ", rx.el.span("0", id="doc-clicks")),
        rx.script(
            """
            window.__docClicks = 0;
            document.addEventListener('click', (e) => {
              if (e.target.closest('#inc')) { window.__docClicks += 1; const s = document.getElementById('doc-clicks'); if (s) s.textContent = String(window.__docClicks); }
            });
            """
        ),
        *[rx.text(f"filler row {i} " * 20) for i in range(300)],
        padding="1em",
    )


app = rx.App()
app.add_page(index, route="/")
