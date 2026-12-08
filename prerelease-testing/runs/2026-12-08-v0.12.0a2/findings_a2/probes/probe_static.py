import reflex as rx, warnings, sys
assert "/envs/" in rx.__file__, rx.__file__
print("reflex", rx.__file__.split("/envs/")[1].split("/")[0])
# 1 mixin sample verbatim
try:
    class Pageable(rx.State, mixin=True):
        page: int = 0
    class Searchable(rx.State, mixin=True):
        page: int = 1  # Conflicts with Pageable.page.
    class TableState(Pageable, Searchable, rx.State):
        ...
    print("MIXIN: no error")
except Exception as e:
    print("MIXIN:", type(e).__module__, type(e).__name__, "|", e)
# 1b mixin w/o default typed
try:
    class P2(rx.State, mixin=True):
        page: int = 0
    class S2(rx.State, mixin=True):
        page: int
    class T2(P2, S2, rx.State):
        pass
    print("MIXIN-nodefault: ok, default =", T2.get_fields()["page"].default if hasattr(T2,'get_fields') else T2.__fields__)
except Exception as e:
    print("MIXIN-nodefault:", type(e).__name__, e)
# 2 BaseVarShadowsInheritedVarError
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter("always")
    try:
        from reflex_base.utils.exceptions import BaseVarShadowsInheritedVarError
        print("BVSIVE import ok; warnings:", [str(x.message)[:200] for x in w])
    except Exception as e:
        print("BVSIVE:", type(e).__name__, e)
# 3 removed proxies / old paths
for mod, name in [("reflex.istate.proxy","StateProxy"),("reflex.istate.proxy","ReadOnlyStateProxy"),("reflex.istate.proxy","ImmutableMutableProxy"),("reflex.istate.proxy","MutableProxy"),("reflex.istate.delta","Delta"),("reflex.istate.manager.token","BaseStateToken")]:
    try:
        m = __import__(mod, fromlist=[name]); getattr(m, name); print("IMPORT ok", mod, name)
    except Exception as e:
        print("IMPORT", mod, name, "->", type(e).__name__, str(e)[:200])
# 4 SessionToken path, BaseStateToken
from reflex_base.session import SessionToken
print("SessionToken.SYSTEM", SessionToken.SYSTEM is not None, "rx.BaseStateToken", hasattr(rx, "BaseStateToken"), "rx.get_state", hasattr(rx, "get_state"))
try:
    from reflex_base.utils.exceptions import SessionAuthorizationError; print("SessionAuthorizationError in reflex_base.utils.exceptions")
except Exception as e: print("SAE import", e)
print("UploadPlugin", hasattr(rx.plugins, "UploadPlugin"), "FormData", hasattr(rx.form, "FormData"))
