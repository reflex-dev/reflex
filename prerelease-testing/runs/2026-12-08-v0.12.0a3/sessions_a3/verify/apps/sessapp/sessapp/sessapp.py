"""Sessions QA app: counter, note, bg task, second page, API routes touching state."""

import asyncio
import os
import threading
import traceback

import reflex as rx

assert os.environ.get("QA_VENV", "/qa/envs/") in rx.__file__, rx.__file__
print("QA-APP reflex from", rx.__file__, flush=True)
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

try:  # 0.12 only
    from reflex_base.session import SessionToken
except ImportError:  # 0.11.0 baseline
    SessionToken = None

RESULTS: dict[str, object] = {}


class S(rx.State):
    count: int = 0
    note: str = ""
    msg: str = ""
    ticks: int = 0
    pid: int = 0
    message: str = ""

    @rx.event
    def inc(self):
        self.count += 1
        self.pid = os.getpid()

    @rx.event
    def set_note(self, value: str):
        self.note = value

    @rx.event
    def whoami(self):
        self.pid = os.getpid()

    uploaded: str = ""

    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        names = []
        for f in files:
            data = await f.read()
            names.append(f"{f.name}:{len(data)}")
        self.uploaded = ",".join(names)

    @rx.event(background=True)
    async def bg_exec(self):
        """#8141 realism: blocking work in run_in_executor, then app.modify_state for its own token (no session passed)."""
        import time as _t
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, _t.sleep, 0.3)
        await rx.run_in_thread(lambda: _t.sleep(0.2))
        tok = self.router.session.client_token
        try:
            async with app.modify_state(rx.BaseStateToken(ident=tok, cls=S)) as root:
                st = await root.get_state(S)
                st.msg = "bg_exec-ok"
        except Exception as e:  # noqa: BLE001
            async with self:
                self.msg = f"bg_exec-ERR {type(e).__name__}: {e}"

    @rx.event(background=True)
    async def bg_exec_inner(self):
        """Executor thread itself schedules app.modify_state onto the loop (documented to raise on a2)."""
        loop = asyncio.get_running_loop()
        tok = self.router.session.client_token

        async def poke():
            async with app.modify_state(rx.BaseStateToken(ident=tok, cls=S)) as root:
                st = await root.get_state(S)
                st.msg = "bg_exec_inner-ok"

        def blocking():
            return asyncio.run_coroutine_threadsafe(poke(), loop).result(10)

        try:
            await loop.run_in_executor(None, blocking)
        except Exception as e:  # noqa: BLE001
            async with self:
                self.msg = f"bg_exec_inner-ERR {type(e).__name__}: {e}"

    @rx.event(background=True)
    async def bg_exec_inner_session(self):
        """Documented fix: pass the event's session into the executor."""
        from reflex_base.event.context import EventContext
        loop = asyncio.get_running_loop()
        tok = self.router.session.client_token
        sess = EventContext.get().session_token

        async def poke():
            async with app.modify_state(rx.BaseStateToken(ident=tok, cls=S), session_token=sess) as root:
                st = await root.get_state(S)
                st.msg = "bg_exec_inner_session-ok"

        try:
            await loop.run_in_executor(None, lambda: asyncio.run_coroutine_threadsafe(poke(), loop).result(10))
        except Exception as e:  # noqa: BLE001
            async with self:
                self.msg = f"bg_exec_inner_session-ERR {type(e).__name__}: {e}"

    @rx.event(background=True)
    async def tick(self):
        for _ in range(5):
            await asyncio.sleep(0.5)
            async with self:
                self.ticks += 1


class Room(rx.SharedState):
    n: int = 0

    @rx.event
    async def link(self):
        await self._link_to("qa-room")

    @rx.event
    def bump(self):
        self.n += 1


