"""H2: two SharedState classes linked to two tokens in opposite order by two clients -> ABBA deadlock."""
import asyncio, h, reflex as rx
from h import *
class A(rx.SharedState):
    a: int = 0
    @rx.event
    async def link(self, tok: str):
        await self._link_to(tok)
class B(rx.SharedState):
    b: int = 0
    @rx.event
    async def link(self, tok: str):
        await self._link_to(tok)
class Slow(rx.State):
    @rx.event
    async def touch(self):
        a = await self.get_state(A); b = await self.get_state(B)
        await asyncio.sleep(0.05)
        a.a += 1; b.b += 1
async def main():
    async with running() as (app, ns):
        # client1: A->X then B->Y ; client2: B->X then A->Y  (lock order X,Y vs ... insertion order)
        await fire(app, "c1", A.link("X")); await fire(app, "c1", B.link("Y"))
        await fire(app, "c2", A.link("Y")); await fire(app, "c2", B.link("X"))
        print("linked")
        async def loop(tok):
            for i in range(30):
                await fire(app, tok, Slow.touch())
        try:
            await asyncio.wait_for(asyncio.gather(loop("c1"), loop("c2")), 40)
            print(h.KIND, "OK no deadlock")
        except (asyncio.TimeoutError, TimeoutError):
            print(h.KIND, "DEADLOCK/timeout")
        except Exception as e:
            print(h.KIND, "EXC", type(e).__name__, str(e)[:300])
        import os; os._exit(0)
asyncio.run(main())
