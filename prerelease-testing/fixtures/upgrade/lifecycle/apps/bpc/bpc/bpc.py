"""build-plugins-cli test app."""

import asyncio
import contextlib
import os
import time

import reflex as rx


class State(rx.State):
    counter: int = 0

    @rx.event
    def inc(self):
        self.counter += 1


def nav():
    return rx.hstack(
        rx.link("home", href="/", id="nav-home"),
        rx.link("long1", href="/long1", id="nav-long1"),
        rx.link("long2", href="/long2", id="nav-long2"),
        rx.link("metapage", href="/metapage", id="nav-metapage"),
        rx.link("grid", href="/grid", id="nav-grid"),
    )


def index():
    return rx.vstack(
        nav(),
        rx.heading("Home"),
        rx.text(State.counter, id="counter"),
        rx.button("inc", on_click=State.inc, id="inc"),
    )


def long_page(name, other):
    return rx.box(
        nav(),
        rx.heading(name, id="heading"),
        *[rx.box(f"{name} row {i}", height="100px", id=f"row-{i}") for i in range(60)],
        rx.link(f"to {other}", href=f"/{other}", id="bottom-link"),
    )


def long1():
    return long_page("long1", "long2")


def long2():
    return long_page("long2", "long1")


class LocalCounter(rx.ComponentState):
    n: int = 0

    @rx.event
    def bump(self):
        self.n += 1

    @classmethod
    def get_component(cls, **props):
        return rx.button(cls.n, on_click=cls.bump, id="local-counter", **props)


def metapage():
    return rx.vstack(nav(), rx.text("meta page"), rx.text(State.counter), LocalCounter.create())


def grid():
    return rx.vstack(
        nav(),
        rx.el.div(
            rx.el.div("c1", class_name="col-1", id="c1"),
            rx.el.div("c5", class_name="col-5 offset-1", id="c5"),
            style={"display": "flex", "width": "1200px"},
        ),
        rx.text("custom", class_name="bpc-custom", id="custom"),
        rx.el.div("tw", class_name="bg-blue-500 p-4 text-white", id="tw"),
        rx.card(rx.badge("radix badge"), id="card"),
    )


@contextlib.asynccontextmanager
async def hanging_cleanup():
    print("BPC lifespan: startup", flush=True)
    try:
        yield
    finally:
        print("BPC lifespan: cleanup begins (will hang)", flush=True)
        if os.environ.get("BPC_HANG") == "async":
            while True:
                try:
                    await asyncio.sleep(3600)
                except asyncio.CancelledError:
                    print("BPC lifespan: cleanup cancelled, still hanging", flush=True)
        elif os.environ.get("BPC_HANG") == "sync":
            time.sleep(3600)
        print("BPC lifespan: cleanup done", flush=True)


class RaisingTransformer:
    """ASGI transformer that raises during lifespan startup before acking."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan" and os.environ.get("BPC_TRANSFORMER_RAISE"):
            msg = "BPC transformer boom before lifespan startup ack"
            raise RuntimeError(msg)
        await self.app(scope, receive, send)


app_kwargs = {}
if os.environ.get("BPC_SCROLL") == "0":
    app_kwargs["scroll_restoration"] = False
if os.environ.get("BPC_TRANSFORMER_RAISE"):
    app_kwargs["api_transformer"] = RaisingTransformer

app = rx.App(
    head_components=[
        rx.el.meta(name="app-head", content="APP"),
        rx.el.script("window.__order = (window.__order || []).concat('app-inline');"),
    ],
    stylesheets=["/grid.css"],
    **app_kwargs,
)
if os.environ.get("BPC_HANG"):
    app.register_lifespan_task(hanging_cleanup)
app.add_page(index)
app.add_page(long1, route="/long1")
app.add_page(long2, route="/long2")
app.add_page(grid, route="/grid")
if not os.environ.get("BPC_DROP_META"):
    app.add_page(metapage, route="/metapage", title="Meta Page", meta=[{"name": "page-meta", "content": "P"}])
