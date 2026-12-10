"""H12: disk manager purges the file of a substate that an ACTIVE token only reads; a restart then
restores a partial tree (some substates reset, others kept)."""
import asyncio, os, h, reflex as rx
from h import *
class Auth(rx.State):
    user: str = ""
    @rx.event
    def login(self, u: str): self.user = u
class Counter(rx.State):
    n: int = 0
    @rx.event
    def click(self): self.n += 1
async def main():
    os.environ["REFLEX_STATE_MANAGER_DISK_DEBOUNCE"] = "0.1s"
    mgr = make_manager("disk"); mgr.token_expiration = 3
    async with running(manager=mgr) as (app, ns):
        await fire(app, "tok", Auth.login("alice"))
        for i in range(12):
            await asyncio.sleep(0.5); await fire(app, "tok", Counter.click())
        root = await mgr.get_state(rx.BaseStateToken(ident="tok", cls=Auth))
        print("live process, after 6 s of activity: user=%r n=%d" % ((await root.get_state(Auth)).user, (await root.get_state(Counter)).n))
        await asyncio.sleep(0.5)
        print("state files on disk:", len(list(mgr.states_directory.glob("*.pkl"))))
        mgr2 = make_manager("disk"); mgr2.token_expiration = 3
        root = await mgr2.get_state(rx.BaseStateToken(ident="tok", cls=Auth))
        print("after restart (new manager, same dir): user=%r n=%d" % ((await root.get_state(Auth)).user, (await root.get_state(Counter)).n))
        os._exit(0)
asyncio.run(main())
