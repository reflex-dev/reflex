"""Old (0.11-era) import paths and removed proxy classes: what does a user get?"""
import importlib
import os
import sys
import traceback

import reflex

EXPECT = os.environ["EXPECT_VENV"]
assert f"/envs/{EXPECT}/" in reflex.__file__, reflex.__file__
print("reflex", reflex.__version__ if hasattr(reflex, "__version__") else "?", reflex.__file__)


def tryit(label, code):
    try:
        ns = {}
        exec(code, ns)
        print(f"OK   {label}: {ns.get('out', '')}")
    except BaseException as e:  # noqa: BLE001
        print(f"EXC  {label}: {type(e).__module__}.{type(e).__name__}: {e}")


for mod in [
    "reflex.istate.proxy",
    "reflex.istate.delta",
    "reflex.istate.manager.token",
    "reflex.istate.manager",
    "reflex.istate.manager.disk",
    "reflex.istate.manager.redis",
    "reflex.istate.manager.memory",
    "reflex.istate.data",
    "reflex.istate.shared",
    "reflex_base.state",
]:
    tryit(f"import {mod}", f"import importlib; m = importlib.import_module({mod!r}); out = m.__name__ + ' file=' + str(getattr(m,'__file__',None)).split('site-packages/')[-1]")

for name in ["StateProxy", "ReadOnlyStateProxy", "ImmutableMutableProxy", "MutableProxy", "ImmutableStateError"]:
    tryit(f"from reflex.istate.proxy import {name}", f"from reflex.istate.proxy import {name}; out = repr({name})")
tryit("rx.istate.proxy.StateProxy attr", "import reflex as rx; out = repr(rx.istate.proxy.StateProxy)")
tryit("from reflex.state import StateProxy", "from reflex.state import StateProxy; out = repr(StateProxy)")
tryit("from reflex.utils.exceptions import ImmutableStateError", "from reflex.utils.exceptions import ImmutableStateError; out = ImmutableStateError.__module__")
tryit("from reflex.istate.delta import Delta", "from reflex.istate.delta import Delta; out = repr(Delta)")
tryit("from reflex.istate.manager.token import BaseStateToken", "from reflex.istate.manager.token import BaseStateToken; out = repr(BaseStateToken)")
tryit("from reflex.istate.manager.token import *", "from reflex.istate.manager import token as t; out = sorted(n for n in dir(t) if not n.startswith('_'))")
tryit("from reflex.istate.proxy import *", "import reflex.istate.proxy as t; out = sorted(n for n in dir(t) if not n.startswith('_'))")
tryit("from reflex.istate.delta import *", "import reflex.istate.delta as t; out = sorted(n for n in dir(t) if not n.startswith('_'))")
tryit("rx.get_state", "import reflex as rx; out = repr(rx.get_state)")
tryit("reflex.state.StateManager", "from reflex.state import StateManager; out = repr(StateManager)")
tryit("reflex.istate.manager.StateManager", "from reflex.istate.manager import StateManager, StateManagerMemory, StateManagerDisk, StateManagerRedis; out = 'ok'")
tryit("reflex.utils.exceptions.MixinVarNameConflictError", "from reflex.utils.exceptions import MixinVarNameConflictError; out = MixinVarNameConflictError.__mro__")