def index():
    return rx.vstack(
        rx.heading("Sessions QA"),
        rx.hstack(rx.text("count:"), rx.text(S.count, id="count")),
        rx.hstack(rx.text("note:"), rx.text(S.note, id="note")),
        rx.hstack(rx.text("msg:"), rx.text(S.msg, id="msg")),
        rx.hstack(rx.text("ticks:"), rx.text(S.ticks, id="ticks")),
        rx.hstack(rx.text("pid:"), rx.text(S.pid, id="pid")),
        rx.button("inc", on_click=S.inc, id="inc"),
        rx.input(value=S.note, on_change=S.set_note, id="noteinput"),
        rx.button("tick", on_click=S.tick, id="tick"),
        rx.link("other", href="/other", id="tolink"),
        rx.upload(rx.text("drop"), id="up1"),
        rx.button("send", on_click=S.handle_upload(rx.upload_files(upload_id="up1")), id="send"),
        rx.text(S.uploaded, id="uploaded"),
        rx.button("bg_exec", on_click=S.bg_exec, id="bg_exec"),
        rx.button("bg_exec_inner", on_click=S.bg_exec_inner, id="bg_exec_inner"),
        rx.button("bg_exec_inner_session", on_click=S.bg_exec_inner_session, id="bg_exec_inner_session"),
        rx.text(S.message, id="message"),
        rx.hstack(rx.text("room:"), rx.text(Room.n, id="room")),
        rx.button("link", on_click=Room.link, id="rlink"),
        rx.button("bump", on_click=Room.bump, id="rbump"),
    )


def other():
    return rx.vstack(
        rx.hstack(rx.text("other count:"), rx.text(S.count, id="ocount")),
        rx.button("inc", on_click=S.inc, id="oinc"),
        rx.link("home", href="/", id="home"),
    )




async def _poke(token: str, mode: str, label: str):
    kwargs = {}
    if mode == "system":
        kwargs["session_token"] = SessionToken.SYSTEM
    async with app.modify_state(rx.BaseStateToken(ident=token, cls=S), **kwargs) as root:
        st = await root.get_state(S)
        st.msg = label
        return st.count


def _err(e):
    return {"ok": False, "type": f"{type(e).__module__}.{type(e).__name__}", "err": str(e)}


async def poke(request: Request):
    """Catch and report what modify_state raises."""
    token = request.query_params["token"]
    mode = request.query_params.get("mode", "default")
    try:
        count = await _poke(token, mode, f"poked-{mode}")
    except Exception as e:  # noqa: BLE001
        return JSONResponse(_err(e), status_code=500)
    return JSONResponse({"ok": True, "count": count})


async def poke_raw(request: Request):
    """Let the framework handle whatever modify_state raises."""
    token = request.query_params["token"]
    mode = request.query_params.get("mode", "default")
    count = await _poke(token, mode, f"raw-{mode}")
    return JSONResponse({"ok": True, "count": count})


async def webhook(request: Request):
    """Webhook style: hand off to a plain thread that schedules onto the main loop."""
    token = request.query_params["token"]
    mode = request.query_params.get("mode", "default")
    loop = asyncio.get_running_loop()
    key = f"{token[:8]}-{mode}"

    def worker():
        fut = asyncio.run_coroutine_threadsafe(_poke(token, mode, f"webhook-{mode}"), loop)
        try:
            RESULTS[key] = {"ok": True, "count": fut.result(10)}
        except Exception as e:  # noqa: BLE001
            RESULTS[key] = {**_err(e), "tb": traceback.format_exc()[-600:]}

    threading.Thread(target=worker, daemon=True).start()
    return JSONResponse({"queued": key})


async def result(request: Request):
    return JSONResponse(RESULTS.get(request.query_params["key"], {"pending": True}))


async def guide_example(request: Request):
    """The sessions guide's server-side example, verbatim inside a route."""
    from reflex_base.session import SessionToken

    client_token = request.query_params["client_token"]
    MyState = S
    async with app.modify_state(
        rx.BaseStateToken(ident=client_token, cls=MyState),
        session_token=SessionToken.SYSTEM,
    ) as root_state:
        state = await root_state.get_state(MyState)
        state.message = "Server maintenance starts soon"
    return JSONResponse({"ok": True})


async def headers(request: Request):
    """Echo what app code sees of the cookie header (guide: session cookie removed)."""
    return JSONResponse({"cookie": request.headers.get("cookie")})




