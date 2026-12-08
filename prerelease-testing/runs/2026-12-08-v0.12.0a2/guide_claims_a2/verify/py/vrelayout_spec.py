"""VERIFIER: can a handler on the stock rx.plotly on_relayout receive the event data? usage: vrelayout_spec.py <venv-substr>"""
import sys
from typing import Any
import plotly.graph_objects as go
import reflex as rx
assert sys.argv[1] in rx.__file__, rx.__file__


class S(rx.State):
    keys: list[str] = []

    @rx.event
    def with_data(self, data: dict[str, Any]):
        self.keys = sorted(data)

    @rx.event
    def plain(self):
        pass


f = go.Figure(go.Scatter(x=[1], y=[1]))
for name, kw in {"one-arg handler": dict(on_relayout=S.with_data), "lambda passing data": dict(on_relayout=lambda d: S.with_data(d)), "no-arg handler": dict(on_relayout=S.plain)}.items():
    try:
        c = rx.plotly(data=f, **kw)
        r = str(c.render())
        i = r.find("onRelayout")
        print(f"== {name}: OK {r[i:i+200] if i >= 0 else '(no onRelayout)'}")
    except Exception as e:
        print(f"== {name}: {type(e).__name__}: {str(e)[:400]}")
