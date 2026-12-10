"""Backend probe: modify_state from a route, a plain thread, an executor and a lifespan task."""

import asyncio
import contextvars
import threading

from reflex_base.session import SessionToken
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

import reflex as rx

RESULTS: dict[str, object] = {}


class S(rx.State):
    msg: str = ""


async def _poke(token: str, label: str, system: bool):
    kwargs = {"session_token": SessionToken.SYSTEM} if system else {}
    async with app.modify_state(rx.BaseStateToken(ident=token, cls=S), **kwargs) as root:
        (await root.get_state(S)).msg = label
    return "ok"


def _outcome(fut):
    try:
        return fut.result(10)
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"


async def variants(request: Request):
    token = request.query_params["token"]
    how = request.query_params["how"]
    system = request.query_params.get("system") == "1"
    loop = asyncio.get_running_loop()
    if how == "route":
        try:
            return JSONResponse({how: await _poke(token, how, system)})
        except Exception as e:  # noqa: BLE001
            return JSONResponse({how: f"{type(e).__name__}: {e}"})
    if how == "thread":
        out = {}

        def worker():
            out[how] = _outcome(asyncio.run_coroutine_threadsafe(_poke(token, how, system), loop))

        t = threading.Thread(target=worker)
        t.start()
        await asyncio.to_thread(t.join)
        return JSONResponse(out)
    if how == "executor":
        fut = await loop.run_in_executor(
            None, asyncio.run_coroutine_threadsafe, _poke(token, how, system), loop
        )
        return JSONResponse({how: await asyncio.to_thread(_outcome, fut)})
    if how == "to_thread":
        fut = await asyncio.to_thread(asyncio.run_coroutine_threadsafe, _poke(token, how, system), loop)
        return JSONResponse({how: await asyncio.to_thread(_outcome, fut)})
    return JSONResponse({"error": how}, status_code=400)


async def lifespan_result(request: Request):
    return JSONResponse(RESULTS)


LIFESPAN_TOKENS: asyncio.Queue | None = None


async def queue_lifespan(request: Request):
    LIFESPAN_TOKENS.put_nowait(request.query_params["token"])
    await asyncio.sleep(0.5)
    return JSONResponse(RESULTS)


async def lifespan_worker():
    global LIFESPAN_TOKENS
    LIFESPAN_TOKENS = asyncio.Queue()
    while True:
        token = await LIFESPAN_TOKENS.get()
        try:
            RESULTS["lifespan"] = await _poke(token, "lifespan", False)
        except Exception as e:  # noqa: BLE001
            RESULTS["lifespan"] = f"{type(e).__name__}: {e}"


api = Starlette(routes=[
    Route("/probe/variants", variants),
    Route("/probe/lifespan", queue_lifespan),
])


def index():
    return rx.text(S.msg)


app = rx.App(api_transformer=api)
app.add_page(index)
app.register_lifespan_task(lifespan_worker)
