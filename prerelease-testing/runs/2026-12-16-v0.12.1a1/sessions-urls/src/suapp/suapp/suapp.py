"""sessions-urls QA app: backend_url, rx.download / rx.redirect resolution, uploads, session basics."""

import asyncio
import os

import reflex as rx

assert "/envs/" in rx.__file__, rx.__file__  # a published venv, never a checkout
if os.environ.get("EXPECT_VENV"):
    assert f"/envs/{os.environ['EXPECT_VENV']}/" in rx.__file__, rx.__file__
print("QA-APP reflex from", rx.__file__, flush=True)

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

HAS_BU = "backend_url" in getattr(rx.State.router.session, "__dataclass_fields__", {}) or hasattr(
    __import__("reflex.istate.data", fromlist=["SessionData"]).SessionData, "backend_url"
)

up = rx.get_upload_dir()
up.mkdir(parents=True, exist_ok=True)
(up / "hello.txt").write_text("hello\n")
(up / "sp ace.txt").write_text("space\n")


class S(rx.State):
    count: int = 0
    pid: int = 0
    uploaded: str = ""
    seen: str = ""  # what a handler sees of the router
    fname: str = "hello.txt"
    target: str = "/other?from=var"
    loads_index: int = 0
    loads_other: int = 0
    log: list[str] = []

    @rx.event
    def inc(self):
        self.count += 1
        self.pid = os.getpid()

    def _see(self, tag):
        r = self.router
        self.seen = "|".join([
            tag,
            "bu=" + str(getattr(r.session, "backend_url", "<n/a>")),
            "path=" + str(r.url.path),
            "tok=" + ("y" if r.session.client_token else "n"),
            "sid=" + ("y" if r.session.session_id else "n"),
            "host=" + str(r.headers.host),
            "origin=" + str(r.headers.origin),
        ])
        self.log.append(self.seen)

    @rx.event
    def see(self):
        self._see("see")

    @rx.event
    def on_load_index(self):
        self.loads_index += 1
        self.log.append(f"on_load_index path={self.router.url.path}")

    @rx.event
    def on_load_other(self):
        self.loads_other += 1
        self.log.append(f"on_load_other path={self.router.url.path}")

    @rx.event
    def clear_log(self):
        self.log = []

    # downloads returned by handlers
    @rx.event
    def dl_upload(self):
        return rx.download(url=rx.get_upload_url("hello.txt"))

    @rx.event
    def dl_upload_fstr(self):
        return rx.download(url=f"{rx.get_upload_url('hello.txt')}?v=2", filename="renamed.txt")

    @rx.event
    def dl_upload_plus(self):
        return rx.download(url=rx.get_upload_url("hello.txt") + "?v=3")

    @rx.event
    def dl_upload_selfvar(self):
        return rx.download(url=rx.get_upload_url(self.fname))

    @rx.event
    def dl_upload_space(self):
        return rx.download(url=rx.get_upload_url("sp ace.txt"))

    @rx.event
    def dl_upload_classvar(self):
        return rx.download(url=rx.get_upload_url(S.fname))

    @rx.event
    def dl_plain(self):
        return rx.download(url="/_upload/hello.txt")

    @rx.event
    def dl_abs(self):
        return rx.download(url=rx.config.get_config().api_url.rstrip("/") + "/_upload/hello.txt")

    @rx.event
    def dl_data(self):
        return rx.download(data="some data", filename="data.txt")

    @rx.event
    def dl_yield2(self):
        yield rx.download(url=rx.get_upload_url("hello.txt"))
        self.count += 100

    @rx.event(background=True)
    async def dl_bg(self):
        await asyncio.sleep(0.2)
        return rx.download(url=rx.get_upload_url("hello.txt"))

    @rx.event
    def dl_chain(self):
        return S.dl_upload

    # redirects returned by handlers
    @rx.event
    def rd_upload(self):
        return rx.redirect(rx.get_upload_url("hello.txt"))

    @rx.event
    def rd_upload_ext(self):
        return rx.redirect(rx.get_upload_url("hello.txt"), is_external=True)

    @rx.event
    def rd_plain(self):
        return rx.redirect("/other?from=handler")

    @rx.event
    def rd_replace(self):
        return rx.redirect("/other?from=replace", replace=True)

    @rx.event
    def rd_selfvar(self):
        return rx.redirect(self.target)

    @rx.event
    def rd_classvar(self):
        return rx.redirect(S.target)

    @rx.event
    def rd_plain_upload(self):
        return rx.redirect("/_upload/hello.txt")

    # other frontend events carrying an upload url
    @rx.event
    def cs_upload(self):
        return rx.call_script(f"document.getElementById('cs').textContent = {rx.get_upload_url('hello.txt')!s}")

    @rx.event
    def clip_upload(self):
        return rx.set_clipboard(rx.get_upload_url("hello.txt"))

    @rx.event
    def toast_upload(self):
        return rx.toast(rx.get_upload_url("hello.txt"))

    # uploads
    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        names = []
        for f in files:
            data = await f.read()
            names.append(f"{f.name}:{len(data)}")
        self.uploaded = ",".join(names)
        self._see("upload")

    @rx.event
    async def handle_upload_dl(self, files: list[rx.UploadFile]):
        f = files[0]
        data = await f.read()
        (rx.get_upload_dir() / f.name).write_bytes(data)
        self.uploaded = f"{f.name}:{len(data)}"
        self._see("upload_dl")
        return rx.download(url=rx.get_upload_url(f.name))

    @rx.event
    async def handle_upload_rd(self, files: list[rx.UploadFile]):
        f = files[0]
        data = await f.read()
        (rx.get_upload_dir() / f.name).write_bytes(data)
        self.uploaded = f"{f.name}:{len(data)}"
        return rx.redirect(rx.get_upload_url(f.name), is_external=True)

    @rx.event(background=True)
    async def handle_upload_stream(self, chunk_iter: rx.UploadChunkIterator):
        n = 0
        name = ""
        async for chunk in chunk_iter:
            n += len(chunk.data)
            name = chunk.filename
        async with self:
            self.uploaded = f"stream:{name}:{n}"
            self._see("upload_stream")
        return rx.download(url=rx.get_upload_url("hello.txt"))


