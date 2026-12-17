"""1210/F-013 (and F-014 variants), in-process: how long does the NEXT event of the tab wait, and what is logged?
SM=memory|redis. Scenarios: never (block never exits), ticker_in (re-enters at once, sleeps inside the block),
ticker_out (sleeps outside the block), long15 (one block of 15 s, then exits)."""
import asyncio, os, sys, time, logging
import h, reflex as rx
from h import *
assert f"/envs/{os.environ.get('EXPECT_VENV', '')}/".replace('//', '/') in rx.__file__, rx.__file__
TASKS = []

class S(rx.State):
    n: int = 0
    ticks: int = 0
    @rx.event
    def inc(self):
        self.n += 1
    @rx.event
    async def never(self):
        async def w():
            async with self:
                self.ticks += 100
                await asyncio.Event().wait()
        TASKS.append(asyncio.create_task(w(), name="USER-W")); await asyncio.sleep(0.05)
    @rx.event
    async def handler_never(self):
        self.ticks += 1
        await asyncio.Event().wait()
    @rx.event
    async def ticker_yield(self):
        async def w():
            for _ in range(200):
                async with self:
                    self.ticks += 1
                await asyncio.sleep(0)
                await asyncio.sleep(0.05)
        TASKS.append(asyncio.create_task(w(), name='USER-W')); await asyncio.sleep(0.05)
    @rx.event
    async def ticker_yield0(self):
        async def w():
            for _ in range(20000):
                async with self:
                    self.ticks += 1
                await asyncio.sleep(0)
        TASKS.append(asyncio.create_task(w(), name='USER-W')); await asyncio.sleep(0.05)
    @rx.event
    async def ticker_in(self):
        async def w():
            for _ in range(40):
                async with self:
                    self.ticks += 1
                    await asyncio.sleep(0.5)
        TASKS.append(asyncio.create_task(w(), name="USER-W")); await asyncio.sleep(0.05)
    @rx.event
    async def ticker_out(self):
        async def w():
            for _ in range(40):
                async with self:
                    self.ticks += 1
                await asyncio.sleep(0.5)
        TASKS.append(asyncio.create_task(w(), name="USER-W")); await asyncio.sleep(0.05)
    @rx.event
    async def long15(self):
        async def w():
            async with self:
                self.ticks += 1
                await asyncio.sleep(15)
                self.ticks += 1
        TASKS.append(asyncio.create_task(w(), name="USER-W")); await asyncio.sleep(0.05)

async def main():
    for name in sys.argv[1:2]:
        async with running() as (app, ns):
            tok = f"tok-{name}-{time.time()}"
            f1 = await app._event_processor.enqueue(tok, ev(getattr(S, name)(), tok))
            await asyncio.sleep(0.3)
            t0 = time.monotonic()
            f2 = await app._event_processor.enqueue(tok, ev(S.inc(), tok))
            try:
                await asyncio.wait_for(asyncio.shield(f2), float(os.environ.get("WAIT", "30")))
                r = f"next event ran after {time.monotonic()-t0:.1f}s"
            except asyncio.TimeoutError:
                r = f"next event STALLED > {time.monotonic()-t0:.0f}s"
            except Exception as e:
                r = f"next event raised {type(e).__name__} after {time.monotonic()-t0:.1f}s"
            f1x = (repr(f1.exception())[:160] if f1.done() and not f1.cancelled() and f1.exception() else None)
            ticks = [d.get("ticks_rx_state_") for t, u in ns.updates if t == tok for st, d in (getattr(u, "delta", None) or {}).items() if "ticks_rx_state_" in d]
            print(f"{h.KIND:6} {name:11} {r}; first event done={f1.done()} exc={f1x}; tick deltas seen by client={len(ticks)} last={ticks[-1:]}", flush=True)
    sys.stdout.flush(); os._exit(0)
asyncio.run(main())
