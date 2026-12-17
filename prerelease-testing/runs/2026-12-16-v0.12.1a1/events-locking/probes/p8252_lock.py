"""#8252: tasks started by a regular handler that `async with self`. In-process, SM=memory|disk|redis.

Run: cd probes && EXPECT_VENV=new SM=memory $SB/envs/new/bin/python p8252_lock.py [scenario ...]
Each scenario prints one line: <manager> <name>: <result> | n=<S.n> x=<Other.x> log=<S.log> deltas=<count> t=<s>
"""
import asyncio, os, sys, time, warnings
import h, reflex as rx
from h import *

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
TO = float(os.environ.get("SCEN_TIMEOUT", "8"))
TASKS = []


class Other(rx.State):
    x: int = 0


class S(rx.State):
    n: int = 0
    log: list[str] = []

    @rx.event
    def inc(self):
        self.n += 1

    @rx.event
    async def a_await_task(self):
        async def w():
            async with self:
                self.n += 1
        await asyncio.create_task(w())
        self.log.append("handler-after")

    @rx.event
    async def b_no_await(self):
        async def w():
            async with self:
                await asyncio.sleep(1)
                self.n += 1
        TASKS.append(asyncio.create_task(w()))
        self.log.append("returned")

    @rx.event
    async def c_never_exits(self):
        async def w():
            async with self:
                self.n += 100
                await asyncio.Event().wait()
        TASKS.append(asyncio.create_task(w()))

    @rx.event
    async def d_late_entry(self):
        # the task enters the state only after the handler has returned
        async def w():
            await asyncio.sleep(0.5)
            async with self:
                self.n += 1
                self.log.append("late")
        TASKS.append(asyncio.create_task(w()))

    @rx.event
    async def e_yield_between(self):
        async def w(i):
            async with self:
                await asyncio.sleep(0.05 * i)
                self.n += 1
        ts = [asyncio.create_task(w(i)) for i in range(1, 4)]
        self.log.append("y1")
        yield
        await asyncio.gather(*ts)
        self.log.append("y2")
        yield
        t = asyncio.create_task(w(1))
        yield
        await t

    @rx.event
    async def f_other_state(self):
        async def w():
            async with self:
                o = await self.get_state(Other)
                o.x += 1
                self.n += 1
        await asyncio.gather(w(), w(), w())

    @rx.event
    async def g_gather_rmw(self):
        # read-modify-write with a suspension inside the block: do sharers take turns?
        async def w():
            for _ in range(10):
                async with self:
                    v = self.n
                    await asyncio.sleep(0)
                    self.n = v + 1
        await asyncio.gather(w(), w(), w())

    @rx.event
    async def i_task_raises(self):
        async def w():
            async with self:
                self.n += 1
                raise ValueError("boom in task")
        t = asyncio.create_task(w())
        try:
            await t
        except ValueError:
            self.log.append("caught")

    @rx.event
    async def j_task_raises_unawaited(self):
        async def w():
            async with self:
                self.n += 1
                await asyncio.sleep(0.2)
                raise ValueError("boom unawaited")
        TASKS.append(asyncio.create_task(w()))

    @rx.event
    async def k_handler_raises(self):
        async def w():
            async with self:
                await asyncio.sleep(0.3)
                self.n += 1
        TASKS.append(asyncio.create_task(w()))
        await asyncio.sleep(0.05)
        raise RuntimeError("handler boom")

    @rx.event
    async def l_wait_for_timeout(self):
        async def w():
            async with self:
                self.n += 1
                await asyncio.sleep(5)
                self.n += 1000
        try:
            await asyncio.wait_for(asyncio.create_task(w()), 0.2)
        except asyncio.TimeoutError:
            self.log.append("timeout")

    @rx.event
    async def m_nested_tasks(self):
        async def inner():
            async with self:
                self.n += 1
        async def outer():
            async with self:
                self.n += 1
                await asyncio.create_task(inner())
                async with self:
                    self.n += 1
        await asyncio.create_task(outer())

    @rx.event
    async def n_handler_nests(self):
        async with self:
            self.n += 1
            async with self:
                self.n += 1

    @rx.event
    async def o_thread_in_task(self):
        def blocking():
            self.n += 1
        async def w():
            async with self:
                await asyncio.to_thread(blocking)
        await asyncio.create_task(w())

    @rx.event
    async def p_write_no_block(self):
        async def w():
            await asyncio.sleep(0.05)
            self.n += 1
        await asyncio.create_task(w())

    @rx.event
    async def q_slow_regular(self):
        self.log.append("q-start")
        await asyncio.sleep(0.6)
        self.n += 10
        self.log.append("q-end")

    @rx.event(background=True)
    async def bg_gather(self):
        async def w():
            for _ in range(10):
                async with self:
                    v = self.n
                    await asyncio.sleep(0.001)
                    self.n = v + 1
        await asyncio.gather(w(), w(), w())

    @rx.event(background=True)
    async def bg_inc_slow(self):
        for _ in range(5):
            async with self:
                v = self.n
                await asyncio.sleep(0.02)
                self.n = v + 1
            await asyncio.sleep(0.01)

    @rx.event(background=True)
    async def bg_block_awaits_task(self):
        async def w():
            async with self:
                self.n += 1
        async with self:
            self.n += 1
            await asyncio.create_task(w())

    @rx.event
    async def r_share_long(self):
        # sharers running while a background event of the same client wants the lock
        async def w():
            for _ in range(5):
                async with self:
                    v = self.n
                    await asyncio.sleep(0.03)
                    self.n = v + 1
        await asyncio.gather(w(), w())

    @rx.event
    async def s_get_state_in_task_no_block(self):
        async def w():
            o = await self.get_state(Other)
            o.x += 5
        await asyncio.create_task(w())

    @rx.event
    async def t_chain(self):
        async def w():
            async with self:
                self.n += 1
        await asyncio.create_task(w())
        return S.inc

    @rx.event
    async def u_cancel_task(self):
        async def w():
            try:
                async with self:
                    self.n += 1
                    await asyncio.sleep(5)
            except asyncio.CancelledError:
                async with self:
                    self.log.append("cleanup")
                raise
        t = asyncio.create_task(w())
        await asyncio.sleep(0.1)
        t.cancel()
        try:
            await t
        except asyncio.CancelledError:
            self.log.append("cancelled")


