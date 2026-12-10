import asyncio, h, reflex as rx
from h import *
class MyState(rx.State):
    n: int = 0
    @rx.event(background=True)
    async def bg(self):
        self.n = 1
async def main():
    async with running() as (app, ns):
        try:
            await asyncio.wait_for(fire(app, "tok", MyState.bg()), 15); print("RESULT ok")
        except Exception as e:
            print(f"RESULT {type(e).__name__}: {e}")
        import os; os._exit(0)
asyncio.run(main())
