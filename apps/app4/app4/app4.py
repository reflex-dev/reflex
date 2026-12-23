"""An app with NO rx.State and only rx.ui/rx.el: frontend-only events must still work."""

import reflex as rx

counter = rx.ClientStateVar.create(0, name="counter")


def index() -> rx.Component:
    return rx.ui.vstack(
        rx.ui.heading("stateless", id="title"),

        rx.ui.text("client count: ", counter.value, id="cnt"),
        rx.ui.button("client +1", on_click=counter.set_value(counter.value + 1), id="inc"),
        rx.ui.button("toast", on_click=rx.toast.info("frontend toast"), id="toast"),
        rx.ui.button("ui toast", on_click=rx.ui.toast("ui toast title", description="desc"), id="uitoast"),
        rx.ui.button("clipboard", on_click=rx.set_clipboard("copied!"), id="clip"),
        rx.ui.button("script", on_click=rx.call_script("document.title = 'scripted'"), id="script"),
        rx.ui.button("focus", on_click=rx.set_focus("inp"), id="focus"),
        rx.ui.button("redirect", on_click=rx.redirect("/second"), id="redir"),
        rx.ui.button("scroll", on_click=rx.scroll_to("bottom"), id="scroll"),
        rx.ui.button("set value", on_click=rx.set_value("inp", "set!"), id="setv"),
        rx.ui.input(id="inp", placeholder="focus target"),
        rx.ui.color_mode.button(id="cm"),
        rx.ui.color_mode.switch(id="cms"),
        rx.ui.select(["a", "b"], default_value="a", id="sel", aria_label="sel"),
        rx.ui.dialog.root(
            rx.ui.dialog.trigger(rx.ui.button("dialog", id="dlg")),
            rx.ui.dialog.content(rx.ui.dialog.title("t"), "stateless dialog", id="dlg-c"),
        ),
        rx.ui.theme_panel(default_open=False),
        rx.el.div(style={"height": "1500px"}),
        rx.ui.text("bottom", id="bottom"),
        padding="1em",
    )


def second() -> rx.Component:
    return rx.ui.box(rx.ui.heading("second", id="second"), rx.ui.link("back", href="/"))


app = rx.App(enable_state=False)
app.add_page(index, route="/")
app.add_page(second, route="/second")
