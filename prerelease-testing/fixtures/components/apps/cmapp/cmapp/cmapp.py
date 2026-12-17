"""Color mode across pages / memo / foreach / nested theme, plus a 500-radix-component stateful page (#8175)."""

import os

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', '')}/".replace('//', '/') in rx.__file__, rx.__file__  # EXPECT_VENV=<venv name>; unset: any venv

N_CARDS = int(os.environ.get("CM_CARDS", "125"))
APPEARANCE = os.environ.get("CM_APPEARANCE", "inherit")


class S(rx.State):
    count: int = 0
    items: list[str] = ["a", "b", "c"]

    @rx.event
    def inc(self):
        self.count += 1


def nav():
    return rx.hstack(
        rx.link("home", href="/", id="nav-home"),
        rx.link("memo", href="/memo", id="nav-memo"),
        rx.link("big", href="/big", id="nav-big"),
        rx.color_mode.button(id="cm-btn"),
        rx.button("toggle", on_click=rx.toggle_color_mode, id="toggle"),
        rx.text(rx.color_mode_cond("MODE-LIGHT", "MODE-DARK"), id="mode-text"),
        rx.text(S.count, id="count"),
    )


def probe_card(cid):
    return rx.card(rx.heading("card", size="2"), rx.badge("b"), rx.button("inc", on_click=S.inc), id=cid)


@rx.memo
def memo_card(label: rx.Var[str]) -> rx.Component:
    return rx.card(rx.text(label), rx.badge(label), rx.switch(), rx.select(["x", "y"]), id="memo-card")


def index():
    return rx.vstack(nav(), probe_card("probe-home"), rx.segmented_control.root(rx.segmented_control.item("a", value="a"), rx.segmented_control.item("b", value="b")), padding="1em")


def memo_page():
    return rx.vstack(
        nav(),
        memo_card(label="memo"),
        rx.foreach(S.items, lambda it: rx.card(rx.text(it), rx.badge(it), class_name="fe-card")),
        rx.theme(rx.card(rx.text("forced light"), id="forced-light"), appearance="light"),
        rx.theme(rx.card(rx.text("forced dark"), id="forced-dark"), appearance="dark"),
        padding="1em",
    )


def big():
    return rx.vstack(
        nav(),
        rx.grid(
            *[
                rx.card(
                    rx.heading(f"Card {i} ", S.count, size="2"),
                    rx.text(f"text {i}"),
                    rx.badge(f"b{i}", color_scheme="grass"),
                    rx.button("inc", on_click=S.inc, size="1"),
                    class_name="big-card",
                )
                for i in range(N_CARDS)
            ],
            columns="5",
        ),
        padding="1em",
    )


app = rx.App(theme=rx.theme(appearance=APPEARANCE, accent_color="grass"), style={rx.button: {"font_weight": "700"}})
app.add_page(index)
app.add_page(memo_page, route="/memo")
app.add_page(big, route="/big")
