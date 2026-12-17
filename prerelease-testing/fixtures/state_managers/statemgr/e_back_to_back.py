"""1210/F-014 (#8339 warning) (in-process, original p_e2b.py harness): a fire-and-forget task started by a regular
handler loops `async with self` blocks. Measures how long the tab's NEXT event waits and captures every
warning logged by reflex_base.event.context.
usage: SM=memory|redis [QA_REDIS_URL=...] EXPECT_VENV=<venv> python e_back_to_back.py <scenario>
scenarios: ticker_in (original: 0.5 s sleep INSIDE each block, re-enters at once), ticker_in_sleep001 (same +
`await asyncio.sleep(0.01)` between blocks, the advised workaround), ticker_in_sleep0 (same + one
`await asyncio.sleep(0)`, which the warning says is not enough), ticker_out (sleep between blocks only)."""
import asyncio, logging, os, sys, time
import h, reflex as rx
from h import *
assert f"/envs/{os.environ.get('EXPECT_VENV', '')}/".replace('//', '/') in rx.__file__, rx.__file__
import importlib.metadata as md

RECORDS = []
class Cap(logging.Handler):
    def emit(self, r):
        if r.levelno >= logging.WARNING:
            RECORDS.append((r.name, r.levelname, r.getMessage()))
logging.getLogger().addHandler(Cap())
logging.getLogger().setLevel(logging.WARNING)
TASKS = []
ROUNDS = 40

class S(rx.State):
    n: int = 0
    ticks: int = 0
    @rx.event
    def inc(self):
        self.n += 1
    @rx.event
    async def ticker_in(self):
        async def w():
            for _ in range(ROUNDS):
                async with self:
                    self.ticks += 1
                    await asyncio.sleep(0.5)
        TASKS.append(asyncio.create_task(w(), name="USER-W")); await asyncio.sleep(0.05)
    @rx.event
    async def ticker_in_sleep001(self):
        async def w():
            for _ in range(ROUNDS):
                async with self:
                    self.ticks += 1
                    await asyncio.sleep(0.5)
                await asyncio.sleep(0.01)
        TASKS.append(asyncio.create_task(w(), name="USER-W")); await asyncio.sleep(0.05)
    @rx.event
    async def ticker_in_sleep0(self):
        async def w():
            for _ in range(ROUNDS):
                async with self:
                    self.ticks += 1
                    await asyncio.sleep(0.5)
                await asyncio.sleep(0)
        TASKS.append(asyncio.create_task(w(), name="USER-W")); await asyncio.sleep(0.05)
    @rx.event
    async def ticker_out(self):
        async def w():
            for _ in range(ROUNDS):
                async with self:
                    self.ticks += 1
                await asyncio.sleep(0.5)
        TASKS.append(asyncio.create_task(w(), name="USER-W")); await asyncio.sleep(0.05)

async def main():
    name = sys.argv[1]
    async with running() as (app, ns):
        tok = f"tok-{name}-{time.time()}"
        t_start = time.monotonic()
        f1 = await app._event_processor.enqueue(tok, ev(getattr(S, name)(), tok))
        await asyncio.sleep(0.3)
        t0 = time.monotonic()
        f2 = await app._event_processor.enqueue(tok, ev(S.inc(), tok))
        try:
            await asyncio.wait_for(asyncio.shield(f2), float(os.environ.get("WAIT", "40")))
            r = f"next event ran after {time.monotonic()-t0:.1f}s"
        except asyncio.TimeoutError:
            r = f"next event STALLED > {time.monotonic()-t0:.0f}s"
        except Exception as e:
            r = f"next event raised {type(e).__name__} after {time.monotonic()-t0:.1f}s"
        f1x = (repr(f1.exception())[:200] if f1.done() and not f1.cancelled() and f1.exception() else None)
        # let the task finish so late warnings are seen too
        for t in TASKS:
            try:
                await asyncio.wait_for(asyncio.shield(t), 25)
            except Exception:
                pass
        ticks = [d.get("ticks_rx_state_") for t, u in ns.updates if t == tok for st, d in (getattr(u, "delta", None) or {}).items() if "ticks_rx_state_" in d]
        print(f"reflex {md.version('reflex')} {h.KIND:6} {name:18} {r}; first event done={f1.done()} exc={f1x}; tick deltas={len(ticks)} last={ticks[-1:]}; task done={all(t.done() for t in TASKS)}", flush=True)
        warn = [m for m in RECORDS if "still waiting" in m[2]]
        print(f"  'still waiting' warnings: {len(warn)}; all WARNING+ records: {len(RECORDS)}")
        for m in RECORDS:
            print(f"  [{m[1]}] {m[0]}: {m[2]}")
    sys.stdout.flush(); os._exit(0)
asyncio.run(main())
