"""#8252: the 0.11-era "fire and forget a streaming task from a regular handler" pattern.

The handler starts a task and returns; the task writes in many short `async with self` blocks. Is the client's next
event delayed until the whole stream ends, and are all writes stored and sent?
Run: EXPECT_VENV=new SM=memory|redis python p8252_stream.py
"""
import asyncio, os, sys, time
import h, reflex as rx
from h import *

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
TASKS = []


class S(rx.State):
    n: int = 0
    chunks: list[int] = []

    @rx.event
    def inc(self):
        self.n += 100

    @rx.event
    async def stream(self):
        async def w():
            for i in range(8):
                async with self:
                    self.chunks.append(i)
                await asyncio.sleep(0.2)

        TASKS.append(asyncio.create_task(w()))

    @rx.event
    async def stream_one_block(self):
        async def w():
            async with self:
                for i in range(8):
                    self.chunks.append(i)
                    await asyncio.sleep(0.2)

        TASKS.append(asyncio.create_task(w()))

    @rx.event
    async def stream_yielding_block(self):
        # one long block, handler not awaiting: 12 s, longer than the Redis lock expiration (10 s)
        async def w():
            async with self:
                for i in range(12):
                    self.chunks.append(i)
                    await asyncio.sleep(1)

        TASKS.append(asyncio.create_task(w()))


async def stored(app, tok):
    root = await app.state_manager.get_state(rx.BaseStateToken(ident=tok, cls=S))
    s = await root.get_state(S)
    return s.n, list(s.chunks)


def sent(ns, tok):
    last = {}
    for t, u in ns.updates:
        if t == tok:
            for st, d in (u.delta or {}).items():
                if st.endswith("____s"):
                    last.update({k.replace("_rx_state_", ""): v for k, v in d.items()})
    return last


async def main():
    async with running() as (app, ns):
        for name, total in (("stream", 2.2), ("stream_one_block", 2.2), ("stream_yielding_block", 13.5)):
            tok = "tok-" + name
            t0 = time.monotonic()
            f = await fire(app, tok, getattr(S, name)(), wait=False)
            await asyncio.sleep(0.3)
            t1 = time.monotonic()
            try:
                await asyncio.wait_for(fire(app, tok, S.inc()), 20)
                inc = f"next event done after {time.monotonic() - t1:.2f}s"
            except Exception as e:
                inc = f"next event {type(e).__name__} after {time.monotonic() - t1:.2f}s"
            await asyncio.sleep(max(0, total - (time.monotonic() - t0)))
            try:
                st = await asyncio.wait_for(stored(app, tok), 5)
            except Exception as e:
                st = f"{type(e).__name__}"
            print(f"{h.KIND:6} {name:22} {inc:36} stored={st} client_last={sent(ns, tok)}", flush=True)
        os._exit(0)


asyncio.run(main())
