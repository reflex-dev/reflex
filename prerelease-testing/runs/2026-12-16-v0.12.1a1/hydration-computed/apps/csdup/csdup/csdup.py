import os

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
MODE = os.environ.get("DUP_MODE", "setter_vs_reader")
a = rx.client_state(0, name="z")
b = rx.client_state(1, name="z")


def index():
    if MODE == "setter_vs_reader":
        return rx.vstack(rx.button("s", on_click=a.set(5)), rx.text(b.value))
    if MODE == "setter_vs_setter":
        return rx.vstack(rx.button("s", on_click=a.set(5)), rx.button("t", on_click=b.set(6)))
    return rx.vstack(rx.text(a.value), rx.text(b.value))


app = rx.App()
app.add_page(index)
