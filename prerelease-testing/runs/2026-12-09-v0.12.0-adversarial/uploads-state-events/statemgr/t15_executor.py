"""H15: regular (non-background) handler that offloads a blocking method writing state vars to a thread."""
import asyncio, concurrent.futures, h, reflex as rx
from h import *
class S(rx.State):
    data: list[int] = []
    n: int = 0
    def _load(self):            # blocking helper that writes state
        self.n += 1
        self.data = [1, 2, 3]
    @rx.event
    async def via_to_thread(self):
        await asyncio.to_thread(self._load)
    @rx.event
    async def via_run_in_executor(self):
        await asyncio.get_running_loop().run_in_executor(None, self._load)
    @rx.event
    async def via_pool(self):
        with concurrent.futures.ThreadPoolExecutor() as ex:
            await asyncio.wrap_future(ex.submit(self._load))
    @rx.event
    async def via_rx_run_in_thread(self):
        await rx.run_in_thread(self._load)
class B(rx.State):
    n: int = 0
    def _load(self): self.n += 1
    def _read(self): return self.n
    @rx.event(background=True)
    async def bg_write_in_thread(self):
        async with self:
            await rx.run_in_thread(self._load)
    @rx.event(background=True)
    async def bg_read_in_thread(self):
        v = await rx.run_in_thread(self._read)
        async with self:
            self.n = v + 1
async def main():
    async with running() as (app, ns):
        for S_, name in [(S,"via_to_thread"), (S,"via_run_in_executor"), (S,"via_pool"), (S,"via_rx_run_in_thread"), (B,"bg_write_in_thread"), (B,"bg_read_in_thread")]:
            try:
                await asyncio.wait_for(fire(app, "tok", getattr(S_, name)()), 15); r = "ok"
            except Exception as e:
                r = f"RAISED {type(e).__name__}: {str(e)[:130]}"
            print(f"{h.KIND:6} {name:22} {r}")
        import os; os._exit(0)
asyncio.run(main())
