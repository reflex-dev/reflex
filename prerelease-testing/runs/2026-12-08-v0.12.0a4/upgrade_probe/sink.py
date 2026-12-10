import reflex as rx
import plotly.graph_objects as go
import pandas as pd


class State(rx.State):
    count: int = 0
    text: str = ""
    md: str = "# Title\n\n**bold** <u>under</u> <span style='color:red' id='x1'>red</span>\n\n```python\nprint(1)\n```\n\n$a^2$"
    html: str = "<div id='h1' style='color: rgb(255, 0, 0)' onclick='window.__x=1'>hello <b>bold</b></div>"
    form: dict = {}
    rows: list[list] = [["a", 1], ["b", 2]]
    cols: list[dict] = [{"title": "Name", "type": "str"}, {"title": "N", "type": "int"}]
    data: list[dict] = [{"name": "A", "uv": 10, "pv": 20}, {"name": "B", "uv": 30, "pv": 5}]
    checked: bool = False
    sel: str = "one"
    slider: list[int] = [20]
    edited: str = ""
    clicked: str = ""

    @rx.var
    def fig(self) -> go.Figure:
        return go.Figure(data=[go.Scatter(x=[1, 2, 3], y=[self.count, 2, 3])], layout={"title": {"text": "T"}})

    @rx.event
    def inc(self):
        self.count += 1

    @rx.event
    def submit(self, data: dict):
        self.form = data

    @rx.event
    def toast(self):
        return rx.toast.success(f"count {self.count}")

    @rx.event
    def on_edit(self, pos, val):
        self.edited = str(pos) + str(val)

    @rx.event
    def cell(self, pos):
        self.clicked = str(pos)

    @rx.event
    def plot_click(self, pts):
        self.clicked = "plot"


df = pd.DataFrame({"x": [1, 2], "y": ["p", "q"]})


def index():
    return rx.vstack(
        rx.heading("sink", id="hd"),
        rx.text(State.count, id="count"),
        rx.button("inc", on_click=State.inc, id="inc"),
        rx.button("toast", on_click=State.toast, id="toast"),
        rx.icon("check", id="icon"),
        rx.moment("2026-01-02T03:04:05Z", format="YYYY-MM-DD", id="mom"),
        rx.markdown(State.md, id="md"),
        rx.markdown("# Lit\n\n<u>u</u> `code`\n\n| a | b |\n|---|---|\n| 1 | 2 |"),
        rx.html(State.html, id="html"),
        rx.code_block("def f():\n    return 1", language="python", id="code"),
        rx.plotly(data=State.fig, on_click=State.plot_click, id="plot"),
        rx.recharts.bar_chart(
            rx.recharts.bar(data_key="uv"), rx.recharts.x_axis(data_key="name"), rx.recharts.y_axis(),
            rx.recharts.graphing_tooltip(), rx.recharts.legend(),
            data=State.data, width=400, height=200, id="rc",
        ),
        rx.recharts.line_chart(rx.recharts.line(data_key="pv"), data=State.data, width=400, height=200),
        rx.recharts.pie_chart(rx.recharts.pie(data=State.data, data_key="uv", name_key="name"), width=200, height=200),
        rx.data_table(data=df, pagination=True, search=True, sort=True),
        rx.data_editor(columns=State.cols, data=State.rows, on_cell_edited=State.on_edit, on_cell_clicked=State.cell, height="150px", id="de"),
        rx.video(url="https://www.w3schools.com/html/mov_bbb.mp4", width="200px", height="120px"),
        rx.form(
            rx.input(name="email", id="email"),
            rx.checkbox("agree", name="agree"),
            rx.switch(name="sw"),
            rx.select(["one", "two"], name="sel", default_value="one"),
            rx.radio(["r1", "r2"], name="rad", default_value="r1"),
            rx.slider(name="sl", default_value=[30]),
            rx.text_area(name="ta"),
            rx.button("go", type="submit", id="go"),
            on_submit=State.submit,
        ),
        rx.text(State.form.to_string(), id="form"),
        rx.dialog.root(rx.dialog.trigger(rx.button("dlg", id="dlg")), rx.dialog.content(rx.dialog.title("T"), rx.dialog.description("D"), rx.dialog.close(rx.button("x", id="dlgx")))),
        rx.tabs.root(rx.tabs.list(rx.tabs.trigger("A", value="a"), rx.tabs.trigger("B", value="b", id="tabb")), rx.tabs.content(rx.text("ta"), value="a"), rx.tabs.content(rx.text("tb", id="tb"), value="b"), default_value="a"),
        rx.accordion.root(rx.accordion.item(header="H", content="C"), collapsible=True),
        rx.tooltip(rx.badge("b"), content="tip"),
        rx.popover.root(rx.popover.trigger(rx.button("pop")), rx.popover.content(rx.text("pc"))),
        rx.menu.root(rx.menu.trigger(rx.button("menu")), rx.menu.content(rx.menu.item("i1"))),
        rx.drawer.root(rx.drawer.trigger(rx.button("drw")), rx.drawer.overlay(), rx.drawer.portal(rx.drawer.content(rx.drawer.title("dt"), rx.text("dc")))),
        rx.progress(value=40), rx.avatar(fallback="AB"), rx.callout("call", icon="info"),
        rx.table.root(rx.table.header(rx.table.row(rx.table.column_header_cell("h"))), rx.table.body(rx.table.row(rx.table.cell("c")))),
        rx.segmented_control.root(rx.segmented_control.item("x", value="x"), rx.segmented_control.item("y", value="y"), default_value="x"),
        rx.color_mode.button(),
        rx.hover_card.root(rx.hover_card.trigger(rx.link("hc", href="#")), rx.hover_card.content(rx.text("hcc"))),
        rx.context_menu.root(rx.context_menu.trigger(rx.box("ctx")), rx.context_menu.content(rx.context_menu.item("c1"))),
        rx.alert_dialog.root(rx.alert_dialog.trigger(rx.button("ad")), rx.alert_dialog.content(rx.alert_dialog.title("t"), rx.alert_dialog.description("d"), rx.alert_dialog.cancel(rx.button("c")))),
        rx.scroll_area(rx.text("s"), height="30px"), rx.skeleton(rx.text("sk"), loading=False), rx.spinner(), rx.separator(),
        rx.input(value=State.text, on_change=State.set_text, id="ctl") if hasattr(State, "set_text") else rx.input(id="ctl"),
        rx.checkbox(checked=State.checked, on_change=State.set_checked) if hasattr(State, "set_checked") else rx.text(""),
    )


app = rx.App(theme=rx.theme(accent_color="teal"))
app.add_page(index)
