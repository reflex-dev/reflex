import os
import reflex as rx

_kw = {}
if os.environ.get("EVLOCK_TRANSPORT"):
    _kw["transport"] = os.environ["EVLOCK_TRANSPORT"]
config = rx.Config(app_name="evlock", show_built_with_reflex=False, **_kw)