async def variants(request: Request):
    """VERIFIER: other ways of leaving the request: which ones keep enforcement."""
    import concurrent.futures
    import contextvars

    token = request.query_params["token"]
    how = request.query_params["how"]
    loop = asyncio.get_running_loop()
    label = f"var-{how}"

    async def run():
        try:
            return {"ok": True, "count": await _poke(token, "default", label)}
        except Exception as e:  # noqa: BLE001
            return _err(e)

    if how == "create_task":
        out = await asyncio.create_task(run())
    elif how == "to_thread":
        out = await asyncio.to_thread(lambda: asyncio.run_coroutine_threadsafe(run(), loop).result(10))
    elif how == "executor":
        out = await loop.run_in_executor(None, lambda: asyncio.run_coroutine_threadsafe(run(), loop).result(10))
    elif how == "thread_ctxcopy":
        ctx = contextvars.copy_context()
        fut = concurrent.futures.Future()
        def w():
            fut.set_result(ctx.run(lambda: asyncio.run_coroutine_threadsafe(run(), loop).result(10)))
        threading.Thread(target=w, daemon=True).start()
        out = await asyncio.wrap_future(fut)
    elif how == "thread":
        fut = concurrent.futures.Future()
        def w():
            fut.set_result(asyncio.run_coroutine_threadsafe(run(), loop).result(10))
        threading.Thread(target=w, daemon=True).start()
        out = await asyncio.wrap_future(fut)
    elif how == "call_soon_threadsafe_from_thread":
        fut = concurrent.futures.Future()
        def w():
            def cb():
                t = asyncio.ensure_future(run())
                t.add_done_callback(lambda t: fut.set_result(t.result()))
            loop.call_soon_threadsafe(cb)
        threading.Thread(target=w, daemon=True).start()
        out = await asyncio.wrap_future(fut)
    else:
        out = {"bad": how}
    return JSONResponse(out)


LIFESPAN_JOBS: list = []


async def lifespan_worker():
    """Lifespan task: run queued modify_state jobs without session_token in various ways."""
    loop = asyncio.get_running_loop()
    while True:
        await asyncio.sleep(0.2)
        while LIFESPAN_JOBS:
            token, how, key = LIFESPAN_JOBS.pop(0)

            async def run(token=token, how=how):
                try:
                    return {"ok": True, "count": await _poke(token, "default", f"ls-{how}")}
                except Exception as e:  # noqa: BLE001
                    return _err(e)

            if how == "room":
                try:
                    out = {"ok": True, "n": await _room("ls")}
                except Exception as e:  # noqa: BLE001
                    out = _err(e)
            elif how == "direct":
                out = await run()
            elif how == "create_task":
                out = await asyncio.create_task(run())
            elif how == "to_thread":
                out = await asyncio.to_thread(lambda: asyncio.run_coroutine_threadsafe(run(), loop).result(10))
            elif how == "thread":
                import concurrent.futures
                fut = concurrent.futures.Future()
                threading.Thread(target=lambda: fut.set_result(asyncio.run_coroutine_threadsafe(run(), loop).result(10)), daemon=True).start()
                out = await asyncio.wrap_future(fut)
            else:
                out = {"bad": how}
            RESULTS[key] = out


async def _room(label, **kw):
    async with app.modify_state(rx.BaseStateToken(ident="qa-room", cls=Room), **kw) as root:
        st = await root.get_state(Room)
        st.n += 100
        return st.n


