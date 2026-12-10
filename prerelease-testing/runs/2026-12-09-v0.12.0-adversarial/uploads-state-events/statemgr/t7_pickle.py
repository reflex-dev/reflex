"""H7: unpicklable backend var: how is it reported, and what is lost, per manager."""
import asyncio, threading, logging, os, h, reflex as rx
from typing import Any
from h import *
logging.basicConfig(level=logging.WARNING, format="   LOG %(name)s %(levelname)s: %(message).220s")
class S(rx.State):
    n: int = 0
    _res: Any = None
    @rx.event
    def inc(self): self.n += 1
    @rx.event
    def open(self):
        self.n += 100
        self._res = threading.Lock()   # e.g. a client / connection / generator
async def main():
    os.environ["REFLEX_STATE_MANAGER_DISK_DEBOUNCE"] = os.environ.get("DEB", "2s")
    mgr = make_manager()
    async with running(manager=mgr) as (app, ns):
        await fire(app, "tok", S.inc())
        try:
            await fire(app, "tok", S.open()); print(f"{h.KIND:6} open(): no error raised to the event")
        except Exception as e:
            print(f"{h.KIND:6} open(): raised {type(e).__name__}: {str(e)[:150]}")
        await fire(app, "tok", S.inc()) if h.KIND!="redis" else None
        print(f"{h.KIND:6} deltas to client:", [list(v.values()) for t,u in ns.updates for k,v in (u.delta or {}).items() if k.endswith("s")][-3:])
        await asyncio.sleep(3)
        # simulate restart: fresh manager reading the same store
        mgr2 = make_manager()
        root = await mgr2.get_state(rx.BaseStateToken(ident="tok", cls=S))
        print(f"{h.KIND:6} after restart n =", (await root.get_state(S)).n)
        os._exit(0)
asyncio.run(main())