async def val(app, tok):
    root = await app.state_manager.get_state(rx.BaseStateToken(ident=tok, cls=Other))
    s = await root.get_state(S)
    o = await root.get_state(Other)
    return s.n, o.x, list(s.log)


def client_view(ns, tok):
    """Fold the deltas emitted to tok into the values a browser would show."""
    seen = {}
    for t, upd in ns.updates:
        if t != tok:
            continue
        for st, d in (getattr(upd, "delta", None) or {}).items():
            if st.endswith(("____s", "____other")):
                for k, v in d.items():
                    seen[k.replace("_rx_state_", "")] = v
    return seen


async def scen(app, ns, name, coro_fn, settle=0.3):
    tok = f"tok-{name}"
    t0 = time.monotonic()
    try:
        await asyncio.wait_for(coro_fn(tok), TO)
        r = "ok"
    except asyncio.TimeoutError:
        r = f"TIMEOUT({TO}s)"
    except Exception as e:
        r = f"RAISED {type(e).__name__}: {str(e)[:150]}"
    dt = time.monotonic() - t0
    await asyncio.sleep(settle)
    try:
        v = await asyncio.wait_for(val(app, tok), 5)
    except Exception as e:
        v = f"val-failed {type(e).__name__}"
    nd = sum(1 for t, _ in ns.updates if t == tok)
    if os.environ.get("DUMP"): print([(t, u) for t, u in ns.updates if t == tok][:6])
    print(f"{h.KIND:6} {name:28} {r:14} stored(n,x,log)={v} client={client_view(ns, tok)} deltas={nd} t={dt:.2f}", flush=True)


async def main():
    want = sys.argv[1:]
    async with running() as (app, ns):
        def one(spec):
            return lambda tok: fire(app, tok, spec)

        simple = [
            "a_await_task", "b_no_await", "d_late_entry", "e_yield_between", "f_other_state", "g_gather_rmw",
            "i_task_raises", "j_task_raises_unawaited", "k_handler_raises", "l_wait_for_timeout", "m_nested_tasks",
            "n_handler_nests", "o_thread_in_task", "p_write_no_block", "s_get_state_in_task_no_block", "t_chain",
            "u_cancel_task", "bg_gather", "bg_block_awaits_task",
        ]
        for name in simple:
            if want and name not in want:
                continue
            await scen(app, ns, name, one(getattr(S, name)()), settle=1.5 if name in ("d_late_entry", "b_no_await", "t_chain") else 0.4)

        async def next_event_after_unawaited(tok):
            # b_no_await's task holds the block for 1 s: how long does the NEXT event wait?
            f1 = await fire(app, tok, S.b_no_await(), wait=False)
            await asyncio.sleep(0.05)
            t0 = time.monotonic()
            await fire(app, tok, S.inc())
            print(f"       next event completed after {time.monotonic() - t0:.2f}s")

        async def race_bg(tok):
            a = fire(app, tok, S.r_share_long())
            b = fire(app, tok, S.bg_inc_slow())
            c = fire(app, tok, S.bg_inc_slow())
            await asyncio.gather(a, b, c)
            await asyncio.sleep(1.0)

        async def two_regular(tok):
            # d_late_entry's task (event 1) enters while event 2 (q_slow_regular) holds the lock
            await fire(app, tok, S.d_late_entry())
            await asyncio.sleep(0.2)
            await fire(app, tok, S.q_slow_regular())
            await asyncio.sleep(0.5)

        async def never_exits(tok):
            await fire(app, tok, S.c_never_exits(), wait=False)
            await asyncio.sleep(0.2)
            t0 = time.monotonic()
            try:
                await asyncio.wait_for(fire(app, tok, S.inc()), TO - 1)
                print("       next event after never-exiting sharer: completed")
            except asyncio.TimeoutError:
                print(f"       next event after never-exiting sharer: STALLED > {time.monotonic() - t0:.1f}s")

        multi = {
            "next_event_after_unawaited": next_event_after_unawaited,
            "race_bg": race_bg,
            "two_regular": two_regular,
            "never_exits": never_exits,
        }
        for name, fn in multi.items():
            if want and name not in want:
                continue
            await scen(app, ns, name, fn)
        sys.stdout.flush()
        os._exit(0)


asyncio.run(main())
