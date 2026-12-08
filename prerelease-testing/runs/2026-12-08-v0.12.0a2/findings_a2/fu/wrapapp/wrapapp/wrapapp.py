"""rx.upload reachable only through an @rx.memo component, overlay_component, or a stateless page (env WRAP_MODE)."""

import os

import reflex as rx

MODE = os.environ.get("WRAP_MODE", "memo")


class WS(rx.State):
    status: str = "idle"

    @rx.event
    async def handle(self, files: list[rx.UploadFile]):
        self.status = "got " + ",".join(f.name for f in files)


@rx.memo
def up_widget() -> rx.Component:
    return rx.upload(rx.text("memo drop"), id="mu")


def overlay():
    return rx.box(rx.upload(rx.text("overlay drop"), id="ou"))


def index():
    kids = [rx.text(WS.status, id="status"), rx.button("send", on_click=WS.handle(rx.upload_files("mu" if MODE == "memo" else "ou")), id="send")]
    if MODE == "memo":
        kids.append(up_widget())
    return rx.vstack(*kids)


app = rx.App(extra_app_wraps={(45, "UploadWrap"): (lambda stateful: rx.fragment(rx.upload(rx.text("wrap drop"), id="ou")))} if MODE == "wrap" else {})
app.add_page(index)
