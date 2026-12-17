import os
import sys

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from corpus import REPL_NEW, cases  # noqa: E402

CASES = cases()


class VarH:
    @staticmethod
    def b(x):
        return rx.cond(x, "True", "False")

    @staticmethod
    def splitjoin(s, sep):
        return s.split(sep).join("|")

    @staticmethod
    def rev(s):
        return s.reversed()

    @staticmethod
    def length(s):
        return s.length().to_string()


class S(rx.State):
    inputs: list[str] = [c[1] for c in CASES]
    repl: list[str] = list(REPL_NEW)
    opt: str | None = None
    text: str = "a {p} b {p} c"
    email: str = "alice@example bob@test"
    clicks: int = 0

    @rx.event
    def bump(self):
        self.clicks += 1
        self.text = f"a {{p}} b {{p}} c{self.clicks}"


def span(kind, cid, value):
    return rx.el.span(value, id=f"{kind}-{cid}", data_case=cid, data_kind=kind)


def index():
    rows = []
    for i, (cid, inp, op) in enumerate(CASES):
        rows.append(rx.el.div(
            span("L", cid, op(rx.Var.create(inp), VarH)),
            " ",
            span("S", cid, op(S.inputs[i].to(str), VarH)),
        ))
    # Var new values (state list), state text.
    for j in range(len(REPL_NEW)):
        rows.append(rx.el.div(span("V", f"replvar{j}", S.text.replace("{p}", S.repl[j].to(str)))))
    # regex search Var: group refs no longer expand (#8136, documented)
    rx_search = rx.Var(r"/(\w+)@(\w+)/g").to(str)
    rows.append(rx.el.div(span("X", "regex_groups", S.email.replace(rx_search, "$2 at $1"))))
    rows.append(rx.el.div(span("X", "regex_amp", S.email.replace(rx_search, "<$&>"))))
    rows.append(rx.el.div(span("X", "regex_plain", S.email.replace(rx_search, "X"))))
    # None-able var
    for name, fn in [
        ("strip", lambda v: v.strip()), ("lstrip", lambda v: v.lstrip()), ("title", lambda v: v.title()),
        ("cap", lambda v: v.capitalize()), ("upper", lambda v: v.upper()), ("replace", lambda v: v.replace("a", "$&")),
        ("length", lambda v: v.length().to_string()), ("reversed", lambda v: v.reversed()),
    ]:
        rows.append(rx.el.div(span("N", f"none_{name}", fn(S.opt))))
    rows.append(rx.el.button("bump", id="bump", on_click=S.bump))
    rows.append(rx.el.div(span("C", "clicks", S.clicks.to_string()), id="ready"))
    return rx.el.div(*rows)


app = rx.App()
app.add_page(index)
