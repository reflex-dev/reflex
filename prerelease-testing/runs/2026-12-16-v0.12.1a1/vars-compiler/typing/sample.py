"""Type-check sample: rx.cond overloads, EnvVar, EventChain.invocation, pointer handlers, StringVar ops, ref."""
from typing import assert_type, reveal_type

import reflex as rx
from reflex.event import EventChain, PointerEventInfo
from reflex_base.environment import EnvVar, env_var
from reflex_base.vars import FunctionStringVar, FunctionVar, Var
from reflex_base.vars.sequence import StringVar


class S(rx.State):
    flag: bool = False
    name: str = ""
    n: int = 0
    maybe: str | None = None
    clicks: list[int] = []

    @rx.event
    def on_ptr(self, info: PointerEventInfo):
        self.clicks.append(info["detail"])

    @rx.event
    def on_ptr_noarg(self):
        self.n += 1

    @rx.event
    def on_two(self, a: int, b: str):
        pass


# rx.cond overloads (#8259)
c1 = rx.cond(S.flag, "a", "b")
reveal_type(c1)
c2 = rx.cond(S.flag, rx.text("a"), rx.text("b"))
reveal_type(c2)
c3 = rx.cond(S.flag, rx.text("a"))
reveal_type(c3)
c4 = rx.cond(S.flag, S.name, "x")
reveal_type(c4)
c5 = rx.cond(S.flag, 1, 2)
reveal_type(c5)
c6 = rx.cond(S.flag, S.n, 2.5)
reveal_type(c6)
c7 = rx.cond(True, "a", "b")
reveal_type(c7)
c8 = rx.cond(S.maybe, S.maybe, "none")
reveal_type(c8)

# EnvVar (#8270)
E1 = EnvVar("MY_E1", "", str)
reveal_type(E1)
E2 = EnvVar[str]("MY_E2", "", type_=str)
reveal_type(E2)
E3: EnvVar[int] = EnvVar("MY_E3", 3, int)
v1: str = E1.get()
v3: int = E3.get()
reveal_type(E1.type_)


class MyEnv:
    FOO: EnvVar[bool] = env_var(False)
    BAR: EnvVar[int | None] = env_var(None)


# EventChain.invocation (#6722)
chain = EventChain(events=[], args_spec=lambda: [], invocation=None)
inv = chain.invocation
reveal_type(inv)
if inv is not None:
    called = inv.call("x")
chain2 = EventChain(events=[], args_spec=lambda: [], invocation=FunctionStringVar.create("f"))
chain3 = EventChain(events=[], args_spec=lambda: [], invocation=Var(_js_expr="notfn"))  # expected error on new

# Pointer handlers (#8271)
b1 = rx.button("x", on_click=S.on_ptr)
b2 = rx.button("x", on_click=S.on_ptr_noarg)
b3 = rx.button("x", on_double_click=S.on_ptr)
b4 = rx.el.div(on_click=lambda e: S.on_ptr(e))
b5 = rx.button("x", on_click=lambda: S.on_two(1, "a"))
b6 = rx.box(on_click=S.on_ptr, on_context_menu=S.on_ptr, on_mouse_up=S.on_ptr)

# StringVar ops
sv = S.name
reveal_type(sv.replace("a", "b"))
reveal_type(sv.title())
reveal_type(sv.strip())
reveal_type(sv.strip("x"))
reveal_type(S.maybe)

# rx.vars.ref (#7897)
r = rx.vars.ref("grid")
reveal_type(r)
cur = r.current
