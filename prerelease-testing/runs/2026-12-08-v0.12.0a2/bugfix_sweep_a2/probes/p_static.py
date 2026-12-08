"""Python-level probes for 0.12 train bug-fix entries (no server).

usage: <venv>/bin/python -I p_static.py <venv-name: new|ctrl-0.12.0a1|prev>
Prints one RESULT line per check. Run from a neutral cwd.
"""

import dataclasses
import sys
import traceback
import warnings
from typing import Generic, TypedDict, TypeVar

import reflex as rx

VENV = sys.argv[1]
assert f"/a2/envs/{VENV}/" in rx.__file__, rx.__file__


def run(name, fn):
    try:
        out = fn()
        print(f"RESULT {name}: OK {out}")
    except Exception as e:  # noqa: BLE001
        print(f"RESULT {name}: EXC {type(e).__name__}: {e}")
        notes = getattr(e, "__notes__", None)
        if notes:
            print(f"   notes: {notes}")


def p7308():
    class DcState(rx.State):
        items: list[int] = dataclasses.field(default_factory=list)

    return f"class defined without error; default={DcState.get_fields()['items'].default if hasattr(DcState, 'get_fields') else '?'}"


def p7699():
    from reflex_base.utils.serializers import serialize

    @dataclasses.dataclass
    class Pt:
        x: int
        y: str

    return repr(serialize(Pt(1, "a"), get_type=True))


def p7706_obj():
    class Foo:
        def __repr__(self):
            return "Foo(" + "x" * 300 + ")"

    rx.box(Foo())
    return "no error"


def p7706_event():
    rx.box(rx.redirect("/x"))
    return "no error"


def p7867():
    import functools

    def deco(fn):
        @functools.wraps(fn)
        def inner(*a, **k):
            return fn(*a, **k)

        return inner

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")

        class DecoState(rx.State):
            v: int = 0

            @deco
            @rx.event
            def first(self):
                self.v += 1

            @deco
            @rx.event
            def second(self):
                self.v += 2

        return [str(x.message)[:400] for x in w]


T = TypeVar("T")


class P(TypedDict, Generic[T]):
    a: T
    b: str


class TDState(rx.State):
    p: P[int] = {"a": 1, "b": "x"}
    ps: P[str] = {"a": "s", "b": "y"}


def p7887():
    return f"{TDState.p['a']!s} | {TDState.p['b']!s} | type={TDState.p['a']._var_type}"


class RState(rx.State):
    step: int = 2
    flag: bool = False


def p7914():
    return str(rx.Var.range(0, 10, RState.step))


def p7917():
    cs = rx._x.client_state(0)
    comp = rx.button("x", on_click=rx.cond(RState.flag, cs.set(5), None))
    return str(comp.render())[:600]


class FState(rx.State):
    items: list[str] = ["a", "b"]

    @classmethod
    def render_cls(cls, item: rx.Var[str]):
        return rx.text(item)

    def render_kwonly(item, *, flag=1):  # noqa: N805
        return rx.text(item)


def p7957_cls():
    c = rx.foreach(FState.items, FState.render_cls)
    return str(c.render())[:300]


def p7957_kwonly():
    def r(item, *, flag=1):
        return rx.text(item)

    c = rx.foreach(FState.items, r)
    return str(c.render())[:300]


def p7957_kwargs():
    def r(item, **kwargs):
        return rx.text(item, kwargs.get("index", "noidx"))

    c = rx.foreach(FState.items, r)
    return str(c.render())[:300]


class EvState(rx.State):
    n: int = 0

    @rx.event
    def bump(self):
        self.n += 1


def p7961_star():
    return str(rx.input(on_change=lambda *args: EvState.bump()).render())[:400]


def p7961_kwargs():
    return str(rx.input(on_change=lambda key, **kwargs: EvState.bump()).render())[:400]


def p7961_kwonly_default():
    return str(rx.input(on_change=lambda key, *, flag=1: EvState.bump()).render())[:400]


def p7961_kwonly_nodefault():
    return str(rx.input(on_change=lambda key, *, flag: EvState.bump()).render())[:400]


def p7961_noargs():
    return str(rx.button(on_click=lambda *args: EvState.bump()).render())[:400]


def p8051():
    out = []
    for c in (
        rx.el.img(src="/a.png", fetch_priority="high"),
        rx.el.link(href="/a.css", rel="stylesheet", fetch_priority="low"),
        rx.el.script(src="/a.js", fetch_priority="auto"),
        rx.script(src="/a.js", fetch_priority="high"),
        rx.el.source(src_set="/a.png", width=800, height=400),
        rx.el.img(src="/a.png", width="10px", custom_attrs={"width": 800, "height": 400}),
    ):
        out.append(str(c))
    return " || ".join(x.replace("\n", " ") for x in out)


def p8051_bad():
    return str(rx.el.img(src="/a.png", fetch_priority="urgent"))


def p7824_list():
    return str(rx.toast.provider(hotkey=["altKey", "KeyT"])).replace("\n", " ")[:300]


def p7824_str():
    return str(rx.toast.provider(hotkey="altKey+KeyT")).replace("\n", " ")[:300]


class FocusState(rx.State):
    rows: list[str] = ["r1", "r2", "r3"]
    target_id: str = "r2"


def p7904():
    c = rx.foreach(
        FocusState.rows,
        lambda item: rx.hstack(
            rx.input(id=f"row-{item}"),
            rx.button("clr", on_click=rx.set_value(f"row-{item}", "")),
            rx.button("focus", on_click=rx.set_focus(f"row-{item}")),
            rx.button("blur", on_click=rx.event.blur_focus(f"row-{item}")),
        ),
    )
    plain = rx.button("pf", on_click=rx.set_focus(FocusState.target_id))
    return (str(c.render())[:900] + " || " + str(plain.render())[:400]).replace("\n", " ")


def p8074():
    from reflex_base.utils import serializers

    infos = []
    for name in ("get_serializer", "has_serializer", "get_serializer_type"):
        f = getattr(serializers, name, None)
        if f is not None and hasattr(f, "cache_info"):
            infos.append(f"{name}:{f.cache_info().maxsize}")
    return infos


def p7788():
    from reflex_base.components.props import PropsBase

    class Inner(PropsBase):
        a_b: int = 1
        c_d: str = "x"

    class Outer(PropsBase):
        name_x: str = "o"
        inner_p: Inner = Inner()
        other: int = 3

    o = Outer(inner_p=Inner(a_b=5, c_d="y"))
    return f"include={o.dict(include={'inner_p'})} exclude={o.dict(exclude={'other'})} all={o.dict()}"


class MState(rx.State):
    tags: set[str] = {"c", "d"}


def p7890_match():
    c = rx.match(MState.tags, ({"c", "d"}, rx.text("cd")), ({"x"}, rx.text("x")), rx.text("none"))
    return str(c.render())[:600].replace("\n", " ")


def p7866():
    from reflex_base.vars.sequence import LiteralStringVar

    return f"{RState.step.to_string().split()!s} || {LiteralStringVar.create('a😀b').split('')!s}"


for name, fn in list(globals().items()):
    if name.startswith("p") and name[1:5].isdigit() and callable(fn):
        run(name, fn)
