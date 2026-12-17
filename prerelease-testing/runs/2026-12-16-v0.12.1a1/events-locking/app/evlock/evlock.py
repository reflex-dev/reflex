"""QA app for the events-locking cluster (reflex 0.12.1a1 vs 0.12.0)."""
import asyncio
import json
import os
import time
from typing import Any

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
NEW = hasattr(rx, "get_token_manager")
OUT = os.environ.get("EVLOCK_OUT", ".")
TASKS: list = []


def flog(name: str, **kw):
    """Append one JSON line to $EVLOCK_OUT/<name>.log."""
    with open(os.path.join(OUT, f"{name}.log"), "a") as f:
        f.write(json.dumps({"t": round(time.time(), 3), "pid": os.getpid(), **kw}) + "\n")


class Other(rx.State):
    x: int = 0


class LockState(rx.State):
    n: int = 0
    log: list[str] = []

    @rx.event
    def inc(self):
        self.n += 1

    @rx.event
    def task_stats(self):
        import collections

        names = collections.Counter(
            getattr(t.get_coro(), "__qualname__", str(t.get_coro())) for t in asyncio.all_tasks()
        )
        flog("tasks", total=sum(names.values()), names=dict(names))
        self.log = [f"tasks={sum(names.values())}"]

    @rx.event
    def reset_all(self):
        self.n = 0
        self.log = []

    @rx.event
    async def await_task(self):
        async def w():
            async with self:
                self.n += 1

        await asyncio.create_task(w())
        self.log.append("await_task done")

    @rx.event
    async def no_await(self):
        async def w():
            async with self:
                await asyncio.sleep(1.5)
                self.n += 1

        TASKS.append(asyncio.create_task(w()))
        self.log.append("no_await returned")

    @rx.event
    async def progressive(self):
        # each block exit should send its change while the handler still runs
        async def w():
            for _ in range(4):
                async with self:
                    self.n += 1
                await asyncio.sleep(0.5)

        await asyncio.create_task(w())
        self.log.append("progressive done")

    @rx.event
    async def gather_other(self):
        async def w():
            async with self:
                o = await self.get_state(Other)
                o.x += 1
                self.n += 1

        await asyncio.gather(w(), w(), w())

    @rx.event
    async def yield_between(self):
        async def w(i):
            async with self:
                await asyncio.sleep(0.2 * i)
                self.n += 1

        ts = [asyncio.create_task(w(i)) for i in range(1, 4)]
        self.log.append("y1")
        yield
        await asyncio.gather(*ts)
        self.log.append("y2")
        yield LockState.inc
        t = asyncio.create_task(w(1))
        yield
        await t
        self.log.append("y3")

    @rx.event
    async def never_exits(self):
        async def w():
            async with self:
                self.log.append("never: entered")
                await asyncio.Event().wait()

        TASKS.append(asyncio.create_task(w()))

    @rx.event
    async def task_raises(self):
        async def w():
            async with self:
                self.n += 1
                raise ValueError("boom in task")

        await asyncio.create_task(w())

    @rx.event(background=True)
    async def bg_gather(self):
        async def w():
            for _ in range(10):
                async with self:
                    v = self.n
                    await asyncio.sleep(0.01)
                    self.n = v + 1

        await asyncio.gather(w(), w(), w())
        async with self:
            self.log.append("bg_gather done")

    @rx.event(background=True)
    async def bg_slow(self):
        for _ in range(10):
            async with self:
                v = self.n
                await asyncio.sleep(0.05)
                self.n = v + 1
            await asyncio.sleep(0.02)
        async with self:
            self.log.append("bg_slow done")

    @rx.event
    async def share_long(self):
        async def w():
            for _ in range(5):
                async with self:
                    self.n += 1
                await asyncio.sleep(0.1)

        await asyncio.gather(w(), w())
        self.log.append("share_long done")


def lock_page():
    return rx.vstack(
        rx.heading("lock"),
        rx.text(LockState.n, id="n"),
        rx.text(Other.x, id="x"),
        rx.text(LockState.log.join("|"), id="log"),
        *[
            rx.button(name, id=name, on_click=getattr(LockState, name))
            for name in [
                "inc", "task_stats", "reset_all", "await_task", "no_await", "progressive", "gather_other", "yield_between",
                "never_exits", "task_raises", "bg_gather", "bg_slow", "share_long",
            ]
        ],
    )


