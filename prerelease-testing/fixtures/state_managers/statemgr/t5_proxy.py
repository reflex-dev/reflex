"""Mutable values captured outside `async with self` and mutated inside, in a background task."""
import asyncio, h, reflex as rx
from h import *
class Other(rx.State):
    items: list[int] = []
class S(rx.State):
    items: list[int] = []
    d: dict[str, list[int]] = {}
    @rx.event(background=True)
    async def own_outside(self):
        items = self.items            # captured before taking the lock
        async with self:
            items.append(1)
    @rx.event(background=True)
    async def own_first_block(self):
        async with self:
            items = self.items
            items.append(1)
        await asyncio.sleep(0.01)
        async with self:
            items.append(2)           # captured in an earlier block
    @rx.event(background=True)
    async def other_outside(self):
        other = await self.get_state(Other)
        items = other.items
        async with self:
            items.append(1)
    @rx.event(background=True)
    async def other_first_block(self):
        async with self:
            other = await self.get_state(Other)
            items = other.items
            items.append(1)
        await asyncio.sleep(0.01)
        async with self:
            items.append(2)
async def main():
    async with running() as (app, ns):
        for name in ["own_outside", "own_first_block", "other_outside", "other_first_block"]:
            tok = "tok" + name
            ns.updates.clear()
            try:
                await asyncio.wait_for(fire(app, tok, getattr(S, name)()), 20); res = "no error"
            except Exception as e:
                res = f"raised {type(e).__name__}: {str(e)[:110]}"
            await asyncio.sleep(0.2)
            root = await app.state_manager.get_state(rx.BaseStateToken(ident=tok, cls=Other))
            s = await root.get_state(S); o = await root.get_state(Other)
            sent = [dict(u.delta) for t, u in ns.updates if u.delta and any("items" in k for v in u.delta.values() for k in v)]
            sent = [{k2: v2 for v in d.values() for k2, v2 in v.items() if "items" in k2} for d in sent]
            print(f"{h.KIND:6} {name:18}: {res}; stored S.items={list(s.items)} Other.items={list(o.items)}; deltas sent to client={sent}")
        import os; os._exit(0)
asyncio.run(main())
