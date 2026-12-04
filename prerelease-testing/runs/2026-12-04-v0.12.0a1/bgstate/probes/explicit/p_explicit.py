"""#7033 state_explicit_event_handlers=True (rxconfig.py in this dir). Run with cwd = this dir."""
import os
import sys
import traceback

sys.path.insert(0, os.getcwd())
import reflex as rx
from reflex.event import EventHandler

EXPECT = os.environ["EXPECT_VENV"]
assert f"/envs/{EXPECT}/" in rx.__file__, rx.__file__
from reflex.config import get_config

print("state_explicit_event_handlers =", getattr(get_config(), "state_explicit_event_handlers", "n/a"))


def case(label, fn):
    try:
        print(f"OK   {label}: {fn()}")
    except BaseException as e:  # noqa: BLE001
        print(f"EXC  {label}: {type(e).__name__}: {str(e)[:400]}")


class Mix(rx.State, mixin=True):
    m: int = 0

    @rx.event
    def mix_ev(self):
        self.m += 1

    def mix_plain(self):
        self.m += 100


class S(Mix, rx.State):
    n: int = 0

    def helper(self) -> int:
        return 5

    @rx.event
    def inc(self):
        self.n += self.helper()

    def plain_inc(self):
        self.n += 1

    async def plain_async(self):
        self.n += 1

    @rx.event(background=True)
    async def bg(self):
        async with self:
            self.n += self.helper()

    def set_n_custom(self, v: int):
        self.n = v


class CS(rx.ComponentState):
    v: int = 0

    @rx.event
    def up(self):
        self.v += 1

    def plain_up(self):
        self.v += 1

    @classmethod
    def get_component(cls, **props):
        return rx.button(cls.v, on_click=cls.up)


for name in ["inc", "helper", "plain_inc", "plain_async", "bg", "mix_ev", "mix_plain", "set_n_custom", "set_n"]:
    case(f"S.{name} kind", lambda name=name: type(getattr(S, name, None)).__name__)
case("S.event_handlers keys", lambda: sorted(S.event_handlers))
case("CS.event_handlers keys", lambda: sorted(CS.event_handlers))
case("button(on_click=S.plain_inc)", lambda: str(rx.button("x", on_click=S.plain_inc).render())[:200])
case("button(on_click=S.plain_async)", lambda: str(rx.button("x", on_click=S.plain_async).render())[:200])
case("button(on_click=S.mix_plain)", lambda: str(rx.button("x", on_click=S.mix_plain).render())[:200])
case("button(on_click=S.inc) ok", lambda: "rendered" if rx.button("x", on_click=S.inc).render() else "?")
case("button(on_click=lambda: S.plain_inc())", lambda: str(rx.button("x", on_click=lambda: S.plain_inc()).render())[:200])
case("CS.create() with plain_up", lambda: str(CS.create()))


def page():
    return rx.button("x", on_click=S.plain_inc)


def run_app():
    app = rx.App()
    app.add_page(page, route="/", on_load=S.plain_inc)
    app._compile(dry_run=True) if hasattr(app, "_compile") else None
    return "compiled"


case("add_page(on_load=S.plain_inc)", run_app)