class DiscState(rx.State):
    ticks: int = 0
    stats: str = ""
    armed: int = 0

    @rx.event(background=True)
    async def watch_token(self):
        tok = self.router.session.client_token
        sid = self.router.session.session_id
        ev = rx.get_token_manager().when_token_disconnects(tok)
        flog("disc", what="token-armed", tok=tok, sid=sid, already=ev.is_set())
        async with self:
            self.armed += 1
        await ev.wait()
        flog("disc", what="token-fired", tok=tok, sid=sid)

    @rx.event(background=True)
    async def watch_sid(self):
        tok = self.router.session.client_token
        sid = self.router.session.session_id
        ev = rx.get_token_manager().when_session_disconnects(sid)
        flog("disc", what="sid-armed", tok=tok, sid=sid, already=ev.is_set())
        async with self:
            self.armed += 1
        await ev.wait()
        flog("disc", what="sid-fired", tok=tok, sid=sid)

    @rx.event(background=True)
    async def watch_loop(self):
        # the documented loop, writing state on every pass
        tok = self.router.session.client_token
        ev = rx.get_token_manager().when_token_disconnects(tok)
        flog("disc", what="loop-armed", tok=tok, already=ev.is_set())
        n = 0
        while not ev.is_set():
            async with self:
                self.ticks += 1
            n += 1
            try:
                await asyncio.wait_for(ev.wait(), timeout=0.3)
            except TimeoutError:
                continue
        flog("disc", what="loop-ended", tok=tok, passes=n)

    @rx.event
    def get_stats(self):
        tm = rx.get_token_manager()
        self.stats = json.dumps({
            "tm": type(tm).__name__,
            "tok_events": len(tm._token_disconnect_events),
            "sid_events": len(tm._sid_disconnect_events),
            "token_to_socket": len(tm.token_to_socket),
            "sid_to_token": len(tm.sid_to_token),
            "tasks": len(asyncio.all_tasks()),
            "pid": os.getpid(),
        })
        flog("stats", **json.loads(self.stats))


def disc_page():
    return rx.vstack(
        rx.heading("disc"),
        rx.text(DiscState.ticks, id="ticks"),
        rx.text(DiscState.armed, id="armed"),
        rx.text(DiscState.stats, id="stats"),
        rx.text(DiscState.router.session.client_token, id="tok"),
        rx.text(DiscState.router.session.session_id, id="sid"),
        *[
            rx.button(name, id=name, on_click=getattr(DiscState, name))
            for name in ["watch_token", "watch_sid", "watch_loop", "get_stats"]
        ],
        rx.link("to lock", href="/lock", id="nav_lock"),
    )


class ClickState(rx.State):
    count: int = 0
    last: str = ""
    field: str = ""

    def _rec(self, what: str):
        self.count += 1
        self.last = what

    @rx.event
    def noarg(self):
        self._rec("noarg")

    @rx.event
    def onearg(self, e: dict):
        self._rec("onearg:" + json.dumps(e, sort_keys=True))

    @rx.event
    def typed(self, e: rx.event.PointerEventInfo):
        self._rec("typed:" + json.dumps(e, sort_keys=True))

    @rx.event
    def untyped(self, e):
        self._rec("untyped:" + json.dumps(e, sort_keys=True))

    @rx.event
    def with_val(self, v: int):
        self._rec(f"val:{v!r}")

    @rx.event
    def two(self, a: str, e: dict):
        self._rec(f"two:{a}:" + json.dumps(e, sort_keys=True))

    @rx.event
    def recv(self, value: str):
        self._rec(f"recv:{value!r}")

    @rx.event
    def labelled(self, label: str, value: str):
        self._rec(f"labelled:{label!r}:{value!r}")

    @rx.event
    def labelled3(self, a: str = "da", b: str = "db", c: str = "dc"):
        self._rec(f"labelled3:{a!r}:{b!r}:{c!r}")

    @rx.event
    def chain_a(self):
        self._rec("chain_a")
        return [ClickState.with_val(41), ClickState.recv("from-chain")]

    @rx.event(background=True)
    async def bg_arg(self, e: dict):
        async with self:
            self._rec("bg:" + json.dumps(e, sort_keys=True))

    @rx.event
    def relay(self, cb: rx.event.EventCallback[str]):
        self._rec(f"relay:{type(cb).__name__}")
        return ClickState.relay2(cb)

    @rx.event
    def relay2(self, cb: rx.event.EventCallback[str]):
        self._rec(f"relay2:{type(cb).__name__}")
        return rx.call_script("'href=' + window.location.pathname", callback=cb)

    @rx.event
    def relay_call(self, cb: rx.event.EventCallback[str]):
        # call the callback with its remaining argument
        return cb("direct")

    @rx.event
    def relay_untyped(self, cb):
        self._rec("relay_untyped:" + json.dumps(cb, sort_keys=True, default=str))

    @rx.event
    def relay_dict(self, cb: dict):
        self._rec("relay_dict:" + json.dumps(cb, sort_keys=True, default=str))


