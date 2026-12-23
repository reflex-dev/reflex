"""What a user WITHOUT the `ui` extra sees. Simulated by blocking the import."""
import sys
sys.modules["reflex_components_ui"] = None  # same as "not installed" for the import system
import inspect
import reflex as rx

def t(name, fn):
    try:
        r = fn()
        print(f"OK   {name}: {str(r)[:80]}")
    except BaseException as e:  # noqa: BLE001
        print(f"ERR  {name}: {type(e).__name__}: {str(e)[:160]}")

t("'ui' in dir(rx)", lambda: "ui" in dir(rx))
t("'ui' in rx.__all__", lambda: "ui" in rx.__all__)
t("hasattr(rx, 'ui')", lambda: hasattr(rx, "ui"))
t("getattr(rx, 'ui', None)", lambda: getattr(rx, "ui", None))
t("inspect.getmembers(rx)", lambda: len(inspect.getmembers(rx)))
t("from reflex import *", lambda: exec("from reflex import *", {}))
t("hasattr(rx.plugins, 'UIPlugin')", lambda: hasattr(rx.plugins, "UIPlugin"))
t("from reflex.plugins import *", lambda: exec("from reflex.plugins import *", {}))
