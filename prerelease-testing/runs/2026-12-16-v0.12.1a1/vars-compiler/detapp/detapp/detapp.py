"""App exercising compile-order sources: many states with client storage, client-only components
in app wraps / pages / a state's component value, memos, ComponentState, SharedState."""
import os

import plotly.graph_objects as go
import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__

FIG = go.Figure(data=[go.Bar(x=[1, 2], y=[3, 4])])


class Base(rx.State):
    pass


STATES = []
for i in range(12):
    ns = {
        "__annotations__": {"tok": str, "ck": str, "ss": str, "plain": int},
        "tok": rx.LocalStorage("", name=f"tok{i}", sync=bool(i % 2)),
        "ck": rx.Cookie("", name=f"ck{i}", max_age=100 + i),
        "ss": rx.SessionStorage("", name=f"ss{i}"),
        "plain": i,
        "__module__": __name__,
    }
    parent = Base if i % 3 else rx.State
    STATES.append(type(f"Store{i:02d}", (parent,), ns))


class CompState(rx.State):
    n: int = 0

    @rx.var
    def comp(self) -> rx.Component:
        return rx.fragment(
            rx.plotly(data=FIG),
            rx.data_table(data=[[1, 2]], columns=["a", "b"]),
            rx.video(src="https://example.com/x.mp4"),
            rx.text(self.n),
        )


class Counter(rx.ComponentState):
    count: int = 0

    @rx.event
    def inc(self):
        self.count += 1

    @classmethod
    def get_component(cls, **props):
        return rx.button(cls.count, on_click=cls.inc, **props)


@rx.memo
def badge(label: rx.Var[str]) -> rx.Component:
    return rx.badge(label, rx.plotly(data=FIG))


def index():
    return rx.vstack(
        *[rx.text(s.tok, s.ck, s.ss, s.plain) for s in STATES],
        CompState.comp,
        Counter.create(),
        Counter.create(),
        badge(label="x"),
        rx.data_table(data=[[1]], columns=["c"]),
        rx.video(src="https://example.com/y.mp4"),
    )


def other():
    return rx.vstack(rx.plotly(data=FIG), rx.link("home", href="/"))


app = rx.App(
    extra_app_wraps={
        (60, "PlotWrap"): lambda stateful: rx.fragment(rx.plotly(data=FIG)),
        (61, "TableWrap"): lambda stateful: rx.fragment(rx.data_table(data=[[1]], columns=["w"])),
        (62, "VideoWrap"): lambda stateful: rx.fragment(rx.video(src="https://example.com/z.mp4")),
    }
)
app.add_page(index)
app.add_page(other, route="/other")
