"""Upload app: multi-page, rx.upload on /up only, a custom file input on /custom (no rx.upload)."""

from pathlib import Path

import reflex as rx
from reflex.event import EventChain
from reflex.vars.base import Var
from reflex_components_core.core.upload import get_upload_files_context_var_data

from . import flags


def _record(f_name, data_len, dest: Path) -> str:
    root = rx.get_upload_dir().resolve()
    inside = dest.resolve().is_relative_to(root)
    return f"{f_name!r}:{data_len}:inside={inside}"


class S(rx.State):
    status: str = "idle"
    count: int = 0
    progress: str = ""

    @rx.event
    def bump(self):
        self.count += 1

    @rx.event
    async def handle_buffered(self, files: list[rx.UploadFile]):
        out = []
        for f in files:
            data = await f.read()
            dest = rx.get_upload_dir() / "buf" / (f.name or "noname")
            if dest.resolve().is_relative_to(rx.get_upload_dir().resolve()):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
            out.append(_record(f.name, len(data), dest))
        self.status = "buffered " + " | ".join(out)

    @rx.event(background=True)
    async def handle_chunks(self, chunk_iter: rx.UploadChunkIterator):
        sizes: dict[str, int] = {}
        async for chunk in chunk_iter:
            sizes[chunk.filename] = sizes.get(chunk.filename, 0) + len(chunk.data)
        async with self:
            self.status = "chunked " + " | ".join(f"{k!r}:{v}" for k, v in sizes.items())

    @rx.event
    async def handle_raise(self, files: list[rx.UploadFile]):
        for f in files:
            await f.read()
        raise ValueError("boom from upload handler")

    @rx.event(background=True)
    async def handle_chunks_early(self, chunk_iter: rx.UploadChunkIterator):
        async for chunk in chunk_iter:
            break
        async with self:
            self.status = "chunked early return"

    @rx.event
    def on_progress(self, prog: dict):
        self.progress = f"{prog.get('progress')}"


def nav():
    return rx.hstack(
        rx.link("home", href="/", id="nav_home"),
        rx.link("up", href="/up", id="nav_up"),
        rx.link("custom", href="/custom", id="nav_custom"),
    )


def common():
    return [
        nav(),
        rx.text(S.status, id="status"),
        rx.text(S.progress, id="progress"),
        rx.text(S.count, id="count"),
        rx.button("bump", on_click=S.bump, id="bump"),
    ]


def index():
    return rx.vstack(rx.heading("home"), *common())


def up():
    return rx.vstack(
        rx.heading("up"),
        *common(),
        rx.upload(rx.text("drop files"), id="u1", border="1px dashed"),
        rx.text(rx.selected_files("u1").join(","), id="selected"),
        rx.button(
            "upload buffered",
            on_click=S.handle_buffered(
                rx.upload_files("u1", on_upload_progress=S.on_progress)
            ),
            id="btn_buf",
        ),
        rx.button(
            "upload chunked",
            on_click=S.handle_chunks(
                rx.upload_files_chunk("u1", on_upload_progress=S.on_progress)
            ),
            id="btn_chunk",
        ),
        rx.button("cancel", on_click=rx.cancel_upload("u1"), id="btn_cancel"),
        rx.button("upload raise", on_click=S.handle_raise(rx.upload_files("u1")), id="btn_raise"),
        rx.button(
            "upload chunked early",
            on_click=S.handle_chunks_early(rx.upload_files_chunk("u1")),
            id="btn_chunk_early",
        ),
    )


_custom_on_change = Var(
    _js_expr="(ev) => setFilesById(f => Object.assign({}, f, {custom: [...ev.target.files]}))",
    _var_type=EventChain,
    _var_data=get_upload_files_context_var_data(),
)


def custom():
    return rx.vstack(
        rx.heading("custom"),
        *common(),
        rx.el.input(type="file", id="custom_input", multiple=True, on_change=_custom_on_change),
        rx.text(rx.selected_files("custom").join(","), id="selected"),
        rx.button(
            "upload custom",
            on_click=S.handle_buffered(rx.upload_files("custom")),
            id="btn_custom",
        ),
    )


app = rx.App()
app.add_page(index)
app.add_page(custom, route="/custom")
if flags.HAS_RX_UPLOAD:
    app.add_page(up, route="/up")
