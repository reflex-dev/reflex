"""QA app for the fixes main gained after 0.12.0a3 (#8180 SharedState links, #8181 upload names, #8182 removed
endpoints, #8183 redirect/download urls)."""

import reflex as rx
from reflex_base.session import SessionToken
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

assert "/envs/" in rx.__file__, rx.__file__  # a published venv, never a checkout


class F(rx.State):
    names: list[str] = []
    stored: list[str] = []
    target: str = "javascript:alert('download-js-var')"
    fname: str = "hello.txt"

    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        names, stored = [], []
        for f in files:
            data = await f.read()
            names.append(f"{f.name!r} path={str(f.path) if f.path else None!r}")
            dest = rx.get_upload_dir() / (f.name or "upload")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            stored.append(str(dest.relative_to(rx.get_upload_dir())))
        self.names, self.stored = names, stored

    @rx.event
    def r_js(self):
        return rx.redirect("javascript:alert('redirect-js')")

    @rx.event
    def r_js_external(self):
        return rx.redirect("javascript:alert('redirect-js-ext')", is_external=True)

    @rx.event
    def r_vb(self):
        return rx.redirect("vbscript:msgbox(1)")

    @rx.event
    def r_data(self):
        return rx.redirect("data:text/html,<script>alert('redirect-data')</script>")

    @rx.event
    def r_other(self):
        return rx.redirect("/other")

    @rx.event
    def r_mailto(self):
        return rx.redirect("mailto:qa@example.com")

    @rx.event
    def d_js(self):
        # a url from state (user input); a plain str must start with "/" (checked in Python since before a3)
        return rx.download(url=F.target)

    @rx.event
    def d_eval(self):
        return rx.download(url="/x;alert('download-eval')//getBackendURL(env.UPLOAD)")

    @rx.event
    def d_upload(self):
        return rx.download(url=rx.get_upload_url("hello.txt"))

    @rx.event
    def d_upload_q(self):
        return rx.download(url=rx.get_upload_url("hello.txt") + "?v=2")

    @rx.event
    def d_upload_self(self):
        return rx.download(url=rx.get_upload_url(self.fname))

    @rx.event
    def d_upload_classvar(self):
        return rx.download(url=rx.get_upload_url(F.fname))

    @rx.event
    def d_upload_lower(self):
        return rx.download(url=rx.get_upload_url("HELLO.txt").to(str).lower())

    @rx.event
    def d_data(self):
        return rx.download(data="inline-data", filename="inline.txt")


MARK = "window.__x=(window.__x||[]).concat(this.closest('[id]').id)"
PAYLOAD = (
    '<b class="ok">bold</b><img src="x" onerror="' + MARK + '"><script>window.__s=1</script>'
    '<iframe class="ifr" src="about:blank"></iframe><span class="styled" style="color:red">s</span>'
    '<style>.ok{color:red}</style><a class="jsl" href="javascript:void(0)">l</a><p id="pid">p</p>'
)
MD = "Hello **md** " + PAYLOAD


class San(rx.State):
    html: str = PAYLOAD
    md: str = MD

    @rx.event
    def swap(self):
        self.html = PAYLOAD.replace("bold", "swapped")
        self.md = MD.replace("Hello", "Swapped")


def maybe(fn, *a, **kw):
    """Build a component, or say the installed version does not support it (a3 has no sanitize prop)."""
    try:
        return fn(*a, **kw)
    except Exception as e:  # noqa: BLE001
        return rx.text(f"unsupported: {type(e).__name__}: {str(e)[:80]}", class_name="unsupported")


def san():
    return rx.vstack(
        rx.box(rx.html(San.html), id="h_state"),
        rx.box(maybe(rx.html, San.html, sanitize=False), id="h_state_unsafe"),
        rx.box(rx.html(PAYLOAD), id="h_lit"),
        rx.box(maybe(rx.html, PAYLOAD, sanitize=True), id="h_lit_san"),
        rx.box(rx.markdown(San.md), id="m_state"),
        rx.box(maybe(rx.markdown, San.md, sanitize=False), id="m_state_unsafe"),
        rx.box(rx.markdown(MD), id="m_lit"),
        rx.button("swap", on_click=San.swap, id="swap"),
    )


class Room(rx.SharedState):
    n: int = 0

    @rx.event
    async def link(self):
        await self._link_to("qa-room")

    @rx.event
    async def link_us(self):
        await self._link_to("qa_room_2")

    @rx.event
    def bump(self):
        self.n += 1


BUTTONS = [
    "r_js", "r_js_external", "r_vb", "r_data", "r_other", "r_mailto",
    "d_js", "d_eval", "d_upload", "d_upload_q", "d_upload_self", "d_upload_classvar", "d_upload_lower", "d_data",
]


def index():
    return rx.vstack(
        rx.upload(rx.text("drop"), id="up1", multiple=True),
        rx.button("send", id="send", on_click=F.handle_upload(rx.upload_files(upload_id="up1"))),
        rx.foreach(F.names, lambda n: rx.text(n, class_name="uname")),
        rx.foreach(F.stored, lambda n: rx.text(n, class_name="ustored")),
        *[rx.button(b, id=b, on_click=getattr(F, b)) for b in BUTTONS],
        rx.button("direct js", id="direct_js", on_click=rx.redirect("javascript:alert('direct-js')")),
        rx.button("fe download var", id="fe_dl_var", on_click=rx.download(url=rx.get_upload_url(F.fname))),
        rx.hstack(rx.text("room:"), rx.text(Room.n, id="room")),
        rx.button("link", on_click=Room.link, id="rlink"),
        rx.button("link_us", on_click=Room.link_us, id="rlink_us"),
        rx.button("bump", on_click=Room.bump, id="rbump"),
    )


def other():
    return rx.text("other page", id="otherpage")


async def room_bump(request: Request):
    """Bump the shared room from server code: ?how=old (BaseStateToken, the pre-#8180 recipe) | new (shared_state_token)."""
    how = request.query_params.get("how", "new")
    token = request.query_params.get("token", "qa-room")
    if how == "new":
        st = Room.shared_state_token(token)
    else:
        st = rx.BaseStateToken(ident=token, cls=Room)
    try:
        async with app.modify_state(st, session_token=SessionToken.SYSTEM) as root:
            room = await root.get_state(Room)
            room.n += 100
            return JSONResponse({"ok": True, "how": how, "n": room.n})
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "how": how, "error": f"{type(e).__name__}: {e}"[:300]})


api = Starlette(routes=[Route("/api/room_bump", room_bump)])
app = rx.App(api_transformer=api)
app.add_page(index)
app.add_page(other, route="/other")
app.add_page(san, route="/san")
