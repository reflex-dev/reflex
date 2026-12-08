"""#7381 bugfix semantics at instance level: parent var + mixin no-default redeclare; re-annotation default type."""
import os
import traceback

import reflex as rx

EXPECT = os.environ["EXPECT_VENV"]
assert f"/envs/{EXPECT}/" in rx.__file__, rx.__file__


def inst(cls):
    # instantiate the whole tree from the root, return the requested substate
    root = cls.get_root_state()(_reflex_internal_init=True)
    return root.get_substate(cls.get_full_name().split(".")[1:]) if cls is not root.__class__ else root


def case(label, fn):
    try:
        print(f"OK   {label}: {fn()}")
    except BaseException as e:  # noqa: BLE001
        print(f"EXC  {label}: {type(e).__name__}: {e}")
        traceback.print_exc(limit=-3)


class Par(rx.State):
    count: int = 7


class MX(rx.State, mixin=True):
    count: int

    @rx.event
    def bump(self):
        self.count += 1


class Ch(MX, Par):
    pass


def c3():
    ch = inst(Ch)
    par = ch.parent_state
    before = (par.count, ch.count)
    ch.bump()
    after = (par.count, ch.count)
    return f"(parent.count, child.count) before={before} after bump={after}; Ch own fields has count={'count' in Ch.get_fields() and Ch.get_fields()['count'] is not Par.get_fields()['count']} Ch.base_vars has count={'count' in Ch.base_vars}"


case("parent var + mixin `count: int` (no default)", c3)


class MS(rx.State, mixin=True):
    count: str


class Solo(MS, rx.State):
    pass


case("mixin `count: str` with no default, alone", lambda: f"value={inst(Solo).count!r}")


class Par2(rx.State):
    count: int = 7


class MS2(rx.State, mixin=True):
    count: str


class Ch2(MS2, Par2):
    pass


case("parent `count: int = 7` + mixin `count: str` (no default)", lambda: f"child.count={inst(Ch2).count!r} parent.count={inst(Ch2).parent_state.count!r}")


class Par3(rx.State):
    count: int = 7


class Ch3(Par3):
    count: str


case("substate re-annotates parent `count: int = 7` as `count: str`", lambda: f"child.count={inst(Ch3).count!r}, field default={Ch3.get_fields()['count'].default!r}")


class MA(rx.State, mixin=True):
    items: list[str] = ["a"]


class MB(rx.State, mixin=True):
    items: list[str]


class Ch12(MB, MA, rx.State):
    pass


case("mixin no-default first, mixin with default second", lambda: f"items={inst(Ch12).items!r}")


class MC(rx.State, mixin=True):
    items: list[str]


class OnlyNoDefault(MC, rx.State):
    pass


case("single mixin `items: list[str]` no default", lambda: f"items={inst(OnlyNoDefault).items!r}")
