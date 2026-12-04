"""#7381 mixin var conflicts and redeclaration semantics, plus #7713 in-place ops at Python level."""
import os
import traceback

import reflex as rx

EXPECT = os.environ["EXPECT_VENV"]
assert f"/envs/{EXPECT}/" in rx.__file__, rx.__file__


def case(label, fn):
    try:
        out = fn()
        print(f"OK   {label}: {out}")
    except BaseException as e:  # noqa: BLE001
        tb = traceback.extract_tb(e.__traceback__)
        user = [f for f in tb if f.filename.endswith("p_mixins.py")]
        where = f" [user line {user[-1].lineno}]" if user else ""
        print(f"EXC  {label}: {type(e).__name__}: {e}{where}")


def c1():
    class MA(rx.State, mixin=True):
        count: int = 1

    class MB(rx.State, mixin=True):
        count: int = 2

    class Both(MA, MB, rx.State):
        pass

    return f"Both().count default={Both.get_fields()['count'].default}"


case("two mixins, same var, both with defaults", c1)


def c2():
    class MA2(rx.State, mixin=True):
        count: int = 1

    class MB2(rx.State, mixin=True):
        count: int

    class Both2(MA2, MB2, rx.State):
        pass

    return f"default={Both2.get_fields()['count'].default}"


case("mixin A default, mixin B no-default redeclare", c2)


def c3():
    class Par(rx.State):
        count: int = 7

    class MX(rx.State, mixin=True):
        count: int

        @rx.event
        def bump(self):
            self.count += 1

    class Ch(MX, Par):
        pass

    return f"Ch fields own={'count' in Ch.__fields__ if hasattr(Ch,'__fields__') else '?'} Ch.count default via Par={Par.get_fields()['count'].default} inherited_vars={'count' in Ch.inherited_vars} base_vars={'count' in Ch.base_vars}"


case("parent var + mixin redeclare without default (bugfix: should use parent's var)", c3)


def c4():
    class Par4(rx.State):
        count: int = 7

    class Ch4(Par4):
        count: str

    return f"Ch4 count default={Ch4.get_fields()['count'].default!r}"


case("re-annotate parent var with another type on substate", c4)


def c5():
    class MA5(rx.State, mixin=True):
        count: int = 1

    class MB5(rx.State, mixin=True):
        count: int = 1

    class Both5(MA5, MB5, rx.State):
        pass

    return "created"


case("two mixins, same var, SAME default and type", c5)


def c6():
    class Base6(rx.State, mixin=True):
        count: int = 0

    class MA6(Base6, mixin=True):
        pass

    class MB6(Base6, mixin=True):
        pass

    class Both6(MA6, MB6, rx.State):
        pass

    return f"diamond ok default={Both6.get_fields()['count'].default}"


case("diamond: both mixins inherit the var from a common mixin", c6)


def c7():
    class MA7(rx.State, mixin=True):
        count: int = 1

    class MB7(rx.State, mixin=True):
        count: int = 2

    class Both7(MA7, MB7, rx.State):
        count: int = 3

    return f"combined-state redeclare ok default={Both7.get_fields()['count'].default}"


case("two mixins conflict, combining state declares the var itself (documented fix)", c7)


def c8():
    class MA8(rx.State, mixin=True):
        _secret: int = 1

    class MB8(rx.State, mixin=True):
        _secret: int = 2

    class Both8(MA8, MB8, rx.State):
        pass

    return f"backend var conflict -> default={Both8.get_fields()['_secret'].default}"


case("two mixins, same BACKEND var", c8)


def c9():
    class MA9(rx.State, mixin=True):
        @rx.var
        def total(self) -> int:
            return 1

    class MB9(rx.State, mixin=True):
        @rx.var
        def total(self) -> int:
            return 2

    class Both9(MA9, MB9, rx.State):
        pass

    return "computed var conflict -> created"


case("two mixins, same computed var", c9)


def c10():
    class MA10(rx.ComponentState, mixin=True):
        value: int = 0

    class MB10(rx.State, mixin=True):
        value: int = 5

    class CS10(MA10, MB10, rx.ComponentState):
        @classmethod
        def get_component(cls, *a, **k):
            return rx.text(cls.value)

    return "ComponentState with conflicting mixins created"


case("ComponentState combining two conflicting mixins", c10)


def c11():
    class MA11(rx.State, mixin=True):
        count: int = 1

    class MB11(rx.State, mixin=True):
        count: str = "x"

    class Both11(MA11, MB11, rx.State):
        pass

    return f"type conflict default={Both11.get_fields()['count'].default!r}"


case("two mixins, same var, DIFFERENT types", c11)


def c12():
    class MA12(rx.State, mixin=True):
        items: list[str] = []

    class MB12(rx.State, mixin=True):
        items: list[str]

    class Ch12a(MA12, rx.State):
        pass

    class Ch12b(MB12, MA12, rx.State):
        pass

    return f"no-default second (order B,A) ok default={Ch12b.get_fields()['items'].default!r}"


case("mixin order: no-default mixin first, default mixin second", c12)
