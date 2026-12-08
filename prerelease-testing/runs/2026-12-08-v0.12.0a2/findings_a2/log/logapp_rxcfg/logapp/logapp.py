"""Logging probe (#8115/#8117/#8160): user handlers on `myapp` and on `reflex`, root basicConfig, records with extras.

env: EXPECT_VENV (venv guard), LOGAPP_OUT (dir for the user's log files), LOGAPP_RH_LEVEL (NOTSET|DEBUG|INFO: level of
the user's FileHandler on the `reflex` logger).
"""

import logging
import os

import reflex as rx

EXPECT = os.environ.get("EXPECT_VENV")
if EXPECT:
    assert f"/envs/{EXPECT}/" in rx.__file__, rx.__file__

OUT = os.environ.get("LOGAPP_OUT", ".")
FMT = logging.Formatter("%(process)d %(name)s %(levelname)s %(message)s")

# A typical user setup: root basicConfig to a file, an app logger with its own handler.
logging.basicConfig(filename=os.path.join(OUT, "root.log"), level=logging.DEBUG, format="%(process)d %(name)s %(levelname)s %(message)s")
myapp = logging.getLogger("myapp")
myapp.setLevel(logging.DEBUG)
if not any(getattr(h, "_qa", False) for h in myapp.handlers):
    h = logging.FileHandler(os.path.join(OUT, "myapp.log"))
    h.setFormatter(FMT)
    h._qa = True
    myapp.addHandler(h)

# The user's own handler on the reflex logger.
rlog = logging.getLogger("reflex")
if not any(getattr(h, "_qa", False) for h in rlog.handlers):
    rh = logging.FileHandler(os.path.join(OUT, "user_reflex.log"))
    rh.setFormatter(FMT)
    rh.setLevel(getattr(logging, os.environ.get("LOGAPP_RH_LEVEL", "NOTSET")))
    rh._qa = True
    rlog.addHandler(rh)

plug = logging.getLogger("reflex.userplugin")
myapp.info("MYAPP-IMPORT pid=%s reflex_level=%s", os.getpid(), logging.getLevelName(rlog.level))


class Obj:
    def __repr__(self):
        return "<Obj not-json>"


class S(rx.State):
    n: int = 0
    lvl: str = ""

    @rx.event
    def emit(self):
        self.n += 1
        extra = {"order_id": 42}
        for name in ("debug", "info", "warning", "error"):
            getattr(myapp, name)(f"MYAPP-{name.upper()} n={self.n}", extra=extra)
        spoof = {"order_id": 42, "obj": Obj(), "level": "spoof", "logger": "spoof", "timestamp": "spoof", "pid": "spoof"}
        for name in ("debug", "info", "warning", "error"):
            getattr(plug, name)(f"RXPLUG-{name.upper()} n={self.n}", extra=spoof)
        self.lvl = f"reflex={logging.getLevelName(rlog.level)} eff={logging.getLevelName(rlog.getEffectiveLevel())} handlers={[(type(h).__name__, logging.getLevelName(h.level)) for h in rlog.handlers]} propagate={rlog.propagate}"


def index():
    return rx.vstack(
        rx.button("emit", id="emit", on_click=S.emit),
        rx.text(S.n, id="n"),
        rx.text(S.lvl, id="lvl"),
    )


app = rx.App()
app.add_page(index)
