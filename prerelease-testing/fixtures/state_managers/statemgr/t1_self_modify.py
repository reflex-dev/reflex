"""H1: app.modify_state for the handler's own token from inside an event handler."""
import asyncio, h, reflex as rx
from h import *
APP = None
class S(rx.State):
    n: int = 0
    @rx.event
    async def inc(self):
        async with APP.modify_state(rx.BaseStateToken(ident=self.router.session.client_token, cls=S)) as root:
            (await root.get_state(S)).n += 1
async def main():
    global APP
    async with running() as (app, ns):
        APP = app
        try:
            await asyncio.wait_for(fire(app, "tok1", S.inc()), 4)
            print(h.KIND, "OK")
        except (asyncio.TimeoutError, TimeoutError):
            print(h.KIND, "DEADLOCK (timeout 4s)")
        except Exception as e:
            print(h.KIND, "EXC", type(e).__name__, str(e)[:300])
        import os; os._exit(0)
asyncio.run(main())
