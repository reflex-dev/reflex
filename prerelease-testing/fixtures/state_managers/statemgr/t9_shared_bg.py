"""Background tasks on linked shared states."""
import asyncio, h, reflex as rx
from h import *
class Room(rx.SharedState):
    x: int = 0
    @rx.event
    async def link(self, tok: str):
        await self._link_to(tok)
    @rx.event
    def inc(self): self.x += 1
    @rx.event(background=True)
    async def bg_inc(self):
        for _ in range(3):
            await asyncio.sleep(0.02)
            async with self:
                self.x += 1
class Plain(rx.State):
    seen: list[int] = []
    @rx.event(background=True)
    async def bg_other(self):
        async with self:
            room = await self.get_state(Room)
            room.x += 10
            self.seen.append(room.x)
        await asyncio.sleep(0.02)
        room = await self.get_state(Room)
        async with self:
            self.seen.append(room.x)
            room.x += 10
async def x(app, ident):
    root = await app.state_manager.get_state(rx.BaseStateToken(ident=ident, cls=Room))
    return (await root.get_state(Room)).x
async def main():
    async with running() as (app, ns):
        async def step(label, tok, spec):
            try:
                await asyncio.wait_for(fire(app, tok, spec), 15); r = "ok"
            except Exception as e:
                r = f"RAISED {type(e).__name__}: {str(e)[:170]}"
            await asyncio.sleep(0.2)
            sid = Room.shared_state_token("R").ident if hasattr(Room, "shared_state_token") else "R"
            root = await app.state_manager.get_state(rx.BaseStateToken(ident=tok, cls=Plain))
            print(f"{h.KIND:6} {label:30} {r:4} private(c1)={await x(app,'c1')} private(c2)={await x(app,'c2')} shared(R)={await x(app, sid)} seen={list((await root.get_state(Plain)).seen)}")
        await step("c1 link R", "c1", Room.link("R"))
        await step("c2 link R", "c2", Room.link("R"))
        await step("c1 bg_inc x3 (expect R=3)", "c1", Room.bg_inc())
        await step("c2 bg_inc x3 (expect R=6)", "c2", Room.bg_inc())
        await step("c1 Plain.bg_other (R=26)", "c1", Plain.bg_other())
        # one coroutine per event: `[...]*3` would repeat the same coroutine objects, and gather runs each only once
        fs = [fire(app, t, Room.bg_inc()) for _ in range(3) for t in ("c1","c2")] + [fire(app, t, Room.inc()) for _ in range(10) for t in ("c1","c2")]
        try:
            await asyncio.wait_for(asyncio.gather(*fs), 30)
        except Exception as e: print("   concurrent raised", type(e).__name__, str(e)[:200])
        await step("6 bg x3 + 20 inc + 1 (R=16+39=55)", "c1", Room.inc())
        import os; os._exit(0)
asyncio.run(main())
