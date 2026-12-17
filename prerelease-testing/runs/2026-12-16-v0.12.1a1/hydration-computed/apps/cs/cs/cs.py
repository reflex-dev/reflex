"""#8029 probe: client state setters vs readers, render counts."""

import os

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__

cnt = rx.client_state(0, name="cnt")
txt = rx.client_state("", name="txt")
show = rx.client_state(False, name="show")
dup_a = rx.client_state(0, name="dup")
dup_b = rx.client_state(0, name="dup")
local = rx.client_state(0)
leg = rx._x.client_state("leg", 0)


class S(rx.State):
    items: list[int] = [7, 8, 9]
    got: str = ""
    seed: str = "seed0"

    @rx.event
    def push_cnt(self):
        return cnt.push(42)

    @rx.event
    def ask(self):
        return cnt.retrieve(S.receive)

    @rx.event
    def receive(self, value: int):
        self.got = str(value)


seeded = rx.client_state(S.seed + "!", name="seeded")
lseeded = rx.client_state(S.seed + "?")


@rx.memo
def memo_seed_setter() -> rx.Component:
    return rx.button("memo seed", on_click=seeded.set("m"), id="memo_seed_setter")


@rx.memo
def memo_setter(label: str) -> rx.Component:
    return rx.button(label, on_click=cnt.set(10), id="memo_setter")


@rx.memo
def memo_reader() -> rx.Component:
    return rx.text(cnt.value, id="memo_reader")


@rx.memo
def memo_both() -> rx.Component:
    return rx.button(cnt.value, on_click=cnt.set(cnt.value + 5), id="memo_both")


@rx.memo
def memo_local_setter() -> rx.Component:
    return rx.button("local+100 (memo)", on_click=local.set(100), id="memo_local_setter")


def index():
    return rx.vstack(
        rx.text(rx.State.is_hydrated.to_string(), id="hydrated"),
        rx.button("set 1", on_click=cnt.set(1), id="setter_btn"),
        rx.button("inc", on_click=cnt.set(lambda v: v + 1), id="inc_btn"),
        rx.button("bare", on_click=cnt.set, id="bare_btn"),  # forwards the click event?
        rx.text(cnt.value, id="reader"),
        rx.button(cnt.value, on_click=cnt.set(cnt.value + 1), id="both_btn"),
        rx.cond(cnt.value > 2, rx.text("big", id="big"), rx.text("small", id="small")),
        memo_setter(label="memo set 10"),
        memo_reader(),
        memo_both(),
        rx.hstack(
            rx.foreach(
                S.items,
                lambda it: rx.button(it, on_click=cnt.set(it), id="fe_" + it.to_string()),
            ),
            id="fe_box",
        ),
        rx.hstack(
            rx.foreach(
                S.items,
                lambda it: rx.button(
                    cnt.value + it, on_click=cnt.set(cnt.value + it), id="feb_" + it.to_string()
                ),
            ),
        ),
        rx.input(on_change=txt.set, id="inp"),
        rx.input(value=txt.value, on_change=txt.set, id="inp_ctl"),
        rx.text(txt.value, id="txt_reader"),
        rx.button("show", on_click=show.set(lambda v: ~v), id="show_btn"),
        rx.cond(show.value, rx.text(cnt.value, id="late_reader")),
        rx.button("dup set 3", on_click=dup_a.set(3), id="dup_setter"),
        rx.text(dup_b.value, id="dup_reader"),
        rx.button("local+1", on_click=local.set(lambda v: v + 1), id="local_setter"),
        memo_local_setter(),
        rx.text(local.value, id="local_reader"),
        rx.button("leg set 5", on_click=leg.set(5), id="leg_setter"),
        rx.text(leg.value, id="leg_reader"),
        rx.button("seed set", on_click=seeded.set("x"), id="seed_setter"),
        memo_seed_setter(),
        rx.text(seeded.value, id="seed_reader"),
        rx.button("lseed set", on_click=lseeded.set("y"), id="lseed_setter"),
        rx.text(lseeded.value, id="lseed_reader"),
        rx.button("push 42", on_click=S.push_cnt, id="push_btn"),
        rx.button("retrieve", on_click=S.ask, id="ask_btn"),
        rx.text(S.got, id="got"),
        rx.link("other", href="/other", id="nav_other"),
    )


def other():
    return rx.vstack(
        rx.text(rx.State.is_hydrated.to_string(), id="hydrated"),
        rx.text(cnt.value, id="other_reader"),
        rx.text(local.value, id="other_local_reader"),
        rx.button("set 77", on_click=cnt.set(77), id="other_setter"),
        rx.link("index", href="/", id="nav_index"),
    )


app = rx.App()
app.add_page(index)
app.add_page(other, route="/other")