@rx.memo
def memo_btn(label: rx.Var[str], on_press: rx.EventHandler[rx.event.no_args_event_spec]) -> rx.Component:
    return rx.button(label, on_click=on_press, id="memo_" + label.to(str))


@rx.memo
def memo_btn_val(label: rx.Var[str], on_press: rx.EventHandler[rx.event.passthrough_event_spec(str)]) -> rx.Component:
    return rx.button(label, on_click=on_press(label), id="memoval_" + label.to(str))


@rx.memo
def memo_btn_ptr(label: rx.Var[str], on_press: rx.EventHandler[rx.event.pointer_event_spec]) -> rx.Component:
    return rx.button(label, on_click=on_press, id="memoptr_" + label.to(str))


def click_page():
    S = ClickState
    cases = {
        "c_noarg": dict(on_click=S.noarg),
        "c_onearg": dict(on_click=S.onearg),
        "c_typed": dict(on_click=S.typed),
        "c_untyped": dict(on_click=S.untyped),
        "c_val": dict(on_click=S.with_val(5)),
        "c_lambda0": dict(on_click=lambda: S.with_val(6)),
        "c_lambda1": dict(on_click=lambda e: S.onearg(e)),
        "c_lambda_field": dict(on_click=lambda e: S.with_val(e["client_x"])),
        "c_chain": dict(on_click=[S.noarg, S.with_val(2)]),
        "c_chain_ret": dict(on_click=S.chain_a),
        "c_partial": dict(on_click=S.two("x")),
        "c_stop": dict(on_click=S.onearg.stop_propagation),
        "c_throttle": dict(on_click=S.noarg.throttle(300)),
        "c_script_cb": dict(on_click=rx.call_script("1+1", callback=S.with_val)),
        "c_dbl": dict(on_double_click=S.onearg),
        "c_ctx": dict(on_context_menu=S.onearg.prevent_default),
        "c_bg": dict(on_click=S.bg_arg),
        "c_recv": dict(on_click=S.recv("literal")),
        "c_both": dict(on_click=S.onearg, on_double_click=S.typed),
    }
    if NEW:
        cases.update({
            "n_relay": dict(on_click=S.relay(S.recv)),
            "n_relay_called": dict(on_click=S.relay(S.labelled("L"))),
            "n_relay_kw": dict(on_click=S.relay(S.labelled(value="V"))),
            "n_relay_call": dict(on_click=S.relay_call(S.recv)),
            "n_relay_untyped": dict(on_click=S.relay_untyped(S.recv)),
            "n_relay_dict": dict(on_click=S.relay_dict(S.recv("fixed"))),
        })
    return rx.vstack(
        rx.heading("click"),
        rx.text(S.count, id="count"),
        rx.text(S.last, id="last"),
        rx.text(S.field, id="field"),
        *[rx.button(k, id=k, **v) for k, v in cases.items()],
        rx.el.div("plain div", id="c_div", on_click=S.onearg),
        rx.box(rx.button("inner", id="c_inner", on_click=S.onearg.stop_propagation), id="c_outer", on_click=S.noarg),
        memo_btn(label="m1", on_press=S.noarg),
        memo_btn(label="m2", on_press=S.with_val(9)),
        memo_btn_val(label="m3", on_press=S.recv),
        memo_btn_ptr(label="m4", on_press=S.onearg),
        memo_btn_ptr(label="m5", on_press=S.typed),
        rx.input(id="i_pos", on_change=S.labelled("L")),
        rx.input(id="i_kw_first", on_change=S.labelled(label="KL")),
        rx.input(id="i_kw_second", on_change=S.labelled(value="KV")),
        rx.input(id="i_kw3_mid", on_change=S.labelled3(b="B")),
        rx.input(id="i_kw3_last", on_change=S.labelled3(c="C")),
        rx.input(id="i_kw3_first", on_change=S.labelled3(a="A")),
        rx.foreach(
            rx.Var.create(["f1", "f2"]),
            lambda item: rx.button(item, id="fe_" + item, on_click=S.two(item)),
        ),
    )


