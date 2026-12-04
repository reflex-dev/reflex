"""#8018 on the pip-resolved graph: a handler returns rx.toast.dismiss(<user-controlled id>)."""

import reflex as rx


class T(rx.State):
    tid: str = ""

    @rx.event
    def set_tid_qa(self, v: str):
        self.tid = v

    @rx.event
    def dismiss_user(self):
        return rx.toast.dismiss(self.tid)


def index():
    return rx.vstack(
        rx.heading("toast probe"),
        rx.input(id="tid", on_change=T.set_tid_qa),
        rx.button("show", id="show", on_click=rx.toast("qa hello", id="qa-t1", duration=60000)),
        rx.button("dismiss user id", id="dismiss-user", on_click=T.dismiss_user),
    )


app = rx.App()
app.add_page(index)
