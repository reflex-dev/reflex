"""H6: under Redis each substate key has its own TTL, refreshed only when that substate is written.
An actively used session loses the substates it only reads (e.g. auth) after token_expiration."""
import asyncio, h, reflex as rx
from h import *
class Auth(rx.State):
    user: str = ""
    @rx.event
    def login(self, u: str): self.user = u
class Counter(rx.State):
    n: int = 0
    seen_user: str = "?"
    @rx.event
    async def click(self):
        self.n += 1
        self.seen_user = (await self.get_state(Auth)).user
async def main():
    kw = {"token_expiration": 3} if h.KIND == "redis" else {}
    mgr = make_manager(**kw)
    if h.KIND != "redis": mgr.token_expiration = 3
    async with running(manager=mgr) as (app, ns):
        await fire(app, "tok", Auth.login("alice"))
        for i in range(12):          # the client stays active: one event every 0.5 s for 6 s
            await asyncio.sleep(0.5)
            await fire(app, "tok", Counter.click())
            root = await app.state_manager.get_state(rx.BaseStateToken(ident="tok", cls=Counter))
            c = await root.get_state(Counter)
            print(f"{h.KIND:6} t={0.5*(i+1):.1f}s clicks={c.n} Auth.user seen by handler={c.seen_user!r}")
        import os; os._exit(0)
asyncio.run(main())
