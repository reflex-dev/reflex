"""VERIFIER: rx.plotly(data=<Figure | None state var>) warning. usage: vnonefig.py <venv-substr>"""
import sys
import plotly.graph_objects as go
import reflex as rx
assert sys.argv[1] in rx.__file__, rx.__file__


class PS(rx.State):
    fig_none: go.Figure | None = None


rx.plotly(data=PS.fig_none, layout={"title": {"text": "layout set"}})
print("created OK")
