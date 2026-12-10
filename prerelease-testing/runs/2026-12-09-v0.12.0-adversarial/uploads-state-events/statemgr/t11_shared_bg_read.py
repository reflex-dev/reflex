"""H11: background task reading a linked SharedState outside `async with self`."""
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
    read_outside: int = -1
    read_inside: int = -1
    @rx.event(background=True)
    async def bg(self):
        room = await self.get_state(Room)     # outside the lock
        v = room.x
        async with self:
            self.read_outside = v
            self.read_inside = (await self.get_state(Room)).x
SID = Room.shared_state_token("R").ident if hasattr(Room, "shared_state_token") else "R"
async def show(app, ident):
    root = await app.state_manager.get_state(rx.BaseStateToken(ident=ident, cls=Room))
    r = await root.get_state(Room); p = await root.get_state(Plain)
    return f"Room.x={r.x} _linked_to={r._linked_to!r} read_outside={p.read_outside} read_inside={p.read_inside}"
async def main():
    async with running() as (app, ns):
        async def step(label, tok, spec):
            try:
                await asyncio.wait_for(fire(app, tok, spec), 15); r = "ok"
            except Exception as e:
                r = f"RAISED {type(e).__name__}: {str(e)[:120]}"
            await asyncio.sleep(0.2)
            print(f"{h.KIND:6} {label:22} {r} | c1 private tree: {await show(app,'c1')} | shared R x={(await show(app, SID)).split()[0]}")
        await step("c1 setx(5) private", "c1", Room.setx(5))
        await step("c1 link R", "c1", Room.link("R"))
        await step("c1 setx(99) in R", "c1", Room.setx(99))
        await step("c1 Plain.bg", "c1", Plain.bg())
        await step("c1 inc (linked)", "c1", Room.inc())
        await step("c1 unlink", "c1", Room.unlink())
        await step("c1 inc (private)", "c1", Room.inc())
        import os; os._exit(0)
asyncio.run(main())
