"""Edge behavior of a3's threading.Thread.start replacement inside an EventContext (3.14t)."""
import os
import threading

import reflex as rx

assert os.environ.get("QA_VENV", "/qa/envs/") in rx.__file__, rx.__file__
import contextvars

from reflex_base.event.context import EventContext
from reflex_base.event.processor import EventProcessor
from reflex.istate.manager.memory import StateManagerMemory

p = EventProcessor(); p.configure(state_manager=StateManagerMemory())
U = contextvars.ContextVar("u", default=None)


def inside():
    U.set("x")
    out = {}
    t = threading.Thread(target=lambda: out.update(ev=EventContext._context_var.get(None) is not None, u=U.get()))
    t.start(); t.join()
    try:
        t.start()
        out["double_start"] = "no error"
    except RuntimeError as e:
        out["double_start"] = f"RuntimeError: {e}"

    class Sub(threading.Thread):
        def run(self):
            out["subclass_run"] = (EventContext._context_var.get(None) is not None, U.get())
    s = Sub(); s.start(); s.join()
    d = threading.Thread(target=lambda: None, daemon=True, name="qa-named"); d.start(); d.join()
    out["name_daemon"] = (d.name, d.daemon)
    errs = []
    old = threading.excepthook
    threading.excepthook = lambda a: errs.append(type(a.exc_value).__name__)
    e = threading.Thread(target=lambda: 1 / 0); e.start(); e.join()
    threading.excepthook = old
    out["excepthook"] = errs
    out["caller_still_has_ctx"] = EventContext._context_var.get(None) is not None
    return out


import asyncio


async def main():
    async with p:
        with EventContext.get() if False else p._root_context:
            print(inside())


asyncio.run(main())
