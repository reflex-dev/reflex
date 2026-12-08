"""guide_claims_a2 plotly app: Plotly.js 4 claims (#7408). Runs on 0.11.0 (plotly comp 0.10.0) and 0.12."""

import os
from typing import Any

import plotly.graph_objects as go
from reflex_components_plotly.plotly import Plotly

try:
    from reflex_components_plotly.plotly import PlotlyMap
except ImportError:  # 0.11 component has no rx.plotly.map
    PlotlyMap = None

import reflex as rx

HAS_MAP = PlotlyMap is not None and os.environ.get("GP_NOMAP") != "1"


def scatter():
    return go.Figure(go.Scatter(x=[1, 2, 3], y=[4, 1, 2], mode="lines+markers", name="s"), layout={"title": {"text": "scatter"}})


def mapbox_fig():
    f = go.Figure(go.Scattermapbox(lat=[45.5, 48.85], lon=[-73.6, 2.35], mode="markers", marker={"size": 14}))
    f.update_layout(mapbox={"style": "open-street-map", "center": {"lat": 47, "lon": -30}, "zoom": 1}, margin={"l": 0, "r": 0, "t": 0, "b": 0})
    return f


def map_fig():
    f = go.Figure(go.Scattermap(lat=[45.5, 48.85], lon=[-73.6, 2.35], mode="markers", marker={"size": 14}))
    f.update_layout(map={"style": "open-street-map", "center": {"lat": 47, "lon": -30}, "zoom": 1}, margin={"l": 0, "r": 0, "t": 0, "b": 0})
    return f


class RelayoutPlotly(Plotly):
    """rx.plotly whose on_relayout passes Plotly's event data (the stock trigger passes none)."""

    on_relayout: rx.EventHandler[rx.event.passthrough_event_spec(dict[str, Any])]


if HAS_MAP:

    class RelayoutMap(PlotlyMap):
        """rx.plotly.map whose on_relayout passes Plotly's event data."""

        on_relayout: rx.EventHandler[rx.event.passthrough_event_spec(dict[str, Any])]


class PState(rx.State):
    fig: go.Figure = scatter()
    fig_none: go.Figure | None = None
    n: int = 0
    relayout_keys: list[str] = []
    relayout_plain: int = 0

    @rx.event
    def bump(self):
        self.n += 1
        self.fig = go.Figure(
            go.Bar(x=["a", "b", "c"], y=[self.n, self.n * 2, self.n * 3]),
            layout={"title": {"text": f"updated {self.n}"}},
        )

    @rx.event
    def set_fig(self):
        self.fig_none = scatter()

    @rx.event
    def on_relayout_data(self, data: dict[str, Any]):
        self.relayout_keys = sorted(data)

    @rx.event
    def on_relayout_plain(self):
        self.relayout_plain += 1

    title: str = "t0"

    @rx.event
    def retitle(self):
        self.title = self.title + "+"


def figs() -> rx.Component:
    return rx.vstack(
        rx.plotly(data=scatter(), id="p-scatter"),
        rx.plotly(data=go.Figure(go.Bar(x=["x", "y"], y=[3, 5])), id="p-bar"),
        rx.plotly(data=go.Figure(go.Heatmap(z=[[1, 2, 3], [3, 2, 1]])), id="p-heat"),
        rx.plotly(data=go.Figure(go.Pie(labels=["a", "b"], values=[1, 3])), id="p-pie"),
        rx.plotly(data=go.Figure(go.Surface(z=[[1, 2, 3], [2, 3, 4], [3, 4, 6]])), id="p-surface"),
        rx.button("bump", id="bump", on_click=PState.bump),
        rx.plotly(data=PState.fig, id="p-state"),
        rx.el.div(PState.n, id="n"),
    )


def none_fig() -> rx.Component:
    return rx.vstack(
        rx.el.div("none page", id="ready"),
        rx.plotly(data=PState.fig_none, layout={"title": {"text": "layout set"}}, id="p-none"),
        rx.button("set", id="set-fig", on_click=PState.set_fig),
    )


def mapbox_page() -> rx.Component:
    return rx.vstack(
        rx.el.div("mapbox page", id="ready"),
        RelayoutPlotly.create(data=mapbox_fig(), id="p-mapbox", on_relayout=PState.on_relayout_data, width="600px", height="400px"),
        rx.el.div(PState.relayout_keys.join(","), id="relayout-keys"),
    )


def mapbox_ns_page() -> rx.Component:
    return rx.vstack(
        rx.el.div("rx.plotly.mapbox page", id="ready"),
        rx.plotly.mapbox(data=mapbox_fig(), id="p-mapbox-ns", on_relayout=PState.on_relayout_plain),
        rx.el.div(PState.relayout_plain, id="relayout-plain"),
    )


def map_page() -> rx.Component:
    if not HAS_MAP:
        return rx.el.div("no rx.plotly.map", id="ready")
    return rx.vstack(
        rx.el.div("map page", id="ready"),
        RelayoutMap.create(data=map_fig(), id="p-map", on_relayout=PState.on_relayout_data, width="600px", height="400px"),
        rx.el.div(PState.relayout_keys.join(","), id="relayout-keys"),
    )


def white_fig():
    f = map_fig()
    f.update_layout(map={"style": "white-bg"})
    return f


def scatter_rl_page() -> rx.Component:
    # VERIFIER: non-map figure, stock on_relayout (no args) and data-passing subclass
    return rx.vstack(
        rx.el.div("scatter rl page", id="ready"),
        rx.plotly(data=scatter(), id="p-sc-plain", on_relayout=PState.on_relayout_plain, width="600px", height="350px"),
        rx.el.div(PState.relayout_plain, id="relayout-plain"),
        RelayoutPlotly.create(data=scatter(), id="p-sc-data", on_relayout=PState.on_relayout_data, width="600px", height="350px"),
        rx.el.div(PState.relayout_keys.join(","), id="relayout-keys"),
    )


def map_white_page() -> rx.Component:
    # VERIFIER: map figure whose style needs no network (white-bg)
    return rx.vstack(
        rx.el.div("map white page", id="ready"),
        RelayoutMap.create(data=white_fig(), id="p-map", on_relayout=PState.on_relayout_data, width="600px", height="400px"),
        rx.el.div(PState.relayout_keys.join(","), id="relayout-keys"),
    )


def map_rerender_page() -> rx.Component:
    # VERIFIER: OSM map (tiles blocked) plus a button that re-renders the plot via a state-bound layout
    return rx.vstack(
        rx.el.div("map rerender page", id="ready"),
        rx.button("retitle", id="retitle", on_click=PState.retitle),
        RelayoutMap.create(data=map_fig(), layout={"title": {"text": PState.title}}, id="p-map", on_relayout=PState.on_relayout_data, width="600px", height="400px"),
        rx.el.div(PState.relayout_keys.join(","), id="relayout-keys"),
    )


app = rx.App()
app.add_page(figs, route="/")
if os.environ.get("GP_NONONE") != "1":  # 0.11 prod build fails prerendering /none
    app.add_page(none_fig, route="/none")
app.add_page(mapbox_page, route="/mapbox")
app.add_page(mapbox_ns_page, route="/mapbox-ns")
app.add_page(map_page, route="/map")
app.add_page(scatter_rl_page, route="/scatter-rl")
if HAS_MAP:
    app.add_page(map_white_page, route="/map-white")
    app.add_page(map_rerender_page, route="/map-rerender")
