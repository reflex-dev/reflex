"""H14b: same as t14 but paced arrivals, and a shared-state room with >100 members."""
import asyncio, os, collections, logging, redis, h, reflex as rx
from h import *
class S(rx.State):
    n: int = 0
    @rx.event
    def inc(self): self.n += 1
class Room(rx.SharedState):
    msgs: list[str] = []
    @rx.event
    async def join(self): await self._link_to("global")
    @rx.event
    def say(self, m: str): self.msgs.append(m)
async def main():
    from reflex.istate.manager import StateManager
    from reflex.istate.shared import UPDATE_OTHER_CLIENT_TASKS as T
    mgr = StateManager.create()
    errs = []
    class H(logging.Handler):
        def emit(self, r): errs.append(r.getMessage()[:80])
    logging.getLogger("reflex.istate.shared").addHandler(H())
    async with running(manager=mgr) as (app, ns):
        for rate in (500, 2000, 5000):
            async def one(i):
                await asyncio.sleep(i / rate)
                return await fire(app, f"client{rate}_{i}", S.inc())
            res = await asyncio.gather(*[one(i) for i in range(1000)], return_exceptions=True)
            print(f"redis-py {redis.__version__}: 1000 first events from 1000 clients arriving at {rate}/s:", dict(collections.Counter(type(r).__name__ if isinstance(r, BaseException) else "ok" for r in res)))
        for n in (90, 150):
            for i in range(n):
                await fire(app, f"m{n}_{i}", Room.join())
                while T: await asyncio.sleep(0.005)
            errs.clear(); ns.updates.clear()
            await fire(app, f"m{n}_0", Room.say("hello"))
            while T: await asyncio.sleep(0.01)
            got = len({t for t, u in ns.updates})
            print(f"room with {n} members (+earlier ones), one message: clients that received the update={got}, fan-out failures={len(errs)} {errs[:1]}")
        os._exit(0)
asyncio.run(main())
