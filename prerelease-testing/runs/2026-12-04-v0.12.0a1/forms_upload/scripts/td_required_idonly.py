"""A TypedDict handler whose required field is filled only by an id-only control. usage: python td_required_idonly.py <venv-name>"""
import sys
from typing import TypedDict

import reflex as rx

assert f"/envs/{sys.argv[1]}/" in rx.__file__, rx.__file__


class Req(TypedDict):
    email: str
    agree: bool


class S(rx.State):
    @rx.event
    def submit(self, form_data: Req):
        pass


try:
    f = rx.form(
        rx.input(id="email"),
        rx.checkbox(name="agree"),
        on_submit=S.submit,
    )
    print("CREATED OK")
except Exception as e:
    print("RAISED", type(e).__name__)
    print(str(e))
