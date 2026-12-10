import asyncio, concurrent.futures, threading, h, reflex as rx
from h import *
class S(rx.State):
    n: int = 0
    def _load(self): self.n += 1
    @rx.event
    async def via_rx(self): await rx.run_in_thread(self._load)
    @rx.event
    async def via_to_thread(self): await asyncio.to_thread(self._load)
    @rx.event
    async def via_pool(self):
        with concurrent.futures.ThreadPoolExecutor() as ex:
            await asyncio.wrap_future(ex.submit(self._load))
    @rx.event
    async def via_thread(self):
        t = threading.Thread(target=self._load); t.start(); await asyncio.to_thread(t.join)
async def main():
    async with running() as (app, ns):
        for name in ["via_rx", "via_to_thread", "via_rx", "via_pool", "via_thread"]:
            try:
                await asyncio.wait_for(fire(app, "tok", getattr(S, name)()), 15); r = "ok"
            except Exception as e:
                r = f"RAISED {type(e).__name__}"
            root = await app.state_manager.get_state(rx.BaseStateToken(ident="tok", cls=S))
            print(f"RESULT {name:14} {r} | n={(await root.get_state(S)).n}")
        import os; os._exit(0)
asyncio.run(main())
