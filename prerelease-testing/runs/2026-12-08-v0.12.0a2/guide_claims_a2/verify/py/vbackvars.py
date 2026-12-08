"""VERIFIER: backend var / mixin var in UI expressions, per version. usage: python -I vbackvars.py <expected-venv-substring>"""
import sys, traceback
import reflex as rx
assert sys.argv[1] in rx.__file__, rx.__file__
print("reflex", rx.__version__ if hasattr(rx, "__version__") else "?", rx.__file__)


class BackState(rx.State):
    _secret: str = "x"


class CountMixin(rx.State, mixin=True):
    mcount: int = 5


class UsesMixin(CountMixin, rx.State):
    pass


cases = {
    "attr_type": lambda: type(BackState._secret).__module__ + "." + type(BackState._secret).__qualname__,
    "py_bool": lambda: bool(BackState._secret),
    "compare_expr": lambda: repr(BackState._secret == "x"),
    "compare_cond": lambda: str(rx.cond(BackState._secret == "x", rx.text("Match"), rx.text("No match")).render()),
    "truth_cond": lambda: str(rx.cond(BackState._secret, rx.text("Truthy"), rx.text("Falsy")).render()),
    "pytruth": lambda: str((rx.text("Truthy") if BackState._secret else rx.text("Falsy")).render()),
    "mixin_child": lambda: str(rx.text(CountMixin.mcount).render()),
    "mixin_attr_type": lambda: type(CountMixin.mcount).__module__ + "." + type(CountMixin.mcount).__qualname__,
    "mixin_cond": lambda: str(rx.cond(CountMixin.mcount == 5, rx.text("a"), rx.text("b")).render()),
}
for name, fn in cases.items():
    try:
        out = fn()
        print(f"== {name}: OK {str(out)[:300]}")
    except Exception as e:
        print(f"== {name}: {type(e).__module__}.{type(e).__qualname__}: {str(e)[:700]}")
