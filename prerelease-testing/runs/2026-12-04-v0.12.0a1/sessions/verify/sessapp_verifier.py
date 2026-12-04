"""Sessions QA app: counter, note, bg task, second page, API routes touching state."""

import asyncio
import os
import threading
import traceback

import reflex as rx

assert "/envs/" in rx.__file__, rx.__file__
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
    async def tick(self):
        for _ in range(5):
            await asyncio.sleep(0.5)
            async with self:
                self.ticks += 1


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


api = Starlette(
    routes=[
        Route("/api/poke", poke),
        Route("/api/poke_raw", poke_raw),
        Route("/api/webhook", webhook, methods=["POST"]),
        Route("/api/result", result),
        Route("/api/guide_example", guide_example),
        Route("/api/headers", headers),
        Route("/api/variants", variants),
    ]
)

app = rx.App(api_transformer=api)
app.add_page(index, route="/")
app.add_page(other, route="/other")
