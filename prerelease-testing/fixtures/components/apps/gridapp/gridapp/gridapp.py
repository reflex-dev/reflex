"""data_editor vertical borders (#8040), dropdown falsy values (#8059), edit round trip, CMP-31 overlay;
plotly optional figure (#8253); moment locale isolation (CMP-11)."""

import datetime
import os

import plotly.graph_objects as go
import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', '')}/".replace('//', '/') in rx.__file__, rx.__file__  # EXPECT_VENV=<venv name>; unset: any venv

VB = os.environ.get("VB", "1") == "1"
COLS4 = [{"title": f"c{i}", "type": "str", "width": 100} for i in range(4)]
ROWS4 = [[f"r{r}c{c}" for c in range(4)] for r in range(3)]
THEME = {"border_color": "#ff0000", "horizontal_border_color": "#ffffff"}


class S(rx.State):
    borders: dict[int, bool] = {0: True, 1: False}
    flag: bool = False
    dd_data: list[list] = [[0, 0, "x"], [False, 1, "y"], [None, 2, "z"], ["a", 3, "w"], [1, 4, ""], [True, 5, "t"]]
    edits: list[str] = []
    fig: go.Figure | None = None
    fig_count: int = 0

    @rx.event
    def flip_borders(self):
        self.borders = {1: True, 2: False}
        self.flag = not self.flag

    @rx.event
    def edit_cell(self, pos: tuple[int, int], val: dict):
        col, row = pos
        v = val.get("data")
        if isinstance(v, dict):
            v = v.get("value")
        self.dd_data[row][col] = v
        self.edits.append(f"{col},{row}={v!r}:{type(v).__name__}")

    @rx.event
    def set_fig(self):
        self.fig_count += 1
        self.fig = go.Figure(go.Bar(x=["a", "b"], y=[1, self.fig_count]))

    @rx.event
    def clear_fig(self):
        self.fig = None


def vb_editor(wid, vb):
    return rx.box(rx.data_editor(columns=COLS4, data=ROWS4, vertical_border=vb, theme=THEME, row_markers="none",
                                 width="420px", height="150px"), id=wid, width="420px")


def index():
    vb_section = rx.vstack(
        vb_editor("vb-map", {1: False, 3: False}),
        vb_editor("vb-state", S.borders),
        vb_editor("vb-cb", rx.Var(_js_expr="Boolean")),
        vb_editor("vb-varval", {2: S.flag}),
        vb_editor("vb-false", False),
        vb_editor("vb-true", True),
        rx.button("flip", on_click=S.flip_borders, id="flip"),
    ) if VB else rx.text("VB disabled")
    return rx.hstack(
        vb_section,
        rx.vstack(
            rx.box(rx.data_editor(
                columns=[{"title": "dd", "type": "dropdown", "allowedValues": [0, 1, False, True, "a"], "width": 120},
                         {"title": "n", "type": "int", "width": 80}, {"title": "s", "type": "str", "width": 80}],
                data=S.dd_data, on_cell_edited=S.edit_cell, row_markers="none", width="300px", height="260px",
            ), id="dd"),
            rx.el.pre(S.dd_data.to_string(), id="dd-data"),
            rx.el.pre(S.edits.join("\n"), id="dd-edits"),
            rx.box(rx.data_editor(
                columns=[{"title": "img", "type": "image", "width": 120}, {"title": "name", "type": "str"}],
                data=[[["/red.png", "/blue.png"], "two"], ["/red.png", "one"]], row_height=60, width="300px", height="200px",
            ), id="img-de"),
        ),
        align="start",
    )


def plotly_page():
    return rx.vstack(
        rx.button("set fig", on_click=S.set_fig, id="set-fig"),
        rx.button("clear fig", on_click=S.clear_fig, id="clear-fig"),
        rx.box(rx.plotly(data=S.fig), id="plt-direct", width="500px"),
        rx.box(rx.cond(S.fig, rx.plotly(data=S.fig), rx.text("no figure", id="nofig")), id="plt-cond", width="500px"),
    )


DATE = datetime.datetime(2024, 3, 14, 12, 0)


def moment_page():
    fmt = "dddd D MMMM YYYY"
    return rx.vstack(
        rx.moment(date=DATE, format=fmt, id="plain"),
        rx.moment(date=DATE, format=fmt, locale="fr", id="french"),
        rx.moment(date=DATE, format=fmt, id="plain2"),
        rx.moment(date=DATE, format=fmt, locale="en", id="english"),
        rx.moment(date=DATE, from_now=True, id="fromnow"),
    )


app = rx.App()
app.add_page(index)
app.add_page(plotly_page, route="/plotly")
app.add_page(moment_page, route="/moment")
