"""STATE-05: type(rx.State) is BaseStateMeta; a BaseStateMeta-derived metaclass constructs a working state;
every reflex_enterprise module imports (when installed)."""
import importlib, os, pkgutil, sys, traceback
import reflex as rx
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
from reflex_base.vars import BaseStateMeta
print("reflex", rx.__version__ if hasattr(rx, "__version__") else "?", "| type(rx.State) is BaseStateMeta:", type(rx.State) is BaseStateMeta, type(rx.State))

class MyMeta(BaseStateMeta):
    created = []
    def __new__(mcs, name, bases, ns, **kw):
        cls = super().__new__(mcs, name, bases, ns, **kw)
        mcs.created.append(name)
        return cls

class Plugged(rx.State, metaclass=MyMeta):
    x: int = 1
    @rx.event
    def inc(self):
        self.x += 1

class Child(Plugged):
    y: str = "a"

print("custom metaclass constructs:", MyMeta.created, type(Child) is MyMeta, Child.get_full_name())
s = Plugged(_reflex_internal_init=True) if "_reflex_internal_init" in Plugged.__init__.__code__.co_varnames else None
print("vars:", sorted(Plugged.vars.keys() if hasattr(Plugged, 'vars') else Plugged.__fields__.keys())[:6])
try:
    Plugged.x = 5
    print("class assignment accepted (unexpected)")
except TypeError as e:
    print("class assignment TypeError:", str(e)[:140])
try:
    import reflex_enterprise as rxe
    ok, bad = 0, []
    for m in pkgutil.walk_packages(rxe.__path__, "reflex_enterprise."):
        try:
            importlib.import_module(m.name); ok += 1
        except Exception as e:
            bad.append(f"{m.name}: {type(e).__name__}: {str(e)[:120]}")
    print(f"rxe modules imported ok={ok} failed={len(bad)}"); [print("  ", b) for b in bad]
except ImportError:
    print("reflex_enterprise not installed")
