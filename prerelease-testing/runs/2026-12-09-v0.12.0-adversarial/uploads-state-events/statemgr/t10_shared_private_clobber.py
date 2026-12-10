"""H10: a background task that fetches a linked SharedState outside the lock and enters `async with self`
overwrites the client's PRIVATE copy with the shared one (memory/disk), which then breaks unlink/relink."""
import asyncio, h, reflex as rx
from h import *
class Room(rx.SharedState):
    x: int = 0
    @rx.event
    def setx(self, v: int): self.x = v
    @rx.event
    def inc(self): self.x += 1
    @rx.event
    async def link(self, tok: str):
        await self._link_to(tok)
    @rx.event
    async def unlink(self):
        return await self._unlink()
class Plain(rx.State):
    @rx.event(background=True)
    async def bg(self):
        room = await self.get_state(Room)     # read outside the lock, as the docs allow
        _ = room.x
        async with self:
            pass
async def priv(app, ident):
    root = await app.state_manager.get_state(rx.BaseStateToken(ident=ident, cls=Room))
    r = await root.get_state(Room)
    return f"x={r.x} _linked_to={r._linked_to!r} _linked_from={sorted(r._linked_from)}"
async def main():
    async with running() as (app, ns):
        async def step(label, tok, spec):
            try:
                await asyncio.wait_for(fire(app, tok, spec), 15); r = "ok"
            except Exception as e:
                r = f"RAISED {type(e).__name__}: {str(e)[:170]}"
            await asyncio.sleep(0.2)
            print(f"{h.KIND:6} {label:26} {r:3} | c1 private: {await priv(app,'c1')} | shared R: {await priv(app, Room.shared_state_token('R').ident)}")
        await step("c1 setx(5) private", "c1", Room.setx(5))
        await step("c1 link R", "c1", Room.link("R"))
        await step("c2 link R", "c2", Room.link("R"))
        await step("c2 setx(99) in R", "c2", Room.setx(99))
        await step("c1 Plain.bg", "c1", Plain.bg())
        await step("c1 unlink", "c1", Room.unlink())
        await step("c1 link R again", "c1", Room.link("R"))
        await step("c1 inc (should hit R)", "c1", Room.inc())
        # true concurrency check
        fs = [fire(app, t, Room.inc()) for _ in range(20) for t in ("c1","c2")]
        await asyncio.gather(*fs)
        await step("40 concurrent inc + 1", "c2", Room.inc())
        import os; os._exit(0)
asyncio.run(main())
