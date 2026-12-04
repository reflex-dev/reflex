"""id-only controls hidden inside @rx.memo / ComponentState / a custom Component: warned? submitted?"""

import json

import reflex as rx


class MS(rx.State):
    got: str = ""
    count: int = 0

    @rx.event
    def on_dict(self, form_data: dict):
        self.count += 1
        self.got = json.dumps(form_data, sort_keys=True)


@rx.memo
def memo_fields(label: str) -> rx.Component:
    return rx.vstack(
        rx.text(label),
        rx.input(id="memo_id_only", default_value="v_memo_id"),
        rx.input(name="memo_named", default_value="v_memo_named"),
    )


class CS(rx.ComponentState):
    v: str = "cs"

    @classmethod
    def get_component(cls, **props):
        return rx.vstack(
            rx.input(id="cs_id_only", default_value="v_cs_id"),
            rx.input(name="cs_named", default_value="v_cs_named"),
        )


def index():
    return rx.vstack(
        rx.el.pre(MS.got, id="got"),
        rx.text(MS.count, id="count"),
        rx.form(
            memo_fields(label="memo"),
            CS.create(),
            rx.cond(MS.count >= 0, rx.input(id="cond_id_only", default_value="v_cond_id")),
            rx.input(id="plain_id_only", default_value="v_plain"),
            rx.button("submit", type="submit", id="submit"),
            on_submit=MS.on_dict,
        ),
    )


app = rx.App()
app.add_page(index)
