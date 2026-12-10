"""Shared state link/unlink round trip, direct shared token access, weird tokens."""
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
    seen: int = -1
    @rx.event
    async def peek(self):
        self.seen = (await self.get_state(Room)).x
async def x(app, ident):
    root = await app.state_manager.get_state(rx.BaseStateToken(ident=ident, cls=Room))
    return (await root.get_state(Room)).x
async def main():
    async with running() as (app, ns):
        async def step(label, tok, spec):
            try:
                await asyncio.wait_for(fire(app, tok, spec), 15); r = "ok"
            except Exception as e:
                r = f"RAISED {type(e).__name__}: {str(e)[:140]}"
            await asyncio.sleep(0.15)
            sid = Room.shared_state_token("R").ident if hasattr(Room, "shared_state_token") else "R"
            print(f"{h.KIND:6} {label:28} {r:4} private(c1)={await x(app,'c1')} private(c2)={await x(app,'c2')} shared(R)={await x(app, sid)}")
        await step("c1 setx(5) private", "c1", Room.setx(5))
        await step("c1 link R", "c1", Room.link("R"))
        await step("c1 setx(7) (linked)", "c1", Room.setx(7))
        await step("c2 link R", "c2", Room.link("R"))
        await step("c2 inc (linked)", "c2", Room.inc())
        await step("c1 peek via other state", "c1", Plain.peek())
        root = await app.state_manager.get_state(rx.BaseStateToken(ident="c1", cls=Plain)); print("   c1 Plain.seen =", (await root.get_state(Plain)).seen)
        await step("c1 unlink", "c1", Room.unlink())
        await step("c1 inc (private again)", "c1", Room.inc())
        await step("c2 inc (still linked)", "c2", Room.inc())
        await step("c1 link R again", "c1", Room.link("R"))
        await step("c1 inc (linked)", "c1", Room.inc())
        await step("c1 link R2 (switch)", "c1", Room.link("R2"))
        await step("c1 inc (R2)", "c1", Room.inc())
        await step("c2 inc (R)", "c2", Room.inc())
        import os; os._exit(0)
asyncio.run(main())
