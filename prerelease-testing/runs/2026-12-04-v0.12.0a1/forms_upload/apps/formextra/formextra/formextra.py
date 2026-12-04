"""Form edge cases: a named file input inside a form, repeated names, name[] lists, rx.upload inside a form."""

import json

import reflex as rx


def _desc(v):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, list):
        return [_desc(x) for x in v]
    if isinstance(v, dict):
        return {k: _desc(x) for k, x in v.items()}
    return f"<{type(v).__name__}> {str(v)[:120]}"


class XS(rx.State):
    got: str = ""
    count: int = 0

    @rx.event
    def on_dict(self, form_data: dict):
        self.count += 1
        self.got = json.dumps({"type": type(form_data).__name__, "data": _desc(form_data)}, sort_keys=True)

    @rx.event
    def on_fd(self, form_data: rx.form.FormData):
        self.count += 1
        self.got = json.dumps(
            {"type": type(form_data).__name__, "items": {k: _desc(form_data[k]) for k in form_data},
             "getlist": {k: _desc(form_data.getlist(k)) for k in form_data}},
            sort_keys=True,
        )


def controls(p):
    return [
        rx.el.input(type="file", name=f"{p}doc", id=f"{p}doc"),
        rx.upload(rx.text("drop"), id=f"{p}up"),
        rx.el.input(type="checkbox", name=f"{p}tags", value="t1", default_checked=True),
        rx.el.input(type="checkbox", name=f"{p}tags", value="t2", default_checked=True),
        rx.el.input(type="checkbox", name=f"{p}tags", value="t3", default_checked=True),
        rx.el.input(type="checkbox", name=f"{p}multi[]", value="m1", default_checked=True),
        rx.el.input(type="checkbox", name=f"{p}multi[]", value="m2", default_checked=True),
        rx.el.input(type="checkbox", name=f"{p}single[]", value="s1", default_checked=True),
        rx.el.select(
            rx.el.option("a", value="a"), rx.el.option("b", value="b"), rx.el.option("c", value="c"),
            name=f"{p}msel", multiple=True, id=f"{p}msel",
        ),
        rx.input(name=f"{p}txt", default_value="t"),
    ]


def index():
    return rx.vstack(
        rx.el.pre(XS.got, id="got"),
        rx.text(XS.count, id="count"),
        rx.form(*controls("d_"), rx.button("submit dict", type="submit", id="submit_dict"), on_submit=XS.on_dict),
        rx.form(*controls("f_"), rx.button("submit fd", type="submit", id="submit_fd"), on_submit=XS.on_fd),
    )


app = rx.App()
app.add_page(index)
