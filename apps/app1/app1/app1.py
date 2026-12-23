"""A realistic mixed rx / rx.ui app written the way a Radix-era Reflex user would."""

import reflex as rx




class State(rx.State):
    count: int = 0
    text: str = "hello"
    items: list[str] = ["apple", "banana", "cherry"]
    color: str = "green"
    checked: bool = False
    volume: list[int] = [40]
    tab: str = "one"
    dialog_open: bool = False
    fruit: str = "apple"
    form_data: dict = {}
    loading: bool = False
    width: int = 120
    size: str = "2"

    @rx.event
    def inc(self):
        self.count += 1

    @rx.event
    def add_item(self):
        self.items.append(f"item-{len(self.items)}")

    @rx.event
    def set_text(self, v: str):
        self.text = v

    @rx.event
    def toggle(self, v: bool):
        self.checked = v

    @rx.event
    def set_volume(self, v: list[int | float]):
        self.volume = [int(x) for x in v]

    @rx.event
    def set_tab(self, v: str):
        self.tab = v

    @rx.event
    def set_dialog(self, v: bool):
        self.dialog_open = v

    @rx.event
    def set_fruit(self, v: str):
        self.fruit = v

    @rx.event
    def submit(self, data: dict):
        self.form_data = data
        return rx.toast.success("Saved")

    @rx.event
    def cycle_color(self):
        colors = ["green", "red", "blue", "amber"]
        self.color = colors[(colors.index(self.color) + 1) % len(colors)]
        self.size = "3" if self.size == "2" else "2"
        self.width += 20

    @rx.var
    def upper(self) -> str:
        return self.text.upper()


@rx.memo
def fancy_card(title: rx.Var[str], children: rx.Var[rx.Component]) -> rx.Component:
    return rx.ui.card(
        rx.ui.heading(title, size="3"),
        children,
        style={"_hover": {"background_color": rx.color("accent", 3)}},
    )


def item_row(item: rx.Var[str], idx: rx.Var[int]) -> rx.Component:
    return rx.ui.flex(
        rx.ui.badge(idx.to_string(), color_scheme=State.color),
        rx.ui.text(item, weight="bold"),
        rx.ui.button("x", size="1", variant="ghost", on_click=State.inc),
        spacing="2",
        align="center",
        id=f"row-{idx}",
    )