def row(*btns):
    return rx.hstack(*btns, wrap="wrap")


def b(name, handler):
    return rx.button(name, on_click=handler, id=name, size="1")


def index():
    return rx.vstack(
        rx.heading("sessions-urls QA"),
        rx.hstack(rx.text("count:"), rx.text(S.count, id="count")),
        rx.hstack(rx.text("pid:"), rx.text(S.pid, id="pid")),
        rx.hstack(rx.text("bu:"), rx.text(S.router.session.backend_url if HAS_BU else "<n/a>", id="bu")),
        rx.hstack(rx.text("seen:"), rx.text(S.seen, id="seen")),
        rx.hstack(rx.text("loads:"), rx.text(S.loads_index, id="li"), rx.text(S.loads_other, id="lo")),
        rx.text(S.log.join("\n"), id="log", white_space="pre"),
        rx.text("", id="cs"),
        row(b("inc", S.inc), b("see", S.see), b("clear_log", S.clear_log)),
        row(*[b(n, getattr(S, n)) for n in (
            "dl_upload", "dl_upload_fstr", "dl_upload_plus", "dl_upload_selfvar", "dl_upload_space",
            "dl_upload_classvar", "dl_plain", "dl_abs", "dl_data", "dl_yield2", "dl_bg", "dl_chain")]),
        row(*[b(n, getattr(S, n)) for n in (
            "rd_upload", "rd_upload_ext", "rd_plain", "rd_replace", "rd_selfvar", "rd_classvar", "rd_plain_upload")]),
        row(*[b(n, getattr(S, n)) for n in ("cs_upload", "clip_upload", "toast_upload")]),
        row(
            b("fe_dl_upload", rx.download(url=rx.get_upload_url("hello.txt"))),
            b("fe_dl_statevar", rx.download(url=rx.get_upload_url(S.fname))),
            b("fe_dl_plain", rx.download(url="/_upload/hello.txt")),
            b("fe_dl_data", rx.download(data="fe data", filename="fe.txt")),
            b("fe_rd_var", rx.redirect(S.target)),
            b("fe_rd_fstr", rx.redirect(f"/other?c={S.count}")),
            b("fe_rd_cond", rx.redirect(rx.cond(S.count > 0, "/other?c=pos", "/other?c=zero"))),
            b("fe_rd_upload", rx.redirect(rx.get_upload_url("hello.txt"), is_external=True)),
        ),
        rx.link("upload link", href=rx.get_upload_url("hello.txt"), id="uplink"),
        rx.link("other", href="/other", id="tolink"),
        rx.upload(rx.text("drop"), id="up1"),
        row(
            b("send", S.handle_upload(rx.upload_files(upload_id="up1"))),
            b("send_dl", S.handle_upload_dl(rx.upload_files(upload_id="up1"))),
            b("send_rd", S.handle_upload_rd(rx.upload_files(upload_id="up1"))),
            b("send_stream", S.handle_upload_stream(rx.upload_files_chunk(upload_id="up1"))),
        ),
        rx.text(S.uploaded, id="uploaded"),
    )


def other():
    return rx.vstack(
        rx.hstack(rx.text("other count:"), rx.text(S.count, id="ocount")),
        rx.hstack(rx.text("loads:"), rx.text(S.loads_index, id="li"), rx.text(S.loads_other, id="lo")),
        rx.hstack(rx.text("bu:"), rx.text(S.router.session.backend_url if HAS_BU else "<n/a>", id="bu")),
        rx.text(S.router.url.query, id="oq") if hasattr(S.router.url, "query") else rx.text("", id="oq"),
        rx.text(S.log.join("\n"), id="log", white_space="pre"),
        b("oinc", S.inc),
        rx.upload(rx.text("drop"), id="up2"),
        b("osend", S.handle_upload(rx.upload_files(upload_id="up2"))),
        rx.text(S.uploaded, id="uploaded"),
        rx.link("home", href="/", id="home"),
    )


async def ctxinfo(request: Request):
    """What session does an API route see?"""
    try:
        from reflex_base.event.context import EventContext
        from reflex_base.session import SessionToken

        s = EventContext.get().session_token
        return JSONResponse({"session": None if s is None else ("SYSTEM" if s is SessionToken.SYSTEM else s.id)})
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"err": f"{type(e).__name__}: {e}"})


api = Starlette(routes=[Route("/api/ctxinfo", ctxinfo, methods=["GET", "POST"])])

app = rx.App(api_transformer=api)
app.add_page(index, route="/", on_load=S.on_load_index)
app.add_page(other, route="/other", on_load=S.on_load_other)
