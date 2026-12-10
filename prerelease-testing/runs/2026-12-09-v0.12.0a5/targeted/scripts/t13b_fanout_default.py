"""H13: shared-state fan-out cost/lock pressure with N connected clients in one room."""
import asyncio, time, os, logging, h, reflex as rx
from h import *
N = int(os.environ.get("N", 200)); BURST = int(os.environ.get("BURST", 20))
class Room(rx.SharedState):
    msgs: list[str] = []
    @rx.event
    async def join(self): await self._link_to("global")
    @rx.event
    def say(self, m: str): self.msgs.append(m)
async def main():
    from reflex.istate.shared import UPDATE_OTHER_CLIENT_TASKS as T
    from reflex.istate.manager import StateManager
    mgr = StateManager.create()
    print("pool", type(mgr.redis.connection_pool).__name__, mgr.redis.connection_pool.max_connections)
    async with running(manager=mgr) as (app, ns):
        errs = []
        import reflex.istate.shared as sh
        orig = sh._log_update_client_errors
        for i in range(N):
            await fire(app, f"c{i}", Room.join())
        while T: await asyncio.sleep(0.05)
        ns.updates.clear()
        class H(logging.Handler):
            def emit(self, r): errs.append(r.getMessage()[:90])
        logging.getLogger("reflex.istate.shared").addHandler(H())
        t = time.perf_counter()
        await fire(app, "c0", Room.say("hi"))
        t1 = time.perf_counter() - t
        while T: await asyncio.sleep(0.01)
        print(f"{h.KIND}: N={N} one event: handler {t1*1000:.0f} ms, all clients updated after {1000*(time.perf_counter()-t):.0f} ms, updates={len(ns.updates)} errors={len(errs)}")
        ns.updates.clear(); t = time.perf_counter()
        res = await asyncio.gather(*[fire(app, f"c{i}", Room.say(f"m{i}")) for i in range(BURST)], return_exceptions=True)
        t1 = time.perf_counter() - t
        while T: await asyncio.sleep(0.01)
        ex = [type(r).__name__ for r in res if isinstance(r, Exception)]
        root = await app.state_manager.get_state(Room.shared_state_token("global"))
        print(f"{h.KIND}: burst of {BURST} events from {BURST} clients: handlers done {t1:.1f}s, fan-out drained {time.perf_counter()-t:.1f}s, handler errors={ex[:3]}({len(ex)}), fan-out errors={len(errs)} {errs[:1]}, msgs stored={len((await root.get_state(Room)).msgs)}/{BURST+1}")
        os._exit(0)
asyncio.run(main())