async def room_bump(request: Request):
    """Bump the shared room from: request (cookie session) | thread_system | thread_none | lifespan."""
    import concurrent.futures
    how = request.query_params["how"]
    loop = asyncio.get_running_loop()

    async def run(**kw):
        try:
            return {"ok": True, "n": await _room(how, **kw)}
        except Exception as e:  # noqa: BLE001
            return _err(e)

    if how == "request":
        out = await run()
    elif how == "request_system":
        out = await run(session_token=SessionToken.SYSTEM)
    elif how in ("thread_system", "thread_none"):
        kw = {"session_token": SessionToken.SYSTEM} if how == "thread_system" and SessionToken else {}
        fut = concurrent.futures.Future()
        threading.Thread(target=lambda: fut.set_result(asyncio.run_coroutine_threadsafe(run(**kw), loop).result(10)), daemon=True).start()
        out = await asyncio.wrap_future(fut)
    elif how == "lifespan":
        LIFESPAN_JOBS.append(("__room__", "room", "room-ls"))
        RESULTS.pop("room-ls", None)
        for _ in range(50):
            await asyncio.sleep(0.1)
            if "room-ls" in RESULTS:
                break
        out = RESULTS.get("room-ls", {"pending": True})
    else:
        out = {"bad": how}
    return JSONResponse(out)


async def lifespan(request: Request):
    token = request.query_params["token"]
    how = request.query_params["how"]
    key = f"ls-{how}-{token[:8]}"
    LIFESPAN_JOBS.append((token, how, key))
    for _ in range(50):
        await asyncio.sleep(0.1)
        if key in RESULTS:
            return JSONResponse(RESULTS[key])
    return JSONResponse({"pending": True})


async def pool(request: Request):
    """API route that hands off to a thread pool; pass=none|session|system."""
    import concurrent.futures
    token = request.query_params["token"]
    how = request.query_params.get("pass", "none")
    loop = asyncio.get_running_loop()
    kwargs = {}
    if how == "system":
        kwargs["session_token"] = SessionToken.SYSTEM
    elif how == "session":
        from reflex_base.event.context import EventContext
        kwargs["session_token"] = EventContext.get().session_token

    async def run():
        try:
            async with app.modify_state(rx.BaseStateToken(ident=token, cls=S), **kwargs) as root:
                st = await root.get_state(S)
                st.msg = f"pool-{how}"
                return {"ok": True, "count": st.count}
        except Exception as e:  # noqa: BLE001
            return _err(e)

    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        out = await loop.run_in_executor(ex, lambda: asyncio.run_coroutine_threadsafe(run(), loop).result(10))
    return JSONResponse(out)


async def ctxinfo(request: Request):
    """What session does an API route see?"""
    try:
        from reflex_base.event.context import EventContext
        s = EventContext.get().session_token
        return JSONResponse({"session": None if s is None else ("SYSTEM" if s is SessionToken.SYSTEM else s.id), "scope_session": None if request.scope.get("reflex.session") is None else request.scope["reflex.session"].id})
    except Exception as e:  # noqa: BLE001
        return JSONResponse(_err(e))


async def rxe_like(request: Request):
    """Verbatim shape of reflex-enterprise 0.9.15 ag_grid/wrapper.py get_data: GET, client token from the
    X-Reflex-Client-Token header, app.modify_state(token) with the request's own session."""
    try:
        client_token = request.headers["X-Reflex-Client-Token"]
    except KeyError:
        return JSONResponse([])
    token = rx.BaseStateToken(ident=client_token, cls=S)
    async with app.modify_state(token) as _state:
        s_instance = await _state.get_state(S)
        return JSONResponse({"rows": s_instance.count})


import contextlib

ST_JOBS: list = []


async def _st_worker():
    while True:
        await asyncio.sleep(0.2)
        while ST_JOBS:
            token, key = ST_JOBS.pop(0)
            try:
                RESULTS[key] = {"ok": True, "count": await _poke(token, "default", "st-lifespan")}
            except Exception as e:  # noqa: BLE001
                RESULTS[key] = _err(e)


@contextlib.asynccontextmanager
async def api_lifespan(_app):
    """The api_transformer's own Starlette lifespan, starting a background task."""
    t = asyncio.create_task(_st_worker())
    try:
        yield
    finally:
        t.cancel()


async def st_lifespan(request: Request):
    token = request.query_params["token"]
    key = f"st-{token[:8]}"
    ST_JOBS.append((token, key))
    for _ in range(50):
        await asyncio.sleep(0.1)
        if key in RESULTS:
            return JSONResponse(RESULTS[key])
    return JSONResponse({"pending": True})


# ---- a3 probes (#8170 attack surface) ----
import concurrent.futures as _cf
import contextvars as _cv
import logging as _logging

