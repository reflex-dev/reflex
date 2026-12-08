"""VERIFIER: names of reflex.istate.proxy, split into defined-there vs re-exported. usage: vproxy_names.py <venv-substr>"""
import inspect, sys
import reflex
assert sys.argv[1] in reflex.__file__, reflex.__file__
import reflex.istate.proxy as px
print("module file:", px.__file__.split("site-packages/")[-1], "| __all__:", getattr(px, "__all__", None))
own, other = [], []
for n in sorted(dir(px)):
    if n.startswith("__"):
        continue
    o = getattr(px, n)
    mod = getattr(o, "__module__", None) if (inspect.isclass(o) or inspect.isfunction(o)) else None
    (own if mod == px.__name__ else other).append(f"{n}({mod})" if mod else n)
print("defined here:", own)
print("other names:", other)
for n in ("StateProxy", "ReadOnlyStateProxy", "ImmutableMutableProxy", "MutableProxy", "ImmutableStateError"):
    for mod in ("reflex.istate.proxy", "reflex.state", "reflex", "reflex_base.state.proxy", "reflex.istate"):
        try:
            m = __import__(mod, fromlist=[n])
            if hasattr(m, n):
                print(f"  {n} importable from {mod}")
        except Exception as e:
            print(f"  {mod}: {type(e).__name__} {e}")
try:
    from reflex.istate.proxy import StateProxy  # noqa
    print("isinstance check reachable")
except ImportError as e:
    print("from reflex.istate.proxy import StateProxy ->", type(e).__name__, e)
