"""Creation-time probes: what a Radix-era user would write against rx.ui."""
import traceback
import reflex as rx
from reflex_base.config import get_config

cfg = get_config()
cfg.plugins.append(rx.plugins.UIPlugin())


class S(rx.State):
    color: str = "red"
    n: int = 3
    flag: bool = False
    style_d: dict[str, str] = {"color": "red"}
    items: list[str] = ["a", "b"]
    opts: list[dict[str, str]] = [{"label": "A", "value": "a"}]


def probe(name, fn):
    try:
        c = fn()
        r = c.render() if hasattr(c, "render") else c
        print(f"OK   {name}")
        return c
    except Exception as e:  # noqa: BLE001
        print(f"ERR  {name}: {type(e).__name__}: {str(e)[:400]}")


P = probe
P("dynamic rx.color bg", lambda: rx.ui.box("x", bg=rx.color(S.color, 9)))
P("dynamic rx.color style", lambda: rx.ui.box("x", style={"background_color": rx.color(S.color, 9)}))
P("theme accent state", lambda: rx.ui.theme(rx.ui.button("x"), accent_color=S.color))
P("theme appearance state", lambda: rx.ui.theme(rx.ui.button("x"), appearance=rx.cond(S.flag, "dark", "light")))
P("style rx.Style", lambda: rx.ui.button("x", style=rx.Style({"color": "red"})))
P("style color_mode_cond", lambda: rx.ui.box("x", bg=rx.color_mode_cond("white", "black")))
P("style var dict", lambda: rx.ui.box("x", style=S.style_d))
P("style nested selector", lambda: rx.ui.box("x", style={"& > div": {"color": "red"}}))
P("style _hover var", lambda: rx.ui.box("x", _hover={"color": rx.cond(S.flag, "red", "blue")}))
P("responsive list", lambda: rx.ui.box("x", width=["100%", "50%", "25%"]))
P("breakpoints", lambda: rx.ui.flex("x", direction=rx.breakpoints(initial="column", md="row")))
P("m=", lambda: rx.ui.box("x", m="2"))
P("padding='4'", lambda: rx.ui.box("x", padding="4"))
P("padding=4 int", lambda: rx.ui.box("x", padding=4))
P("gap='3' on flex", lambda: rx.ui.flex("x", gap="3"))
P("spacing var", lambda: rx.ui.flex("x", spacing=S.n.to_string()))
P("width int", lambda: rx.ui.box("x", width=100))
P("class_name tailwind", lambda: rx.ui.button("x", class_name="p-4 bg-red-500"))
P("class_name var", lambda: rx.ui.button("x", class_name=rx.cond(S.flag, "a", "b")))
P("as_child", lambda: rx.ui.button(rx.link("x", href="/"), as_child=True))
P("button loading var", lambda: rx.ui.button("x", loading=S.flag))
P("button disabled var", lambda: rx.ui.button("x", disabled=S.flag))
P("button high_contrast", lambda: rx.ui.button("x", high_contrast=True, radius="full"))
P("icon_button", lambda: rx.ui.icon_button(rx.icon("plus")))
P("icon_button str", lambda: rx.ui.icon_button("plus"))
P("input no on_change", lambda: rx.ui.input(value=S.color))
P("input debounce", lambda: rx.ui.input(value=S.color, on_change=S.set_color, debounce_timeout=300))
P("input slot", lambda: rx.ui.input(rx.ui.input.slot(rx.icon("search")), placeholder="s"))
P("select items var", lambda: rx.ui.select(S.items, value=S.color))
P("select.root foreach", lambda: rx.ui.select.root(rx.ui.select.trigger(), rx.ui.select.content(rx.foreach(S.items, lambda i: rx.ui.select.item(i, value=i)))))
P("radio_group var items", lambda: rx.ui.radio_group(S.items))
P("radio alias", lambda: rx.ui.radio(["a", "b"], direction="row"))
P("segmented foreach", lambda: rx.ui.segmented_control.root(rx.foreach(S.items, lambda i: rx.ui.segmented_control.item(i, value=i))))
P("tooltip on radix btn", lambda: rx.ui.tooltip(rx.button("x"), content="t"))
P("radix tooltip on ui btn", lambda: rx.tooltip(rx.ui.button("x"), content="t"))
P("radix dialog trigger ui btn", lambda: rx.dialog.root(rx.dialog.trigger(rx.ui.button("x")), rx.dialog.content("c")))
P("ui dialog trigger radix btn", lambda: rx.ui.dialog.root(rx.ui.dialog.trigger(rx.button("x")), rx.ui.dialog.content("c")))
P("skeleton loading", lambda: rx.ui.skeleton(rx.ui.text("x"), loading=S.flag))
P("spinner loading", lambda: rx.ui.spinner(rx.ui.text("x"), loading=S.flag))
P("avatar", lambda: rx.ui.avatar(src="/x.png", fallback="AB", size="3"))
P("text as_", lambda: rx.ui.text("x", as_="span", trim="both", truncate=True))
P("heading as_", lambda: rx.ui.heading("x", as_="h3"))
P("text.em etc", lambda: rx.ui.text(rx.ui.text.em("a"), rx.ui.text.strong("b"), rx.ui.text.kbd("c"), rx.ui.text.quote("d")))
P("link external", lambda: rx.ui.link("x", href="https://example.com", is_external=True, underline="always"))
P("markdown in card", lambda: rx.ui.card(rx.markdown("# hi\n\n**b**")))
P("on_mount", lambda: rx.ui.box("x", on_mount=S.set_color("x")))
P("event chain", lambda: rx.ui.button("x", on_click=[S.set_color("a"), rx.toast("hi")]))
P("stop_propagation", lambda: rx.ui.button("x", on_click=S.set_color("a").stop_propagation))
P("custom_attrs/data", lambda: rx.ui.box("x", data_testid="t", aria_label="l", custom_attrs={"data-x": "1"}))
P("key", lambda: rx.ui.box("x", key="k"))
P("card as link", lambda: rx.ui.card(rx.link("x", href="/"), as_child=True))
P("grid columns", lambda: rx.ui.grid("a", "b", columns="2", spacing="3", rows="auto"))
P("stack bg", lambda: rx.ui.vstack("a", bg="red", background_color=rx.color("gray", 3), border="1px solid red"))
P("border shorthand color var", lambda: rx.ui.box("a", border=f"1px solid {rx.color('gray', 6)}"))
P("box_shadow", lambda: rx.ui.box("a", box_shadow="0 0 0 1px red, 0 2px 4px blue"))
P("background gradient", lambda: rx.ui.box("a", background="linear-gradient(red, blue)"))
P("transition", lambda: rx.ui.box("a", transition="all 0.2s ease"))
P("animation shorthand", lambda: rx.ui.box("a", animation="spin 1s linear infinite"))
P("popover", lambda: rx.ui.popover.root(rx.ui.popover.trigger(rx.ui.button("x")), rx.ui.popover.content(rx.ui.popover.close(rx.ui.button("c")))))
P("hover_card", lambda: rx.ui.hover_card.root(rx.ui.hover_card.trigger(rx.ui.link("x")), rx.ui.hover_card.content("c")))
P("context_menu", lambda: rx.ui.context_menu.root(rx.ui.context_menu.trigger(rx.ui.box("x")), rx.ui.context_menu.content(rx.ui.context_menu.item("a", shortcut="⌘ E"))))
P("alert_dialog", lambda: rx.ui.alert_dialog.root(rx.ui.alert_dialog.trigger(rx.ui.button("x")), rx.ui.alert_dialog.content(rx.ui.alert_dialog.title("t"), rx.ui.alert_dialog.description("d"), rx.ui.alert_dialog.cancel(rx.ui.button("c")), rx.ui.alert_dialog.action(rx.ui.button("a")))))
P("drawer", lambda: rx.ui.drawer.root(rx.ui.drawer.trigger(rx.ui.button("x")), rx.ui.drawer.overlay(), rx.ui.drawer.portal(rx.ui.drawer.content("c")), direction="left"))
P("scroll_area", lambda: rx.ui.scroll_area(rx.ui.text("x"), type="always", scrollbars="vertical", style={"height": 100}))
P("data_list", lambda: rx.ui.data_list.root(rx.ui.data_list.item(rx.ui.data_list.label("l"), rx.ui.data_list.value("v"))))
P("callout.root", lambda: rx.ui.callout.root(rx.ui.callout.icon(rx.icon("info")), rx.ui.callout.text("t")))
P("badge var scheme", lambda: rx.ui.badge("x", color_scheme=S.color, variant=rx.cond(S.flag, "solid", "soft")))
P("checkbox no text", lambda: rx.ui.checkbox(checked=S.flag, on_change=S.set_flag))
P("switch text", lambda: rx.ui.switch("label"))
P("slider default", lambda: rx.ui.slider(default_value=[50], on_value_commit=S.set_n))
P("slider scalar", lambda: rx.ui.slider(default_value=50))
P("progress", lambda: rx.ui.progress(value=S.n, max=10))
P("inset", lambda: rx.ui.card(rx.ui.inset(rx.image(src="/x.png"), side="top")))
P("center/spacer", lambda: rx.ui.hstack(rx.ui.center("x"), rx.ui.spacer(), rx.ui.text("y")))
P("separator", lambda: rx.ui.separator(orientation="vertical", size="4"))
P("divider", lambda: rx.ui.divider())
P("list", lambda: rx.ui.unordered_list(rx.ui.list_item("a"), rx.ui.list_item("b")))
P("list ns", lambda: rx.ui.list.unordered(rx.ui.list.item("a")))
P("code", lambda: rx.ui.code("x = 1"))
P("blockquote", lambda: rx.ui.blockquote("q"))
P("container", lambda: rx.ui.container("x", size="3"))
P("section", lambda: rx.ui.section("x", size="2"))
P("aspect_ratio", lambda: rx.ui.aspect_ratio(rx.ui.box("x"), ratio=16 / 9))
P("checkbox_group", lambda: rx.ui.checkbox_group.root(rx.ui.checkbox_group.item("a", value="a"), default_value=["a"]))
P("radio_cards", lambda: rx.ui.radio_cards.root(rx.ui.radio_cards.item("a", value="a"), default_value="a"))
P("tabs foreach", lambda: rx.ui.tabs.root(rx.ui.tabs.list(rx.foreach(S.items, lambda i: rx.ui.tabs.trigger(i, value=i))), rx.foreach(S.items, lambda i: rx.ui.tabs.content(i, value=i))))
P("accordion foreach", lambda: rx.ui.accordion.root(rx.foreach(S.items, lambda i: rx.ui.accordion.item(header=i, content=i, value=i))))
P("form field", lambda: rx.ui.form.root(rx.ui.form.field(rx.ui.form.label("Email"), rx.ui.form.control(rx.ui.input(type="email"), as_child=True), rx.ui.form.message("bad", match="typeMismatch"), name="email"), rx.ui.form.submit(rx.ui.button("go"), as_child=True)))
P("dynamic component in state", lambda: rx.ui.box(S.comp) if hasattr(S, "comp") else rx.ui.box("skip"))
P("rx.ui.button class type", lambda: print("   ", type(rx.ui.button("x")).__mro__[:4]) or rx.ui.box())