QA_RID = _cv.ContextVar("qa_request_id", default=None)
SHARED_POOL = _cf.ThreadPoolExecutor(1, thread_name_prefix="qa-shared")  # module-level, workers made lazily on first submit
_qa_log = _logging.getLogger("qa.ctx")


class _RidFilter(_logging.Filter):
    """logging-style contextvar consumer: stamps the request id on every record."""

    def filter(self, record):
        record.qa_rid = QA_RID.get()
        return True


_qa_log.addFilter(_RidFilter())


def _ctx_report():
    from reflex_base.event.context import EventContext

    ev = EventContext._context_var.get(None)
    rec = _qa_log.makeRecord("qa.ctx", 30, __file__, 0, "probe", (), None)
    _RidFilter().filter(rec)
    return {
        "rid": QA_RID.get(),
        "log_rid": rec.qa_rid,
        "event_ctx": ev is not None,
        "session": None if ev is None or ev.session_token is None else ("SYSTEM" if ev.session_token is SessionToken.SYSTEM else ev.session_token.id[:8]),
        "thread": threading.current_thread().name,
    }


async def a3probe(request: Request):
    """how = timer | nested_thread | shared_pool | to_thread | thread_ctx_param | nested_in_ctx_param |
    call_soon_nested | anyio | ctx (what a plain thread sees) | ctx_pool | ctx_timer | ctx_nested | start_impl"""
    token = request.query_params.get("token", "")
    how = request.query_params["how"]
    QA_RID.set(request.query_params.get("rid", "rid-" + how))
    loop = asyncio.get_running_loop()

    async def run():
        try:
            return {"ok": True, "count": await _poke(token, "default", f"a3-{how}")}
        except Exception as e:  # noqa: BLE001
            return _err(e)

    def blocking():
        return asyncio.run_coroutine_threadsafe(run(), loop).result(10)

    def in_thread(fn, *, nested=False, timer=False, **kw):
        fut = _cf.Future()

        def target():
            try:
                if nested:
                    threading.Thread(target=lambda: fut.set_result(fn()), daemon=True).start()
                else:
                    fut.set_result(fn())
            except Exception as e:  # noqa: BLE001
                fut.set_result({"thread_err": repr(e)})

        if timer:
            threading.Timer(0.01, target).start()
        else:
            threading.Thread(target=target, daemon=True, **kw).start()
        return asyncio.wrap_future(fut)

    if how == "timer":
        out = await in_thread(blocking, timer=True)
    elif how == "nested_thread":
        out = await in_thread(blocking, nested=True)
    elif how == "shared_pool":
        out = await loop.run_in_executor(SHARED_POOL, blocking)
    elif how == "to_thread":
        out = await asyncio.to_thread(blocking)
    elif how == "thread_ctx_param":
        out = await in_thread(blocking, context=_cv.copy_context())
    elif how == "nested_in_ctx_param":
        out = await in_thread(blocking, nested=True, context=_cv.copy_context())
    elif how == "call_soon_nested":
        fut = _cf.Future()

        def outer():
            def inner():
                def cb():
                    t = asyncio.ensure_future(run())
                    t.add_done_callback(lambda t: fut.set_result(t.result()))
                loop.call_soon_threadsafe(cb)
            threading.Thread(target=inner, daemon=True).start()
        threading.Thread(target=outer, daemon=True).start()
        out = await asyncio.wrap_future(fut)
    elif how == "anyio":
        import anyio.to_thread
        out = await anyio.to_thread.run_sync(blocking)
    elif how == "ctx":
        out = await in_thread(_ctx_report)
    elif how == "ctx_pool":
        out = await loop.run_in_executor(SHARED_POOL, _ctx_report)
    elif how == "ctx_timer":
        out = await in_thread(_ctx_report, timer=True)
    elif how == "ctx_nested":
        out = await in_thread(_ctx_report, nested=True)
    elif how == "ctx_to_thread":
        out = await asyncio.to_thread(_ctx_report)
    elif how == "ctx_here":
        out = _ctx_report()
    elif how == "start_impl":
        import sys as _sys
        out = {"Thread.start": threading.Thread.start.__qualname__, "module": threading.Thread.start.__module__,
               "inherit_flag": getattr(_sys.flags, "thread_inherit_context", None), "python": _sys.version.split()[0],
               "gil_enabled": getattr(_sys, "_is_gil_enabled", lambda: True)()}
    else:
        out = {"bad": how}
    return JSONResponse(out)


