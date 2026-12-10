import asyncio, os
import reflex as rx

LOG = open("handler.log", "a", buffering=1)
def log(*a): print(*a, file=LOG)

class S(rx.State):
    status: str = "idle"

    @rx.event
    async def buf(self, files: list[rx.UploadFile]):
        out = []
        for f in files:
            data = await f.read()
            out.append(f"{f.name!r}:{f.path!r}:{len(data)}")
        log("buf", out)
        self.status = "buffered " + " | ".join(out)

    @rx.event
    async def buf_args(self, files: list[rx.UploadFile], field: str):
        log("buf_args", [f.name for f in files], repr(field))
        self.status = f"args {field!r}"

    # the documented chunk handler (docs/library/forms/upload.md)
    @rx.event(background=True)
    async def doc_chunks(self, chunk_iter: rx.UploadChunkIterator):
        file_handles = {}
        destinations = {}
        log("doc_chunks start")
        try:
            async with self:
                self.status = "Streaming upload in progress."
            async for chunk in chunk_iter:
                path = destinations.setdefault(
                    chunk.filename,
                    rx.get_upload_dir() / "stream" / chunk.filename,
                )
                path.parent.mkdir(parents=True, exist_ok=True)
                fh = file_handles.get(chunk.filename)
                if fh is None:
                    fh = path.open("wb")
                    file_handles[chunk.filename] = fh
                fh.seek(chunk.offset)
                fh.write(chunk.data)
        except BaseException as e:
            log("doc_chunks exc", type(e).__name__, str(e)[:200], "open", len(file_handles))
            raise
        finally:
            for fh in file_handles.values():
                fh.close()
            log("doc_chunks finally", len(file_handles))
        async with self:
            self.status = "Chunked upload complete."
        log("doc_chunks done", len(destinations))

    @rx.event(background=True)
    async def slow_chunks(self, chunk_iter: rx.UploadChunkIterator):
        n = 0
        log("slow start")
        try:
            async for chunk in chunk_iter:
                n += len(chunk.data)
                await asyncio.sleep(0.05)
        except BaseException as e:
            log("slow exc", type(e).__name__, str(e)[:200])
            raise
        finally:
            log("slow finally", n)
        log("slow done", n)

    @rx.event
    async def slow_buf(self, files: list[rx.UploadFile]):
        log("slow_buf start", len(files))
        self.status = "slow_buf STARTED (partial write)"
        try:
            await asyncio.sleep(3)
            out = []
            for f in files:
                data = await f.read()
                out.append(f"{f.name}:{len(data)}")
            self.status = "slow_buf " + ",".join(out)
            log("slow_buf done", out)
        except BaseException as e:
            log("slow_buf exc", type(e).__name__, str(e)[:200])
            raise

    @rx.event
    async def peek(self, files: list[rx.UploadFile]):
        log("peek status =", self.status)

    @rx.event
    def bump(self):
        self.status = self.status + "+"

def index():
    return rx.vstack(
        rx.text(S.status, id="status"),
        rx.upload(rx.text("drop"), id="u1"),
        rx.button("buf", on_click=S.buf(rx.upload_files("u1")), id="b1"),
        rx.button("bufargs", on_click=S.buf_args(rx.upload_files("u1"), "x"), id="b2"),
        rx.button("doc", on_click=S.doc_chunks(rx.upload_files_chunk("u1")), id="b3"),
        rx.button("slow", on_click=S.slow_chunks(rx.upload_files_chunk("u1")), id="b4"),
        rx.button("bump", on_click=S.bump, id="b5"),
    )

app = rx.App()
app.add_page(index)