class BigState(rx.State):
    got: str = ""
    n: int = 0
    files: list[str] = []

    @rx.event
    def inc(self):
        self.n += 1

    @rx.event
    def take(self, value: str):
        self.got = f"take:{len(value)}:{len(value.encode())}"
        flog("big", what="take", chars=len(value), bytes=len(value.encode()))

    @rx.event
    def submit(self, form_data: dict[str, Any]):
        blob = form_data.get("blob", "")
        self.got = f"submit:{len(blob)}:{len(blob.encode()) if isinstance(blob, str) else -1}"
        flog("big", what="submit", chars=len(blob))

    @rx.event
    def pasted(self, data: list[tuple[str, str]]):
        self.got = "paste:" + ",".join(f"{m}={len(v)}" for m, v in data)
        flog("big", what="paste", sizes=[len(v) for _, v in data])

    @rx.event
    def chain_big(self):
        # inc, then a script whose callback is oversized, then inc again
        return [
            BigState.inc,
            rx.call_script("window.__mk()", callback=BigState.take),
            BigState.inc,
        ]

    @rx.event
    async def upload(self, files: list[rx.UploadFile]):
        out = []
        for f in files:
            data = await f.read()
            out.append(f"{f.name}={len(data)}")
        self.files = out
        self.got = "upload:" + ",".join(out)
        flog("big", what="upload", files=out)

    @rx.event(background=True)
    async def await_big(self):
        try:
            v = await rx.call_script("window.__mk()", timeout=5)
            r = f"await:{len(v)}"
        except Exception as e:
            r = f"await-exc:{type(e).__name__}:{str(e)[:200]}"
        async with self:
            self.got = r


def big_page():
    return rx.vstack(
        rx.heading("big"),
        rx.text(BigState.got, id="got"),
        rx.text(BigState.n, id="n"),
        rx.button("inc", id="inc", on_click=BigState.inc),
        rx.button("script", id="script", on_click=rx.call_script("window.__mk()", callback=BigState.take)),
        rx.button("chain_big", id="chain_big", on_click=BigState.chain_big),
        rx.button("await_big", id="await_big", on_click=BigState.await_big),
        rx.el.form(
            rx.el.textarea(name="blob", id="blob"),
            rx.el.button("send", type="submit", id="send"),
            on_submit=BigState.submit,
            id="form",
        ),
        rx.clipboard(on_paste=BigState.pasted),
        rx.upload(rx.text("drop"), id="up"),
        rx.button("upload", id="do_upload", on_click=BigState.upload(rx.upload_files(upload_id="up"))),
    )


class MountState(rx.State):
    mounts: int = 0
    loads: int = 0
    note: str = ""

    @rx.event
    def mounted(self):
        self.mounts += 1
        flog("mount", what="mounted", tok=self.router.session.client_token, mounts=self.mounts)

    @rx.event
    def loaded(self):
        self.loads += 1
        flog("mount", what="loaded", tok=self.router.session.client_token, loads=self.loads)

    @rx.event
    def poke(self):
        self.note = f"poke mounts={self.mounts} loads={self.loads}"


def mount_page():
    return rx.vstack(
        rx.heading("mount"),
        rx.box(
            rx.text(MountState.mounts, id="mounts"),
            on_mount=MountState.mounted,
        ),
        rx.text(MountState.loads, id="loads"),
        rx.text(MountState.note, id="note"),
        rx.text(MountState.router.session.client_token, id="tok"),
        rx.button("poke", id="poke", on_click=MountState.poke),
    )


