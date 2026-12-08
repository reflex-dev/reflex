"""Pip-resolved graph probe: radix form primitives, toasts, plotly, data_editor on one page."""

import json
import os
from typing import TypedDict

import plotly.graph_objects as go

import reflex as rx

TYPED = os.environ.get("QA_GRAPH_TYPED", "1") == "1"


class FD(TypedDict):
    email: str
    msg: str


class S(rx.State):
    a_result: str = ""
    b_result: str = ""
    c_result: str = ""
    edits: int = 0
    fig: go.Figure = go.Figure(
        data=[go.Scatter(x=[1, 2, 3], y=[3, 1, 2], mode="lines+markers", name="qa")],
        layout=go.Layout(title=go.layout.Title(text="QA plotly title")),
    )

    @rx.event
    def submit_a(self, data: dict):
        self.a_result = json.dumps(data, sort_keys=True)

    @rx.event
    def submit_b(self, data: FD):
        self.b_result = json.dumps(dict(data), sort_keys=True)

    @rx.event
    def submit_c(self, data: dict):
        self.c_result = json.dumps(data, sort_keys=True)

    @rx.event
    def cell_edited(self, pos, val):
        self.edits += 1


def field(name: str, label: str, ctl):
    return rx.form.field(
        rx.form.label(label),
        rx.form.control(ctl, as_child=True),
        name=name,
    )


def index():
    return rx.vstack(
        rx.heading("graph probe"),
        # A: radix form primitives, field-named controls only (the #7724 shape)
        rx.form.root(
            field("email", "Email", rx.input(placeholder="email-a", type="email")),
            field("msg", "Msg", rx.input(placeholder="msg-a")),
            rx.form.submit(rx.button("Submit A", id="submit-a"), as_child=True),
            on_submit=S.submit_a,
            reset_on_submit=False,
        ),
        rx.text(S.a_result, id="a-result"),
        # B: same shape, TypedDict handler (QA_GRAPH_TYPED=0 drops it: it fails to compile with radix 0.11.0, #7724)
        rx.form.root(
            field("email", "Email", rx.input(placeholder="email-b")),
            field("msg", "Msg", rx.input(placeholder="msg-b")),
            rx.form.submit(rx.button("Submit B", id="submit-b"), as_child=True),
            on_submit=S.submit_b,
        )
        if TYPED
        else rx.text("form B disabled"),
        rx.text(S.b_result, id="b-result"),
        # C: plain rx.form with name= on inputs (core path)
        rx.form(
            rx.input(name="email", placeholder="email-c"),
            rx.input(name="msg", placeholder="msg-c"),
            rx.button("Submit C", type="submit", id="submit-c"),
            on_submit=S.submit_c,
        ),
        rx.text(S.c_result, id="c-result"),
        rx.hstack(
            rx.button("toast", id="toast-btn", on_click=rx.toast("qa toast hello", id="qa-t1", duration=60000)),
            rx.button("dismiss", id="dismiss-btn", on_click=rx.toast.dismiss("qa-t1")),
            rx.button(
                "toast-action",
                id="toast-action-btn",
                on_click=rx.toast(
                    "qa toast action",
                    action={"label": "Undo", "on_click": rx.console_log("undo")},
                    action_button_styles={"background": "rgb(255, 0, 0)"},
                    duration=60000,
                ),
            ),
        ),
        rx.box(rx.plotly(data=S.fig), id="plot-box", width="500px"),
        rx.text(S.edits, id="edits"),
        rx.box(
            rx.data_editor(
                columns=[{"title": "Name", "type": "str"}, {"title": "Age", "type": "int"}],
                data=[["alice", 30], ["bob", 40]],
                on_cell_edited=S.cell_edited,
                height="150px",
                width="300px",
            ),
            id="editor-box",
        ),
    )


app = rx.App()
app.add_page(index)
