import os

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__
SC = os.environ.get("SCENARIO", "static")


@rx.memo
def my_card(title: rx.Var[str], body: rx.Var[str]) -> rx.Component:
    return rx.card(rx.heading(title), rx.text(body))


def rich_static():
    return rx.vstack(
        rx.heading("stateless"),
        *([rx.text("useStateContext( in literal text")] if os.environ.get("LITERAL", "1") == "1" else []),
        my_card(title="t", body="b"),
        rx.color_mode.button(),
        rx.cond(rx.Var.create(True), rx.text("yes"), rx.text("no")),
        rx.foreach(rx.Var.create(["a", "b"]), lambda x: rx.text(x)),
        rx.link("ext", href="https://example.com"),
        rx.markdown("**md**"),
        rx.data_table(data=[[1, 2]], columns=["a", "b"]),
        rx.dialog.root(rx.dialog.trigger(rx.button("open")), rx.dialog.content(rx.dialog.title("t"), rx.dialog.close(rx.button("x")))),
        rx.accordion.root(rx.accordion.item(header="h", content="c")),
        rx.tabs.root(rx.tabs.list(rx.tabs.trigger("a", value="a")), rx.tabs.content("A", value="a")),
        rx.select(["a", "b"], default_value="a"),
        rx.input(placeholder="type"),
        rx.code_block("print(1)", language="python"),
        rx.image(src="/favicon.ico"),
        rx.tooltip(rx.text("hover"), content="tip"),
        rx.script("console.log('hi')"),
        rx.el.button("toast", on_click=rx.toast("hi")),
        rx.el.button("console", on_click=rx.console_log("x")),
        rx.el.button("redirect", on_click=rx.redirect("/other")),
        rx.moment(date="2026-01-01"),
        rx.upload(rx.text("drop"), id="up"),
        rx.selected_files("up"),
    )


app = rx.App(enable_state=False)
if SC == "static":
    app.add_page(rich_static)
    app.add_page(lambda: rx.text("other"), route="/other")
elif SC == "lib_unrendered":
    from nostate import libmemo  # noqa: F401  imported, never rendered
    app.add_page(rich_static)
elif SC == "lib_pure_rendered":
    from nostate.libmemo import lib_pure_card
    app.add_page(lambda: rx.vstack(lib_pure_card(title="x"), rich_static()), route="/")
elif SC == "lib_state_rendered":
    from nostate.libmemo import lib_state_badge
    app.add_page(lambda: rx.vstack(lib_state_badge()), route="/")
elif SC == "state_in_page":
    class S(rx.State):
        x: int = 1
    app.add_page(lambda: rx.text(S.x), route="/")
elif SC == "state_in_memo_comp":
    class S2(rx.State):
        x: int = 1
    app.add_page(lambda: rx.box(rx.cond(S2.x > 0, rx.text("pos"), rx.text("neg"))), route="/")
elif SC == "state_in_app_wrap":
    class S3(rx.State):
        x: int = 1
    app.extra_app_wraps[(70, "W")] = lambda stateful: rx.fragment(rx.text(S3.x))
    app.add_page(lambda: rx.text("hi"), route="/")
elif SC == "state_in_rx_memo":
    class S4(rx.State):
        x: int = 1
    @rx.memo
    def m4() -> rx.Component:
        return rx.text(S4.x)
    app.add_page(lambda: m4(), route="/")
