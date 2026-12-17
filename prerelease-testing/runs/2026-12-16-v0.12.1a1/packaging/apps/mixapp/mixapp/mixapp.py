"""Mixed-graph probe app: dialogs, color mode, toasts, data_editor, plotly, upload, download."""

import os

import plotly.graph_objects as go
import reflex as rx

assert "/envs/" in rx.__file__, rx.__file__
EXPECT = os.environ.get("EXPECT_VENV")
if EXPECT:
    assert f"/envs/{EXPECT}/" in rx.__file__, rx.__file__


class S(rx.State):
    submitted: str = ""
    alert_done: int = 0
    rows: list[list[str]] = [["a", "1"], ["b", "2"]]
    uploaded: str = ""
    fig: go.Figure = go.Figure(data=[go.Bar(x=["x", "y"], y=[3, 5])])
    cell: str = ""

    @rx.event
    def submit(self, data: dict):
        self.submitted = data.get("name", "")

    @rx.event
    def alert_action(self):
        self.alert_done += 1

    @rx.event
    def toast_server(self):
        return rx.toast.success("server toast", id="t1")

    @rx.event
    def toast_update(self):
        return rx.toast("updated title", id="t1")

    @rx.event
    def cell_clicked(self, pos):
        self.cell = str(pos)

    @rx.event
    async def handle_upload(self, files: list[rx.UploadFile]):
        names = []
        for f in files:
            data = await f.read()
            names.append(f"{f.name}:{len(data)}")
        self.uploaded = ",".join(names)

    @rx.event
    def do_download(self):
        return rx.download(data="hello,download", filename="d.csv")


def index():
    return rx.vstack(
        rx.heading("mixapp", id="hd"),
        rx.color_mode.button(id="cm"),
        rx.text(rx.color_mode_cond("LIGHT", "DARK"), id="cmtext"),
        rx.dialog.root(
            rx.dialog.trigger(rx.button("Open dialog", id="opendlg")),
            rx.dialog.content(
                rx.dialog.title("Form"),
                rx.form(
                    rx.input(name="name", id="nameinput", required=True),
                    rx.dialog.close(rx.button("Save", type="submit", id="savebtn")),
                    on_submit=S.submit,
                ),
                rx.dialog.close(rx.button("Cancel", id="cancelbtn")),
            ),
        ),
        rx.text(S.submitted, id="submitted"),
        rx.alert_dialog.root(
            rx.alert_dialog.trigger(rx.button("Open alert", id="openalert")),
            rx.alert_dialog.content(
                rx.alert_dialog.title("Sure?"),
                rx.alert_dialog.action(rx.button("Yes", id="yesbtn", on_click=S.alert_action)),
                rx.alert_dialog.cancel(rx.button("No")),
            ),
        ),
        rx.text(S.alert_done, id="alertdone"),
        rx.button("client toast", id="ctoast", on_click=rx.toast.info("client toast")),
        rx.button("server toast", id="stoast", on_click=S.toast_server),
        rx.button("update toast", id="utoast", on_click=S.toast_update),
        rx.data_editor(
            columns=[{"title": "k", "id": "k", "type": "str"}, {"title": "v", "id": "v", "type": "str"}],
            data=S.rows,
            on_cell_clicked=S.cell_clicked,
            width="300px",
            height="150px",
        ),
        rx.text(S.cell, id="cell"),
        rx.plotly(data=S.fig, id="plot"),
        rx.upload(rx.text("drop"), id="up"),
        rx.button("upload", id="upbtn", on_click=S.handle_upload(rx.upload_files(upload_id="up"))),
        rx.text(S.uploaded, id="uploaded"),
        rx.button("download", id="dlbtn", on_click=S.do_download),
        rx.link("other", href="/other", id="tolink"),
    )


def other():
    return rx.vstack(rx.text("other page", id="otherp"), rx.color_mode.button(), rx.link("home", href="/"))


app = rx.App(theme=rx.theme(accent_color="iris"))
app.add_page(index)
app.add_page(other)
