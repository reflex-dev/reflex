"""Does a runtime State.add_var (also routed through _update_substate_vars) crash once rxe's HTTPCookie patch is installed?

usage: <venv>/bin/python -I addvar_probe.py <venv-name>   (1210/F-001; prints "add_var OK|FAIL" and "setup_dynamic_args OK|FAIL")
"""
import os, sys
import reflex as rx
assert f"/envs/{sys.argv[1]}/" in rx.__file__, rx.__file__
from reflex_enterprise.plugins.auth import AuthPlugin
import reflex_enterprise as rxe
AuthPlugin()  # instantiating registers the OIDC states (HTTPCookie descriptors)
from reflex_enterprise.auth.oidc.state import GenericOIDCAuthState  # noqa: F401
class S(rx.State):
    x: int = 0
try:
    S.add_var("y", int, 0)
    print("add_var OK")
except Exception as e:
    print("add_var FAIL", type(e).__name__, str(e)[:160])
try:
    S.setup_dynamic_args({"pid": "pid"}) if hasattr(S, "setup_dynamic_args") else None
    rx.State.setup_dynamic_args({"pid": "pid"})
    print("setup_dynamic_args OK")
except Exception as e:
    print("setup_dynamic_args FAIL", type(e).__name__, str(e)[:160])
