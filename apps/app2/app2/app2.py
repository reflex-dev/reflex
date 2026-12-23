"""Adversarial combinations of rx and rx.ui."""

import reflex as rx


class State(rx.State):
    color: str = "red"
    flag: bool = False
    text: str = ""
    log: list[str] = []
    picked: str = ""
    form_data: dict = {}
    items: list[str] = ["a", "b", "c"]
    blur_count: int = 0
    keys: str = ""

    @rx.event
    def set_color(self, v: str):
        self.color = v

    @rx.event
    def toggle(self):
        self.flag = not self.flag

    @rx.event
    def set_text(self, v: str):
        self.text = v

    @rx.event
    def pick(self, v: str):
        self.picked = v
        self.log.append(f"pick:{v}")

    @rx.event
    def note(self, v: str):
        self.log.append(v)

    @rx.event
    def submit(self, data: dict):
        self.form_data = data

    @rx.event
    def blurred(self, v: str):
        self.blur_count += 1

    @rx.event
    def key(self, k: str):
        self.keys += k

    @rx.var
    def badge(self) -> rx.Component:
        return rx.ui.badge(f"dyn-{self.color}", id="dyn-badge")

    @rx.var
    def dyn_box(self) -> rx.Component:
        return rx.ui.box(
            rx.ui.text("dyn box text", weight="bold"),
            rx.icon("star"),
            padding="8px",
            id="dyn-box",
        )


def nav() -> rx.Component:
    return rx.ui.hstack(
        *[
            rx.ui.link(p, href=f"/{p}" if p != "index" else "/", id=f"nav-{p}")
            for p in ["index", "overlays", "styles", "dyn", "forms", "plain"]
        ],
        spacing="3",
    )


def overlays() -> rx.Component:
    return rx.ui.vstack(
        nav(),
        rx.ui.text("log: ", State.log.join(","), id="log"),
        rx.ui.text("picked: ", State.picked, id="picked"),
        # A: rx.ui dialog holding Radix overlays
        rx.ui.dialog.root(
            rx.ui.dialog.trigger(rx.ui.button("A: ui dialog", id="a-open")),
            rx.ui.dialog.content(
                rx.ui.dialog.title("UI dialog with Radix inside"),
                rx.select(["r1", "r2"], on_change=State.pick, placeholder="radix select", id="a-rsel"),
                rx.dropdown_menu.root(
                    rx.dropdown_menu.trigger(rx.button("radix menu", id="a-rmenu")),
                    rx.dropdown_menu.content(
                        rx.dropdown_menu.item("rm1", on_click=State.note("rm1"), id="a-rm1"),
                    ),
                ),
                rx.popover.root(
                    rx.popover.trigger(rx.button("radix pop", id="a-rpop")),
                    rx.popover.content(rx.input(placeholder="in radix pop", id="a-rpop-inp")),
                ),
                rx.input(placeholder="plain radix input", id="a-rinp"),
                rx.ui.dialog.close(rx.ui.button("close", id="a-close")),
                id="a-content",
            ),
        ),
        # B: Radix dialog holding rx.ui overlays
        rx.dialog.root(
            rx.dialog.trigger(rx.button("B: radix dialog", id="b-open")),
            rx.dialog.content(
                rx.dialog.title("Radix dialog with rx.ui inside"),
                rx.ui.select(["u1", "u2"], on_change=State.pick, placeholder="ui select", id="b-usel", aria_label="ui select"),
                rx.ui.dropdown_menu.root(
                    rx.ui.dropdown_menu.trigger(rx.ui.button("ui menu", id="b-umenu")),
                    rx.ui.dropdown_menu.content(
                        rx.ui.dropdown_menu.item("um1", on_click=State.note("um1"), id="b-um1"),
                    ),
                ),
                rx.ui.popover.root(
                    rx.ui.popover.trigger(rx.ui.button("ui pop", id="b-upop")),
                    rx.ui.popover.content(rx.ui.input(placeholder="in ui pop", id="b-upop-inp")),
                ),
                rx.ui.tooltip(rx.ui.button("tip", id="b-tip"), content="ui tooltip in radix dialog"),
                rx.dialog.close(rx.button("close", id="b-close")),
                id="b-content",
            ),
        ),
        # C: ui drawer with ui select
        rx.ui.drawer.root(
            rx.ui.drawer.trigger(rx.ui.button("C: ui drawer", id="c-open")),
            rx.ui.drawer.overlay(),
            rx.ui.drawer.portal(
                rx.ui.drawer.content(
                    rx.ui.select(["d1", "d2"], on_change=State.pick, id="c-sel", aria_label="drawer select"),
                    rx.ui.drawer.close(rx.ui.button("close", id="c-close")),
                    id="c-content",
                )
            ),
            direction="right",
        ),
        # D: mixed triggers
        rx.tooltip(rx.ui.button("D1: radix tip on ui btn", id="d1"), content="radix tip"),
        rx.ui.tooltip(rx.button("D2: ui tip on radix btn", id="d2"), content="ui tip"),
        rx.dialog.root(
            rx.dialog.trigger(rx.ui.button("D3: radix dialog, ui trigger", id="d3")),
            rx.dialog.content(rx.dialog.title("d3"), "d3 content", id="d3-content"),
        ),
        rx.ui.dialog.root(
            rx.ui.dialog.trigger(rx.button("D4: ui dialog, radix trigger", id="d4")),
            rx.ui.dialog.content(rx.ui.dialog.title("d4"), "d4 content", id="d4-content"),
        ),
        rx.ui.alert_dialog.root(
            rx.ui.alert_dialog.trigger(rx.ui.button("E: alert", id="e-open", color_scheme="red")),
            rx.ui.alert_dialog.content(
                rx.ui.alert_dialog.title("Sure?"),
                rx.ui.alert_dialog.description("desc"),
                rx.ui.alert_dialog.cancel(rx.ui.button("no", id="e-no")),
                rx.ui.alert_dialog.action(rx.ui.button("yes", id="e-yes", on_click=State.note("yes"))),
            ),
        ),
        rx.ui.context_menu.root(
            rx.ui.context_menu.trigger(rx.ui.box("F: right click me", id="f-area", padding="1em", border="1px dashed gray")),
            rx.ui.context_menu.content(
                rx.ui.context_menu.item("ctx1", on_click=State.note("ctx1"), id="f-ctx1"),
            ),
        ),
        rx.ui.hover_card.root(
            rx.ui.hover_card.trigger(rx.ui.link("G: hover card", href="#", id="g-trigger")),
            rx.ui.hover_card.content(rx.ui.text("hover content", id="g-content")),
        ),
        spacing="3",
        padding="1em",
    )


