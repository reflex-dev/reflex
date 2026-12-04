"""Radix form changes on a real page: #7724/#7859 (form.field/control), #6876 hidden input bar, #8047 primitive dialog, #7931 avatar alt.

The page is split so each feature can be dropped (env RF_SKIP=dialog,ctrl) when it fails to compile on a version.
"""

import json
import os

import reflex as rx
from reflex_components_radix.primitives.dialog import dialog as pdialog

SKIP = set(filter(None, os.environ.get("RF_SKIP", "").split(",")))
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


class RS(rx.State):
    got: str = ""
    count: int = 0
    hide: bool = True
    itype: str = "hidden"

    @rx.event
    def on_dict(self, form_data: dict):
        self.count += 1
        self.got = json.dumps(form_data, sort_keys=True)

    @rx.event
    def toggle(self):
        self.hide = not self.hide
        self.itype = "text" if self.itype == "hidden" else "hidden"


def ctrl_form():
    return rx.form(
        # #7724: control with only an id, named by its field
        rx.form.field(rx.form.control(rx.input(id="in_id", default_value="v_in_asc"), as_child=True), name="f_in_aschild"),
        # #7859: children rendered as the control without as_child
        rx.form.field(rx.form.control(rx.input(id="in2_id", default_value="v_in")), name="f_in"),
        rx.form.field(rx.form.control(rx.text_area(id="ta_id", default_value="v_ta")), name="f_ta"),
        rx.form.field(rx.form.control(rx.el.input(id="elin_id", default_value="v_elin")), name="f_elin"),
        rx.form.field(rx.form.control(rx.el.textarea(id="elta_id", default_value="v_elta")), name="f_elta"),
        rx.form.field(
            rx.form.control(
                rx.el.select(rx.el.option("o1", value="o1"), rx.el.option("o2", value="o2"), id="elsel_id", default_value="o2")
            ),
            name="f_elsel",
        ),
        # control's own name overrides the field's
        rx.form.field(rx.form.control(rx.input(name="own_name", default_value="v_own")), name="f_own"),
        rx.form.submit(rx.button("submit", id="submit_ctrl")),
        on_submit=RS.on_dict,
        id="ctrl_form",
    )


def hidden_section():
    return rx.vstack(
        rx.text("hidden inputs below", id="hidden_label"),
        rx.box(rx.input(type="hidden", name="h_static", value="x"), id="box_type_hidden"),
        rx.box(rx.input(hidden=True, default_value="y"), id="box_hidden_true"),
        rx.box(rx.input(hidden=RS.hide, default_value="z"), id="box_hidden_state"),
        rx.box(rx.input(type=RS.itype, default_value="w"), id="box_type_state"),
        rx.box(rx.input(hidden=True, display="block", default_value="d"), id="box_hidden_display"),
        rx.box(rx.input(default_value="visible"), id="box_visible"),
        rx.button("toggle", on_click=RS.toggle, id="toggle"),
        rx.text("end", id="hidden_end"),
    )


def dialog_section():
    return pdialog.root(
        rx.text("sibling text in root", id="dlg_sibling"),
        rx.box(pdialog.trigger(rx.button("open primitive dialog", id="dlg_open"))),
        pdialog.content(
            pdialog.title("Prim title"),
            pdialog.description("Prim desc"),
            pdialog.close(rx.button("close", id="dlg_close")),
            id="dlg_content",
        ),
    )


def index():
    return rx.vstack(
        rx.heading("radixform"),
        rx.el.pre(RS.got, id="got"),
        rx.text(RS.count, id="count"),
        *([] if "ctrl" in SKIP else [ctrl_form()]),
        hidden_section(),
        *([] if "dialog" in SKIP else [dialog_section()]),
        rx.avatar(src=PNG, fallback="AB", alt="Alice avatar", id="avatar"),
    )


app = rx.App()
app.add_page(index)