class FilteredState(rx.State):
    """EVT-06: a cache=False var withheld from the delta by a get_delta override."""

    ticks: int = 0
    gate: bool = False

    @rx.var(cache=False)
    def secret(self) -> str:
        return f"secret-{self.ticks}"

    @rx.event
    def tick(self):
        self.ticks += 1

    @rx.event
    def open_gate(self):
        self.gate = True

    @rx.event
    def close_gate(self):
        self.gate = False


_orig_get_delta = FilteredState.get_delta


def _withholding_get_delta(self):
    delta = _orig_get_delta(self)
    if self.gate:
        return delta
    out = {}
    for name, sub in delta.items():
        kept = {}
        for k, v in sub.items():
            if k.startswith("secret"):
                if asyncio.iscoroutine(v):
                    v.close()
                continue
            kept[k] = v
        if kept:
            out[name] = kept
    return out


# a `def get_delta` in the class body is refused (EventHandlerShadowsBuiltInStateMethodError), so patch it in
FilteredState.get_delta = _withholding_get_delta


def filtered_page():
    return rx.vstack(
        rx.heading("filtered"),
        rx.text(FilteredState.ticks, id="ticks"),
        rx.text(FilteredState.gate.to_string(), id="gate"),
        rx.text(FilteredState.secret, id="secret"),
        rx.button("tick", id="tick", on_click=FilteredState.tick),
        rx.button("open", id="open", on_click=FilteredState.open_gate),
        rx.button("close", id="close", on_click=FilteredState.close_gate),
    )


class CoState(rx.State):
    """#8276: forgotten awaits and raising computed vars next to async computed vars."""

    n: int = 0
    msg: str = ""
    explode: bool = False

    @rx.var
    async def a_async(self) -> str:
        await asyncio.sleep(0)
        return f"a{self.n}"

    @rx.var
    def b_raises(self) -> str:
        if self.explode:
            raise RuntimeError("computed boom")
        return f"b{self.n}"

    @rx.var
    async def c_async_raises(self) -> str:
        await asyncio.sleep(0.01)
        if self.n == 7:
            raise RuntimeError("async computed boom")
        return f"c{self.n}"

    @rx.event
    async def forgot_return(self):
        return asyncio.sleep(1)

    @rx.event
    async def forgot_yield(self):
        yield asyncio.sleep(1)

    @rx.event
    def bump(self):
        self.n += 1

    @rx.event
    def set7(self):
        self.n = 7

    @rx.event
    def arm(self):
        self.explode = True
        self.n += 1

    @rx.event
    def disarm(self):
        self.explode = False
        self.n += 1

    @rx.event
    def do_repr(self):
        self.msg = f"repr-len:{len(repr(self)) > 0}"


def co_page():
    return rx.vstack(
        rx.heading("co"),
        rx.text(CoState.n, id="n"),
        rx.text(CoState.a_async, id="a"),
        rx.text(CoState.b_raises, id="b"),
        rx.text(CoState.c_async_raises, id="c"),
        rx.text(CoState.msg, id="msg"),
        *[
            rx.button(name, id=name, on_click=getattr(CoState, name))
            for name in ["forgot_return", "forgot_yield", "bump", "set7", "arm", "disarm", "do_repr"]
        ],
    )


def index():
    return rx.vstack(
        rx.heading("evlock " + ("new" if NEW else "prev")),
        *[rx.link(p, href="/" + p, id="nav_" + p) for p in ["lock", "disc", "click", "big", "mount", "filtered", "co"]],
    )


def fe_handler(exception: Exception) -> None:
    exc = exception
    flog("fe_exc", msg=str(exc)[:600])
    print(f"[fe_handler] {str(exc)[:300]}", flush=True)


app = rx.App(frontend_exception_handler=fe_handler)
app.add_page(index, route="/")
app.add_page(lock_page, route="/lock")
if NEW:
    app.add_page(disc_page, route="/disc")
app.add_page(click_page, route="/click")
app.add_page(big_page, route="/big")
app.add_page(mount_page, route="/mount", on_load=MountState.loaded)
app.add_page(filtered_page, route="/filtered")
app.add_page(co_page, route="/co")
