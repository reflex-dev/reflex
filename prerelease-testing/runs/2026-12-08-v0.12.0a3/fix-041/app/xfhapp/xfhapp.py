import reflex as rx


class S(rx.State):
    count: int = 0
    uploaded: str = ""

    @rx.event
    def inc(self):
        self.count += 1

    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        self.uploaded = ",".join(f.name or "" for f in files)


def index():
    return rx.vstack(
        rx.text(S.count, id="count"),
        rx.button("inc", on_click=S.inc, id="inc"),
        rx.upload(rx.text("drop"), id="up"),
        rx.button(
            "send", on_click=S.handle_upload(rx.upload_files(upload_id="up")), id="send"
        ),
        rx.text(S.uploaded, id="uploaded"),
    )


app = rx.App()
app.add_page(index)
