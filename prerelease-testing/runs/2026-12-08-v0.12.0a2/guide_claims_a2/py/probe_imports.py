"""StateProxy imports, other reflex.istate.proxy names, page image constants. Run with -I from a neutral dir."""
import importlib, sys
import reflex
print("reflex", reflex.__version__ if hasattr(reflex, "__version__") else "?", reflex.__file__)
for name in ("StateProxy", "ReadOnlyStateProxy", "ImmutableMutableProxy"):
    try:
        exec(f"from reflex.istate.proxy import {name}")
        print(f"from reflex.istate.proxy import {name}: OK")
    except Exception as e:
        print(f"from reflex.istate.proxy import {name}: {type(e).__name__}: {e}")
OLD = ['ImmutableMutableProxy', 'MutableProxy', 'ReadOnlyStateProxy', 'StateProxy']
import reflex.istate.proxy as px
print("proxy module public names:", sorted(n for n in dir(px) if not n.startswith("_") and n[0].isupper()))
for alt in ("reflex.state", "reflex_base.state.proxy", "reflex"):
    m = importlib.import_module(alt)
    print(alt, "has StateProxy:", hasattr(m, "StateProxy"))
from reflex_base import constants as c
print("DefaultPage.IMAGE =", repr(getattr(c.DefaultPage, "IMAGE", "<missing>")))
print("Page404.IMAGE =", repr(getattr(c.Page404, "IMAGE", "<missing>")) if hasattr(c, "Page404") else "no Page404")
import reflex.constants as rc
print("reflex.constants.DefaultPage.IMAGE =", repr(getattr(rc.DefaultPage, "IMAGE", "<missing>")), "| Page404.IMAGE =", repr(getattr(rc.Page404, "IMAGE", "<missing>")))