def styles() -> rx.Component:
    return rx.ui.vstack(
        nav(),
        rx.ui.hstack(
            rx.ui.button("red", on_click=State.set_color("red"), id="c-red"),
            rx.ui.button("blue", on_click=State.set_color("blue"), id="c-blue"),
            rx.ui.button("crimson", on_click=State.set_color("crimson"), id="c-crimson"),
            rx.ui.button("flag", on_click=State.toggle, id="flag"),
        ),
        rx.ui.box("dynamic rx.color in rx.ui", background_color=rx.color(State.color, 9), id="s-dyn-ui", padding="8px"),
        rx.box("dynamic rx.color in radix box", background_color=rx.color(State.color, 9), id="s-dyn-radix", padding="8px"),
        rx.ui.box("literal crimson 9 (ui)", background_color=rx.color("crimson", 9), id="s-lit", padding="8px"),
        rx.ui.box(
            "color_mode_cond",
            background_color=rx.color_mode_cond("rgb(250, 250, 210)", "rgb(40, 40, 90)"),
            id="s-cmc",
            padding="8px",
        ),
        rx.ui.theme(
            rx.ui.button("nested theme btn", id="s-nested-btn"),
            rx.ui.badge("nested badge"),
            accent_color=State.color,
        ),
        rx.ui.theme(
            rx.ui.card(rx.ui.text("forced dark card", id="s-dark-text"), id="s-dark-card"),
            appearance="dark",
        ),
        rx.ui.box(
            "hover + cond",
            _hover={"color": rx.cond(State.flag, "red", "blue")},
            id="s-hover",
        ),
        rx.ui.box("responsive", width=["100%", "50%", "25%"], background_color="gray", id="s-resp"),
        rx.ui.button("tw", class_name="tw-probe", style={"padding_left": "40px"}, id="s-tw"),
        rx.ui.button("app style target", id="s-app-style"),
        rx.button("radix app style target", id="s-app-style-radix"),
        rx.ui.text("text default font", id="s-font"),
        rx.text("radix text default font", id="s-font-radix"),
        rx.ui.button("disabled by state", disabled=State.flag, id="s-dis"),
        rx.ui.button("loading by state", loading=State.flag, id="s-load"),
        rx.ui.skeleton(rx.ui.text("skeleton child", id="s-skel-child"), loading=State.flag),
        rx.ui.flex(
            rx.ui.box("a"), rx.ui.box("b"),
            direction=rx.breakpoints(initial="column", md="row"),
            spacing="4", id="s-flex",
        ),
        spacing="3",
        padding="1em",
    )


