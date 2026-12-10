"""downstream_a2: xy 0.0.10 Reflex integration — @rxy.data and @rxy.figure state charts that update on events."""

from typing import TypedDict

import numpy as np
import reflex as rx
import reflex_xy as rxy
import xy


class CloudData(TypedDict):
    x: np.ndarray
    y: np.ndarray
    magnitude: np.ndarray


class Dashboard(rx.State):
    points: int = 500
    slope: float = 0.6
    clicks: int = 0
    hovered: dict = {}

    @rxy.data
    def cloud(self) -> CloudData:
        rng = np.random.default_rng(7)
        x = rng.normal(size=self.points)
        y = self.slope * x + rng.normal(scale=0.2, size=self.points)
        return {"x": x, "y": y, "magnitude": np.hypot(x, y)}

    @rxy.figure
    def line(self) -> xy.Chart:
        t = np.linspace(0, 4 * np.pi, 200)
        return xy.line_chart(xy.line(t, np.sin(t) * self.slope), title=f"slope {self.slope:.1f}")

    @rx.event
    def more(self):
        self.points += 500
        self.slope += 0.5
        self.clicks += 1

    @rx.event
    def record_hover(self, event: rxy.PointHoverEvent):
        self.hovered = {**event.get("data", {}), **event.get("datum", {})}


def index() -> rx.Component:
    return rx.vstack(
        rx.heading("xyapp"),
        rx.text("points: ", rx.text.span(Dashboard.points, id="points"), " clicks: ", rx.text.span(Dashboard.clicks, id="clicks")),
        rx.button("more", on_click=Dashboard.more, id="more"),
        rx.box(
            rxy.scatter_chart(data=Dashboard.cloud, x="x", y="y", color="magnitude", on_point_hover=Dashboard.record_hover, height="300px"),
            id="cloud", width="600px",
        ),
        rx.box(rxy.chart(figure=Dashboard.line, height="240px"), id="fig", width="600px"),
        rx.text(Dashboard.hovered.to_string(), id="hovered"),
        rx.link("other", href="/other", id="lnk-other"),
    )


def other() -> rx.Component:
    return rx.vstack(rx.text("other page", id="other"), rx.link("back", href="/", id="lnk-back"))


app = rx.App()
app.add_page(index)
app.add_page(other, route="/other")