def sync_route(request: Request):
    """A plain (sync) Starlette endpoint: runs in anyio's threadpool with a copy of the request context."""
    token = request.query_params["token"]
    import anyio.from_thread

    async def run():
        try:
            return {"ok": True, "count": await _poke(token, "default", "a3-sync_route")}
        except Exception as e:  # noqa: BLE001
            return _err(e)
    return JSONResponse(anyio.from_thread.run(run))



# ---- VERIFIER bypass probes (not in the explorer's list) ----
import multiprocessing.pool as _mpp

_MP_POOL = None  # stdlib queue-based worker pool (multiprocessing.dummy / ThreadPool), created lazily by the first request
WARM_POOL = _cf.ThreadPoolExecutor(1, thread_name_prefix="qa-warm")
WARM_POOL.submit(lambda: None).result()  # worker thread created at import time, before any request


async def vbypass(request: Request):
    """how = mp_pool (ThreadPool made lazily inside the first caller's request, reused later) |
    warm_executor (run_in_executor on an executor whose worker was made at import) | mp_ctx (what an mp worker sees)"""
    global _MP_POOL
    token = request.query_params.get("token", "")
    how = request.query_params["how"]
    loop = asyncio.get_running_loop()

    async def run():
        try:
            return {"ok": True, "count": await _poke(token, "default", f"vb-{how}")}
        except Exception as e:  # noqa: BLE001
            return _err(e)

    def blocking():
        return asyncio.run_coroutine_threadsafe(run(), loop).result(10)

    if how in ("mp_pool", "mp_ctx"):
        if _MP_POOL is None:
            _MP_POOL = _mpp.ThreadPool(1)
        fut = _cf.Future()
        _MP_POOL.apply_async(blocking if how == "mp_pool" else _ctx_report, callback=fut.set_result,
                             error_callback=lambda e: fut.set_result({"pool_err": repr(e)}))
        out = await asyncio.wrap_future(fut)
    elif how == "warm_executor":
        out = await loop.run_in_executor(WARM_POOL, blocking)
    else:
        out = {"bad": how}
    return JSONResponse(out)



async def seen(request: Request):
    """VERIFIER: what the backend sees of the request (Starlette request.url is what _trusted_origin compares)."""
    return JSONResponse({"url": str(request.url), "url_host": request.url.hostname, "url_port": request.url.port, "url_scheme": request.url.scheme,
                         "headers": {k: v for k, v in request.headers.items() if k.lower() in ("host", "origin", "x-forwarded-host", "x-forwarded-proto", "x-forwarded-for", "x-forwarded-port", "forwarded")}})



api = Starlette(lifespan=api_lifespan, 
    routes=[
        Route("/api/poke", poke),
        Route("/api/poke_raw", poke_raw),
        Route("/api/webhook", webhook, methods=["POST"]),
        Route("/api/result", result),
        Route("/api/guide_example", guide_example),
        Route("/api/headers", headers),
        Route("/api/variants", variants),
        Route("/api/lifespan", lifespan),
        Route("/api/room_bump", room_bump),
        Route("/api/st_lifespan", st_lifespan),
        Route("/api/rxe_like", rxe_like, methods=["GET", "POST"]),
        Route("/api/pool", pool),
        Route("/api/ctxinfo", ctxinfo, methods=["GET", "POST"]),
        Route("/api/a3probe", a3probe),
        Route("/api/sync_route", sync_route),
        Route("/api/vbypass", vbypass),
        Route("/api/seen", seen, methods=["GET", "POST"]),
    ]
)

app = rx.App(api_transformer=api)
app.register_lifespan_task(lifespan_worker)
app.add_page(index, route="/")
app.add_page(other, route="/other")