def dyn() -> rx.Component:
    return rx.ui.vstack(
        nav(),
        rx.ui.button("red", on_click=State.set_color("red"), id="c-red"),
        rx.ui.button("blue", on_click=State.set_color("blue"), id="c-blue"),
        State.badge,
        State.dyn_box,
        rx.box(State.badge, id="dyn-in-radix"),
        spacing="3",
        padding="1em",
    )


def forms() -> rx.Component:
    return rx.ui.vstack(
        nav(),
        # Radix-era rx.form holding rx.ui controls
        rx.form(
            rx.ui.input(name="u_name", id="fa-name", default_value="n"),
            rx.ui.select(["x", "y"], name="u_sel", default_value="x", aria_label="s"),
            rx.ui.checkbox("c", name="u_chk", default_checked=True),
            rx.ui.switch(name="u_sw", default_checked=True),
            rx.ui.slider(name="u_sl", default_value=[30]),
            rx.ui.radio_group(["p", "q"], name="u_rg", default_value="q"),
            rx.ui.text_area(name="u_ta", default_value="ta"),
            rx.ui.segmented_control.root(
                rx.ui.segmented_control.item("S1", value="s1"),
                rx.ui.segmented_control.item("S2", value="s2"),
                name="u_seg", default_value="s2",
            ),
            rx.input(name="r_name", default_value="rn"),
            rx.ui.button("submit A", type="submit", id="fa-submit"),
            on_submit=State.submit,
            id="fa",
        ),
        # rx.ui.form holding Radix controls
        rx.ui.form(
            rx.input(name="r_name", default_value="rn2"),
            rx.select(["x", "y"], name="r_sel", default_value="y"),
            rx.checkbox("c", name="r_chk", default_checked=True),
            rx.switch(name="r_sw", default_checked=True),
            rx.button("submit B", type="submit", id="fb-submit"),
            on_submit=State.submit,
            id="fb",
        ),
        rx.ui.text(State.form_data.to_string(), id="form-data"),
        rx.ui.input(value=State.text, on_change=State.set_text, on_blur=State.blurred, on_key_down=State.key, id="fc-inp"),
        rx.ui.text_area(value=State.text, on_change=State.set_text, id="fc-ta"),
        rx.ui.input(value=State.text, id="fc-ro"),
        rx.ui.input(value=State.text, on_change=State.set_text.debounce(300), id="fc-deb"),
        rx.ui.text("text=", State.text, " blur=", State.blur_count, " keys=", State.keys, id="fc-out"),
        rx.ui.input(type="password", placeholder="pw", id="fc-pw"),
        rx.ui.button("enter-submit?", id="fc-btn"),
        spacing="3",
        padding="1em",
    )


def plain() -> rx.Component:
    return rx.ui.box(
        nav(),
        rx.ui.heading("Plain"),
        rx.ui.text("no state here"),
        rx.ui.tabs.root(
            rx.ui.tabs.list(rx.ui.tabs.trigger("T1", value="1"), rx.ui.tabs.trigger("T2", value="2")),
            rx.ui.tabs.content("c1", value="1"),
            rx.ui.tabs.content("c2", value="2"),
            default_value="1",
        ),
        rx.ui.button("frontend-only toast", on_click=rx.toast("hi from frontend"), id="p-toast"),
        rx.ui.button("console", on_click=rx.console_log("clicked"), id="p-log"),
        padding="2em",
    )


def index() -> rx.Component:
    return rx.ui.vstack(nav(), rx.ui.heading("app2"), padding="1em")


app = rx.App(
    style={
        "font_family": "Georgia",
        rx.ui.button: {"text_transform": "uppercase"},
        rx.button: {"text_transform": "uppercase"},
        "::selection": {"background_color": "yellow"},
    },
)
app.add_page(index, route="/")
app.add_page(overlays, route="/overlays")
app.add_page(styles, route="/styles")
app.add_page(dyn, route="/dyn")
app.add_page(forms, route="/forms")
app.add_page(plain, route="/plain")
