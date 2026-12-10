"""Background-task scenarios across managers."""
import asyncio, h, reflex as rx, traceback
from h import *
class Other(rx.State):
    x: int = 0
    items: list[int] = []
class S(rx.State):
    n: int = 0
    log: list[str] = []
    @rx.event
    def inc(self): self.n += 1
    @rx.event(background=True)
    async def a_fetch_outside(self):
        other = await self.get_state(Other)
        async with self:
            other.x += 1
    @rx.event(background=True)
    async def b_fetch_inside_reuse(self):
        async with self:
            other = await self.get_state(Other)
            other.x += 1
        await asyncio.sleep(0.01)
        async with self:
            other.x += 1
    @rx.event(background=True)
    async def c_proxy_outside(self):
        other = await self.get_state(Other)
        items = other.items
        async with self:
            items.append(1)
    @rx.event(background=True)
    async def d_many(self):
        for _ in range(20):
            async with self:
                v = self.n
                await asyncio.sleep(0)
                self.n = v + 1
    @rx.event(background=True)
    async def f_gather(self):
        async def w():
            for _ in range(10):
                async with self:
                    v = self.n; await asyncio.sleep(0.001); self.n = v + 1
        await asyncio.gather(w(), w(), w())
async def val(app, tok):
    root = await app.state_manager.get_state(rx.BaseStateToken(ident=tok, cls=Other))
    s = await root.get_state(S); o = await root.get_state(Other)
    return s.n, o.x, list(o.items)
async def main():
    async with running() as (app, ns):
        errs = []
        async def run(name, coro_fn, tok):
            errs.clear()
            try:
                await asyncio.wait_for(coro_fn(app, tok), 40)
                await asyncio.sleep(0.3)
                print(f"{h.KIND:6} {name}: -> {await val(app, tok)}")
            except Exception as e:
                print(f"{h.KIND:6} {name}: EXC {type(e).__name__}: {str(e)[:260]}")
        for name in ["a_fetch_outside", "b_fetch_inside_reuse", "c_proxy_outside"]:
            async def go(app, tok, name=name):
                await fire(app, tok, S.inc())
                await fire(app, tok, getattr(S, name)())
            await run(name, go, "tok"+name)
        async def conc(app, tok):
            fs = [fire(app, tok, S.d_many()) for _ in range(5)] + [fire(app, tok, S.inc()) for _ in range(50)]
            await asyncio.gather(*fs)
        await run("d: 5 bg x20 + 50 inc (expect n=150)", conc, "tokd")
        async def g(app, tok):
            await fire(app, tok, S.f_gather())
        await run("f: gather 3x10 in one bg (expect n=30)", g, "tokf")
        import os; os._exit(0)
asyncio.run(main())
