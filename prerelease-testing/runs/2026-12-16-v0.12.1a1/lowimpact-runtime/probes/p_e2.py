"""E2: in-process, redis. A regular handler starts a task that never leaves `async with self`; fire inc; dump task stacks."""
import asyncio, os, sys, time, io
import h, reflex as rx
from h import *
assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
TASKS = []
RID = os.environ.get("RID")

class S(rx.State):
    n: int = 0
    @rx.event
    def inc(self):
        self.n += 1
    @rx.event
    async def never(self):
        async def w():
            async with self:
                self.n += 100
                await asyncio.Event().wait()
        TASKS.append(asyncio.create_task(w(), name="USER-W"))

def dump(label):
    print(f"--- tasks at {label}")
    for t in asyncio.all_tasks():
        if t is asyncio.current_task(): continue
        st = t.get_stack(limit=3)
        where = " <- ".join(f"{f.f_code.co_name}:{f.f_lineno}" for f in st)
        print("   ", t.get_name()[:70], "|", where)

async def main():
    async with running() as (app, ns):
        tok = "tok-e2"
        kw = {}
        f1 = await app._event_processor.enqueue(tok, ev(S.never(), tok))
        await asyncio.sleep(0.5)
        dump("0.5s after never")
        t0 = time.monotonic()
        f2 = await app._event_processor.enqueue(tok, ev(S.inc(), tok))
        for i in range(int(os.environ.get("WAIT", "25"))):
            await asyncio.sleep(1)
            if f2.done():
                print(f"inc done after {time.monotonic()-t0:.1f}s; never-future done={f1.done()}")
                break
            if i in (2, 12):
                dump(f"{i+1}s after inc")
        else:
            print(f"inc NOT done after {time.monotonic()-t0:.1f}s; never-future done={f1.done()}")
        dump("end")
        sys.stdout.flush(); os._exit(0)
asyncio.run(main())
