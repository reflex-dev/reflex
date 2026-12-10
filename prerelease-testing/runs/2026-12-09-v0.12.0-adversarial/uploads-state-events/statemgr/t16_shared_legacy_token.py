"""H16: pre-0.12 way of modifying a shared state from server code silently writes to an orphan state."""
import asyncio, warnings, h, reflex as rx
from h import *
from reflex_base.session import SessionToken
from reflex_base.event.context import EventContext
class Room(rx.SharedState):
    x: int = 0
    @rx.event
    async def link(self, tok: str): await self._link_to(tok)
async def main():
    async with running() as (app, ns):
        await fire(app, "c1", Room.link("lobby"))
        ns.updates.clear()
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            async with app.modify_state(rx.BaseStateToken(ident="lobby", cls=Room), session_token=SessionToken.SYSTEM) as root:
                (await root.get_state(Room)).x = 42          # how 0.11 apps push to a room
        await asyncio.sleep(0.2)
        shared = await app.state_manager.get_state(Room.shared_state_token("lobby"))
        print("0.11-style token: error=None warnings=%d, shared lobby x=%d, updates sent to c1=%d" % (len(w), (await shared.get_state(Room)).x, sum(1 for t,u in ns.updates if t=="c1")))
        async with app.modify_state(Room.shared_state_token("lobby"), session_token=SessionToken.SYSTEM) as root:
            (await root.get_state(Room)).x = 43
        await asyncio.sleep(0.2)
        print("shared_state_token: shared lobby x=%d, updates sent to c1=%d" % ((await shared.get_state(Room)).x if h.KIND!="redis" else -1, sum(1 for t,u in ns.updates if t=="c1")))
        for mode_tok in ("reflex-shared/lobby",):
            try:
                EventContext.get().fork(token=mode_tok, session_token=None); print("fork as client token: ALLOWED")
            except Exception as e: print("fork as client token:", type(e).__name__, e)
        import os; os._exit(0)
asyncio.run(main())
