"""Sonner checks for #8249 (same-id title, Var message, title=None) and #8279 (inline provider portals to body)."""

import os

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', '')}/".replace('//', '/') in rx.__file__, rx.__file__  # EXPECT_VENV=<venv name>; unset: any venv

INLINE = os.environ.get("TOAST_INLINE") == "1"


class S(rx.State):
    msg: str = "var message"
    n: int = 0

    @rx.event
    def bump(self):
        self.n += 1
        self.msg = f"var message {self.n}"

    @rx.event
    def backend_same_id(self):
        return rx.toast.error(title="Backend Title", description="Backend Description", id="be")

    @rx.event
    def backend_plain(self):
        return rx.toast("backend plain message", id="bp")


def provider():
    return rx.toast.provider(
        toast_options=rx.toast.options(
            style=(
                {"background": rx.color("accent", 3), "color": rx.color("accent", 11), "border_color": rx.color("accent", 7)}
                if os.environ.get("TOAST_RADIX") == "1"
                else {"background": "var(--brand-bg, rgb(1, 2, 3))", "color": rx.color("accent", 11), "border_color": rx.color("gray", 6)}
            ),
        ),
    )


def controls():
    return rx.vstack(
        rx.button("plain", id="t-plain", on_click=rx.toast("plain message")),
        rx.button("same id title", id="t-same", on_click=rx.toast.error(title="Test Title", description="Test Description", id="test")),
        rx.button("backend same id", id="t-be-same", on_click=S.backend_same_id),
        rx.button("backend plain", id="t-be-plain", on_click=S.backend_plain),
        rx.button("var msg same id", id="t-var", on_click=[S.bump, rx.toast(S.msg, id="var")]),
        rx.button("var msg title None", id="t-var-none", on_click=rx.toast(S.msg, title=None, id="varnone")),
        rx.button("var msg + description", id="t-var-desc", on_click=rx.toast(S.msg, description="desc here", id="vardesc")),
        rx.button("var msg + description title None", id="t-var-desc-none", on_click=rx.toast(S.msg, title=None, description="desc2", id="vardescnone")),
        rx.button("str msg + title", id="t-str-title", on_click=rx.toast("the message", title="The Title", id="strtitle")),
        rx.button("description only", id="t-desc-only", on_click=rx.toast(description="only description", id="donly")),
        rx.button("fallback var none", id="t-fallback", on_click=rx.toast(S.msg, title=None, fallback_to_alert=True)),
        rx.button("fallback title", id="t-fallback-title", on_click=rx.toast(title="FT", description="FD", fallback_to_alert=True)),
        rx.button("toggle mode", id="toggle", on_click=rx.toggle_color_mode),
        rx.dialog.root(
            rx.dialog.trigger(rx.button("open dialog", id="open-dlg")),
            rx.dialog.content(
                rx.dialog.title("Dialog"),
                rx.button("toast from dialog", id="t-in-dlg", on_click=rx.toast("from dialog", id="dlg", duration=20000)),
                rx.dialog.close(rx.button("close", id="close-dlg")),
                id="dlg-content",
            ),
        ),
        rx.alert_dialog.root(
            rx.alert_dialog.trigger(rx.button("open alert", id="open-alert")),
            rx.alert_dialog.content(
                rx.alert_dialog.title("Alert"),
                rx.button("toast from alert", id="t-in-alert", on_click=rx.toast.warning("from alert", id="alert", duration=20000)),
                rx.alert_dialog.cancel(rx.button("cancel", id="cancel-alert")),
                rx.alert_dialog.action(rx.button("confirm + toast", id="act-alert", on_click=rx.toast.success("confirmed", id="confirmed", duration=20000))),
                id="alert-content",
            ),
        ),
    )


def index():
    # A themed container that defines a CSS variable the toast options rely on (the pattern #8279 says stops working).
    return rx.box(
        controls(),
        provider() if INLINE else rx.fragment(),
        id="themed-container",
        style={"--brand-bg": "rgb(255, 200, 0)"},
        padding="1em",
    )


def noprovider():
    return rx.box(controls(), padding="1em")


app = rx.App(toaster=None) if INLINE else rx.App()
app.add_page(index)
app.add_page(noprovider, route="/noprovider")
