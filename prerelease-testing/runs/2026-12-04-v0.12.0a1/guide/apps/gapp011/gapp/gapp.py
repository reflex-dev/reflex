import asyncio
import reflex as rx
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
try:
    from reflex_base.session import SessionToken
except ImportError:
    SessionToken = None

assert "/envs/" in rx.__file__


class GuideState(rx.State):
    message: str = "none"
    progress: int = 0
    err: str = ""
    other_token: str = ""

    files: list[str] = []
    counter: int = 0

    @rx.event
    def inc(self):
        self.counter += 1

    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        for f in files:
            self.files.append(f.name)

    @rx.event
    def set_other(self, v: str):
        self.other_token = v

    @rx.event(background=True)
    async def bg_write_outside(self):
        try:
            self.progress = 99
        except Exception as e:
            async with self:
                self.err = f"{type(e).__module__}.{type(e).__name__}: {e}"

    @rx.event
    async def broadcast(self):
        # broadcast from an event handler to another client's token
        try:
            async with app.modify_state(rx.BaseStateToken(ident=self.other_token, cls=GuideState)) as root:
                s = await root.get_state(GuideState)
                s.message = "broadcast-no-system"
            self.err = "broadcast without SYSTEM: allowed"
        except Exception as e:
            self.err = f"broadcast: {type(e).__module__}.{type(e).__name__}: {e}"

    @rx.event
    async def broadcast_system(self):
        async with app.modify_state(rx.BaseStateToken(ident=self.other_token, cls=GuideState), session_token=SessionToken.SYSTEM) as root:
            s = await root.get_state(GuideState)
            s.message = "broadcast-system"
        self.err = "broadcast with SYSTEM: ok"


def index():
    return rx.vstack(
        rx.text("message: ", GuideState.message, id="message"),
        rx.text("progress: ", GuideState.progress, id="progress"),
        rx.text("err: ", GuideState.err, id="err"),
        rx.input(id="other", on_change=GuideState.set_other),
        rx.text("counter: ", GuideState.counter, id="counter"),
        rx.button("inc", on_click=GuideState.inc, id="inc"),
        rx.upload(rx.text("drop"), id="up"),
        rx.button("upload", on_click=GuideState.handle_upload(rx.upload_files(upload_id="up")), id="dou"),
        rx.text("files: ", GuideState.files.join(","), id="files"),
        rx.button("bg", on_click=GuideState.bg_write_outside, id="bg"),
        rx.button("broadcast", on_click=GuideState.broadcast, id="bc"),
        rx.button("broadcast_system", on_click=GuideState.broadcast_system, id="bcs"),
    )


async def poke(request):
    token = request.query_params["token"]; system = int(request.query_params.get("system", "0"))
    kw = {"session_token": SessionToken.SYSTEM} if system else {}
    try:
        async with app.modify_state(rx.BaseStateToken(ident=token, cls=GuideState), **kw) as root:
            s = await root.get_state(GuideState)
            s.message = f"poked system={system}"
        return JSONResponse({"ok": True})
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"{type(e).__module__}.{type(e).__name__}: {e}"})


api = Starlette(routes=[Route("/api/poke", poke)])


app = rx.App(api_transformer=api)
app.add_page(index)
