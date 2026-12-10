"""H3: SharedState._linked_from never forgets disconnected clients -> per-event fan-out grows forever."""
import asyncio, time, pickle, h, reflex as rx
from h import *
N = int(__import__("os").environ.get("N", 20000))
class Room(rx.SharedState):
    msgs: list[str] = []
    @rx.event
    async def join(self):
        await self._link_to("global")
    @rx.event
    def say(self, m: str):
        self.msgs.append(m)
calls = 0
async def main():
    global calls
    async with running() as (app, ns):
        async def gone(token):
            global calls; calls += 1
            return token == "live"
        ns._token_manager.is_token_connected = gone
        t=time.perf_counter()
        for i in range(N):
            await fire(app, f"visitor{i:032d}", Room.join())
        await fire(app, "live", Room.join())
        await asyncio.sleep(1)
        print(f"{N} joins took {time.perf_counter()-t:.1f}s; is_token_connected calls so far {calls}")
        from reflex.istate.shared import UPDATE_OTHER_CLIENT_TASKS
        while UPDATE_OTHER_CLIENT_TASKS: await asyncio.sleep(0.1)
        calls = 0
        t=time.perf_counter()
        await fire(app, "live", Room.say("hi"))
        t1=time.perf_counter()-t
        n_tasks = len(UPDATE_OTHER_CLIENT_TASKS)
        while UPDATE_OTHER_CLIENT_TASKS: await asyncio.sleep(0.01)
        print(f"{h.KIND}: ONE event by the only connected client -> fan-out tasks={n_tasks}, is_token_connected calls={calls}, handler {t1*1000:.0f} ms, total {1000*(time.perf_counter()-t):.0f} ms")
        root = await app.state_manager.get_state(Room.shared_state_token("global")) if hasattr(Room,"shared_state_token") else await app.state_manager.get_state(rx.BaseStateToken(ident="global", cls=Room))
        r = await root.get_state(Room)
        print("len(_linked_from) =", len(r._linked_from), "pickled shared state bytes =", len(r._serialize()))
        import os; os._exit(0)
asyncio.run(main())
