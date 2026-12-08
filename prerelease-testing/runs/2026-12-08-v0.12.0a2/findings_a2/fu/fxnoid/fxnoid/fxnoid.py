"""Named file input WITHOUT an id (form 'n') vs id==name (form 'i'): what reaches on_submit."""

import json

import reflex as rx


def _desc(v):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, bytes):
        return f"<bytes len={len(v)}> {v[:8].hex()}"
    if isinstance(v, list):
        return [_desc(x) for x in v]
    return f"<{type(v).__name__}> {str(v)[:80]}"


class NS(rx.State):
    got: str = ""
    count: int = 0

    @rx.event
    def on_n(self, form_data: dict):
        self.count += 1
        self.got = json.dumps({"form": "n", "data": {k: _desc(v) for k, v in form_data.items()}}, sort_keys=True)

    @rx.event
    def on_i(self, form_data: dict):
        self.count += 1
        self.got = json.dumps({"form": "i", "data": {k: _desc(v) for k, v in form_data.items()}}, sort_keys=True)


def index():
    return rx.vstack(
        rx.el.pre(NS.got, id="got"),
        rx.text(NS.count, id="count"),
        rx.form(
            rx.el.input(type="file", name="n_doc"),
            rx.el.input(name="n_txt", default_value="t"),
            rx.button("submit n", type="submit", id="submit_n"),
            on_submit=NS.on_n,
        ),
        rx.form(
            rx.el.input(type="file", name="i_doc", id="i_doc"),
            rx.el.input(name="i_txt", default_value="t"),
            rx.button("submit i", type="submit", id="submit_i"),
            on_submit=NS.on_i,
        ),
    )


app = rx.App()
app.add_page(index)
