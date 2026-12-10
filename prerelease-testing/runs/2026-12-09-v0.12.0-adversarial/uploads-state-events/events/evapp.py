import asyncio
import time
import logging

import reflex as rx

log = logging.getLogger("evapp")
LOG = open("/tmp/claude-0/-home-user/f43acca0-be4d-538c-92b1-7ba7ac019389/scratchpad/events/app_trace.log", "a", buffering=1)


def trace(msg):
    LOG.write(f"{time.time():.3f} {msg}\n")


class State(rx.State):
    count: int = 0
    log_: list[str] = []
    bg_ticks: int = 0
    script_result: str = ""
    _secret: str = "s3cr3t-backend-only"
    is_admin: bool = False

    @rx.event
    def inc(self):
        self.count += 1
        trace(f"inc token={self.router.session.client_token} count={self.count}")

    @rx.event
    def add(self, n: int):
        self.count += n
        trace(f"add n={n!r} type={type(n).__name__} count={self.count}")

    @rx.event
    def any_arg(self, x):
        trace(f"any_arg type={type(x).__name__} len={len(repr(x))}")

    @rx.event
    async def slow(self, secs: float = 2.0):
        trace(f"slow start {secs}")
        await asyncio.sleep(secs)
        self.count += 100
        trace("slow end")

    @rx.event
    def boom(self):
        self.count += 1
        raise ValueError("boom!")

    @rx.event
    def gen_boom(self):
        self.count += 1
        yield
        self.count += 1
        yield rx.toast("midway")
        self.count += 1
        raise RuntimeError("gen boom mid-stream")

    @rx.event
    def ret_dict(self):
        return {"a": 1}

    @rx.event
    def ret_self_handler(self):
        return self.inc

    @rx.event
    def chain(self):
        trace("chain")
        return [State.inc, State.inc]

    @rx.event
    def chain_yield(self):
        self.log_.append("a")
        yield State.inc
        self.log_.append("b")
        yield State.inc
        self.log_.append("c")

    def not_decorated(self):
        trace("NOT_DECORATED CALLED")
        self.is_admin = True

    def _private(self):
        trace("PRIVATE CALLED")
        self.is_admin = True

    @rx.event(background=True)
    async def bg_loop(self, n: int = 5):
        trace("bg_loop start")
        try:
            for _ in range(n):
                await asyncio.sleep(1)
                async with self:
                    self.bg_ticks += 1
                trace(f"bg_loop tick {self.bg_ticks}")
        except BaseException as e:
            trace(f"bg_loop exc {type(e).__name__}")
            raise
        trace("bg_loop end")

    @rx.event(background=True)
    async def bg_forever(self):
        trace("bg_forever start")
        try:
            while True:
                await asyncio.sleep(1)
                async with self:
                    self.bg_ticks += 1
                trace(f"bg_forever tick {self.bg_ticks}")
        except BaseException as e:
            trace(f"bg_forever exc {type(e).__name__}: {e}")
            raise

    @rx.event(background=True)
    async def bg_write_unlocked(self):
        try:
            self.count += 1
            trace("bg_write_unlocked WROTE WITHOUT LOCK")
        except BaseException as e:
            trace(f"bg_write_unlocked exc {type(e).__name__}: {e}")
        try:
            self.log_.append("x")
            trace("bg_write_unlocked APPENDED WITHOUT LOCK")
        except BaseException as e:
            trace(f"bg_write_unlocked append exc {type(e).__name__}: {e}")

    @rx.event(background=True)
    async def bg_boom(self):
        async with self:
            self.count += 1
        raise ValueError("bg boom")

    @rx.event(background=True)
    async def bg_script(self):
        trace("bg_script start")
        try:
            r = await rx.call_script("new Promise(r => setTimeout(() => r('hello-from-' + document.title), 3000))", timeout=30)
            trace(f"bg_script result {r!r}")
            async with self:
                self.script_result = str(r)
        except BaseException as e:
            trace(f"bg_script exc {type(e).__name__}: {e}")
            raise

    @rx.event
    def script_cb(self):
        return rx.call_script("1+1", callback=State.on_script)

    @rx.event
    def on_script(self, result):
        trace(f"on_script {result!r}")
        self.script_result = str(result)

    @rx.event
    def stats(self):
        import os, gc
        ep = app.event_processor
        rss = int(open(f"/proc/{os.getpid()}/statm").read().split()[1]) * 4096 // 1048576
        return {"futures": len(ep._futures), "tasks": len(ep._tasks), "token_queues": {k[:6]: len(v) for k, v in ep._token_queues.items()},
                "qsize": ep._queue.qsize() if ep._queue else None, "browser_futs": len(ep._browser_calls._futures), "tabs": len(ep._browser_calls._tabs),
                "rss_mb": rss, "asyncio_tasks": len(asyncio.all_tasks()), "sid_pages": len(app.event_namespace._sid_pages), "pid": os.getpid()}

    loads: int = 0

    def _work(self):
        time.sleep(0.05)
        try:
            self.count += 1
            self.log_.append("t")
            trace(f"_work wrote OK count={self.count}")
        except BaseException as e:
            trace(f"_work exc {type(e).__name__}: {e}")
            raise

    @rx.event
    async def exec_write(self):
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._work)

    @rx.event
    def pool_write(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(2) as ex:
            list(ex.map(lambda i: self._work(), range(2)))

    @rx.event
    async def to_thread_write(self):
        await asyncio.to_thread(self._work)

    @rx.event
    def raw_thread_write(self):
        import threading
        t = threading.Thread(target=self._work); t.start(); t.join()

    @rx.event(background=True)
    async def bg_exec_write(self):
        loop = asyncio.get_running_loop()
        async with self:
            await loop.run_in_executor(None, self._work)

    @rx.event
    async def task_write(self):
        async def child():
            await asyncio.sleep(0.05)
            self._work()
        await asyncio.create_task(child())

    @rx.event(background=True)
    async def bg_script_loop(self):
        trace("bg_script_loop start")
        try:
            for i in range(12):
                r = await rx.call_script("1+1")
                await asyncio.sleep(0.5)
            trace("bg_script_loop finished all 12")
        except BaseException as e:
            trace(f"bg_script_loop iteration {i} exc {type(e).__name__}: {str(e)[:150]}")

    @rx.event
    def on_load_h(self):
        self.loads += 1
        trace(f"on_load_h loads={self.loads}")

    @rx.event
    async def outer(self):
        r = await type(self).add(5)
        trace(f"outer got {r!r} count={self.count}")

    @rx.event
    async def outer_boom(self):
        try:
            await type(self).boom()
        except ValueError as e:
            trace(f"outer_boom caught {e}")
        self.count += 1000

    @rx.event(background=True)
    async def bg_await_fg(self):
        trace("bg_await_fg start")
        try:
            r = await type(self).slow(1.0)
            trace(f"bg_await_fg got {r!r}")
            await type(self).boom()
        except BaseException as e:
            trace(f"bg_await_fg exc {type(e).__name__}: {e}")

    @rx.event(background=True)
    async def bg_hold_lock(self):
        async with self:
            trace("bg_hold_lock locked")
            await asyncio.sleep(3)
            self.count += 10
            trace("bg_hold_lock unlocking")

    @rx.event(background=True)
    async def bg_gather(self):
        async def one(i):
            async with self:
                v = self.count
                trace(f"bg_gather {i} entered v={v}")
                await asyncio.sleep(0.5)
                self.count = v + 1
                trace(f"bg_gather {i} leaving")
        try:
            await asyncio.gather(one(1), one(2))
        except BaseException as e:
            trace(f"bg_gather exc {type(e).__name__}: {e}")
        trace(f"bg_gather done count={self.count}")

    @rx.event(background=True)
    async def bg_child_task(self):
        async def child():
            await asyncio.sleep(0.2)
            try:
                self.count += 7
                trace("bg_child_task CHILD WROTE (parent holds lock)")
            except BaseException as e:
                trace(f"bg_child_task child exc {type(e).__name__}: {e}")
        async with self:
            t = asyncio.create_task(child())
            await asyncio.sleep(0.5)
        await t

    @rx.event(background=True)
    async def bg_stale(self):
        v0 = self.count
        await asyncio.sleep(2)
        v1 = self.count
        async with self:
            v2 = self.count
        trace(f"bg_stale before={v0} after_sleep_unlocked={v1} locked={v2}")

    @rx.event
    def yield_values(self):
        for i in range(3):
            self.count += 1
            yield {"i": i}
        return "final"

    @rx.event
    async def slow_values(self):
        for i in range(5):
            await asyncio.sleep(1)
            self.count += 1
            trace(f"slow_values {i}")
            yield i

    @rx.var
    def secret_len(self) -> int:
        return len(self._secret)


def index():
    return rx.vstack(
        rx.text(State.count, id="count"),
        rx.text(State.bg_ticks, id="ticks"),
        rx.text(State.script_result, id="script"),
        rx.text(State.log_.to_string(), id="log"),
        rx.text(State.is_admin.to_string(), id="admin"),
        rx.text(State.loads, id="loads"),
        rx.button("inc", on_click=State.inc, id="inc"),
        rx.button("bg_gather", on_click=State.bg_gather, id="bg_gather"),
        rx.button("bg_await_fg", on_click=State.bg_await_fg, id="bg_await_fg"),
        rx.button("outer", on_click=State.outer, id="outer"),
        rx.button("bg_script_loop", on_click=State.bg_script_loop, id="bg_script_loop"),
        rx.button("slow", on_click=State.slow(3.0), id="slow"),
        rx.button("boom", on_click=State.boom, id="boom"),
        rx.button("gen_boom", on_click=State.gen_boom, id="gen_boom"),
        rx.button("ret_dict", on_click=State.ret_dict, id="ret_dict"),
        rx.button("ret_self", on_click=State.ret_self_handler, id="ret_self"),
        rx.button("chain", on_click=State.chain, id="chain"),
        rx.button("chain_yield", on_click=State.chain_yield, id="chain_yield"),
        rx.button("bg_loop", on_click=State.bg_loop(5), id="bg_loop"),
        rx.button("bg_forever", on_click=State.bg_forever, id="bg_forever"),
        rx.button("bg_unlocked", on_click=State.bg_write_unlocked, id="bg_unlocked"),
        rx.button("bg_boom", on_click=State.bg_boom, id="bg_boom"),
        rx.button("bg_script", on_click=State.bg_script, id="bg_script"),
        rx.button("script_cb", on_click=State.script_cb, id="script_cb"),
    )


app = rx.App()
app.add_page(index, title="evapp", on_load=State.on_load_h)
