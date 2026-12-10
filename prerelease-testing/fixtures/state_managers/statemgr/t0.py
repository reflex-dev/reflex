import asyncio, h, reflex as rx
from h import *
class S(rx.State):
    n: int = 0
    @rx.event
    def inc(self): self.n += 1
    @rx.event(background=True)
    async def bg(self):
        await asyncio.sleep(0.1)
        async with self:
            self.n += 10
async def main():
    async with running() as (app, ns):
        await fire(app, "tok1", S.inc())
        await fire(app, "tok1", S.bg())
        await asyncio.sleep(0.5)
        root = await app.state_manager.get_state(rx.BaseStateToken(ident="tok1", cls=S))
        print(h.KIND, (await root.get_state(S)).n, len(ns.updates))
asyncio.run(main())