def index() -> rx.Component:
    return rx.ui.container(
        rx.ui.vstack(
            rx.ui.heading("rx.ui kitchen", size="7", id="title"),
            rx.ui.hstack(
                rx.ui.button("ui +1", on_click=State.inc, id="ui-inc"),
                rx.button("radix +1", on_click=State.inc, id="radix-inc"),
                rx.ui.text("count: ", State.count, id="count"),
                rx.color_mode.button(),
                rx.ui.color_mode.button(),
                spacing="3",
                align="center",
            ),
            rx.cond(
                State.count > 2,
                rx.ui.callout("More than two!", icon="info", color_scheme="red", id="callout"),
                rx.ui.text("Two or fewer", color_scheme="gray", id="few"),
            ),
            rx.ui.input(
                value=State.text, on_change=State.set_text, placeholder="type", id="inp"
            ),
            rx.ui.text(State.upper, id="upper"),
            rx.foreach(State.items, item_row),
            rx.ui.button("add item", on_click=State.add_item, id="add", variant="soft"),
            rx.ui.button(
                "cycle",
                on_click=State.cycle_color,
                id="cycle",
                color_scheme=State.color,
                size=State.size,
                style={"width": State.width},
            ),
            fancy_card(rx.ui.text("inside memo"), title="Memo card"),
            rx.ui.checkbox("Agree", checked=State.checked, on_change=State.toggle, id="chk"),
            rx.ui.switch(checked=State.checked, on_change=State.toggle, id="sw"),
            rx.ui.slider(
                value=State.volume, on_change=State.set_volume, min=0, max=100, id="sl"
            ),
            rx.ui.progress(value=State.volume[0], id="prog"),
            rx.ui.select(
                ["apple", "banana", "cherry"],
                value=State.fruit,
                on_change=State.set_fruit,
                id="sel",
            ),
            rx.ui.text("fruit: ", State.fruit, id="fruit"),
            rx.ui.tabs.root(
                rx.ui.tabs.list(
                    rx.ui.tabs.trigger("One", value="one"),
                    rx.ui.tabs.trigger("Two", value="two"),
                ),
                rx.ui.tabs.content(rx.ui.text("first"), value="one"),
                rx.ui.tabs.content(rx.ui.text("second"), value="two"),
                value=State.tab,
                on_change=State.set_tab,
                id="tabs",
            ),
            rx.ui.dialog.root(
                rx.ui.dialog.trigger(rx.ui.button("open dialog", id="dlg-open")),
                rx.ui.dialog.content(
                    rx.ui.dialog.title("Hello"),
                    rx.ui.dialog.description("A dialog"),
                    rx.ui.select(["a", "b"], placeholder="inside", id="dlg-sel"),
                    rx.ui.dialog.close(rx.ui.button("close", id="dlg-close")),
                ),
                open=State.dialog_open,
                on_open_change=State.set_dialog,
            ),
            rx.ui.dropdown_menu.root(
                rx.ui.dropdown_menu.trigger(rx.ui.button("menu", id="menu-btn")),
                rx.ui.dropdown_menu.content(
                    rx.ui.dropdown_menu.item("Inc", on_click=State.inc, id="menu-inc"),
                    rx.ui.dropdown_menu.separator(),
                    rx.ui.dropdown_menu.item("Add", on_click=State.add_item),
                ),
            ),
            rx.ui.tooltip(rx.ui.button("hover me", id="tip-btn"), content="A tip"),
            rx.ui.form(
                rx.ui.vstack(
                    rx.ui.input(name="name", placeholder="name", required=True, id="f-name"),
                    rx.ui.text_area(name="bio", placeholder="bio", id="f-bio"),
                    rx.ui.checkbox("Subscribe", name="subscribe", id="f-sub"),
                    rx.ui.radio_group(["a", "b", "c"], name="choice", default_value="b"),
                    rx.ui.select(["x", "y"], name="pick", default_value="y"),
                    rx.ui.button("Submit", type="submit", id="f-submit"),
                ),
                on_submit=State.submit,
                reset_on_submit=True,
                id="frm",
            ),
            rx.ui.text(State.form_data.to_string(), id="form-data"),
            rx.ui.table.root(
                rx.ui.table.header(
                    rx.ui.table.row(
                        rx.ui.table.column_header_cell("Name"),
                        rx.ui.table.column_header_cell("Idx"),
                    )
                ),
                rx.ui.table.body(
                    rx.foreach(
                        State.items,
                        lambda it, i: rx.ui.table.row(
                            rx.ui.table.cell(it), rx.ui.table.cell(i)
                        ),
                    )
                ),
                id="tbl",
            ),
            rx.match(
                State.color,
                ("green", rx.ui.badge("G", color_scheme="green", id="m")),
                ("red", rx.ui.badge("R", color_scheme="red", id="m")),
                rx.ui.badge("other", id="m"),
            ),
            rx.ui.link("to plain", href="/plain", id="lnk"),
            rx.ui.accordion.root(
                rx.ui.accordion.item(header="First", content="first content", value="a"),
                rx.ui.accordion.item(header="Second", content=rx.ui.text("second"), value="b"),
                collapsible=True,
                type="single",
                id="acc",
            ),
            spacing="4",
        ),
        size="2",
    )


def plain() -> rx.Component:
    return rx.ui.box(
        rx.ui.heading("Plain"),
        rx.ui.text("no state here"),
        rx.ui.link("home", href="/"),
        rx.ui.badge("static"),
        padding="2em",
    )


app = rx.App(theme=rx.theme(accent_color="teal"))
app.add_page(index, route="/")
app.add_page(plain, route="/plain")
