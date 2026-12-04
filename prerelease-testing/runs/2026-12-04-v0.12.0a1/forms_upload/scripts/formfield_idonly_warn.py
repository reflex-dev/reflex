"""#7724: id-only control inside a named rx.form.field (as_child) — compile warning / TypedDict check. usage: python formfield_idonly_warn.py <venv>"""
import logging
import sys
from typing import TypedDict

import reflex as rx

assert f"/envs/{sys.argv[1]}/" in rx.__file__, rx.__file__
logging.basicConfig(level=logging.WARNING, format="LOG %(levelname)s: %(message)s")


class Req(TypedDict):
    email: str


class S(rx.State):
    @rx.event
    def submit(self, form_data: Req):
        pass


try:
    rx.form(
        rx.form.field(rx.form.control(rx.input(id="email_id"), as_child=True), name="email"),
        on_submit=S.submit,
    )
    print("CREATED OK")
except Exception as e:
    print("RAISED", type(e).__name__, str(e)[:400])
