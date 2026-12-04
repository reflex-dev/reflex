"""Form zoo: records exactly what each on_submit handler receives (runs on 0.11 and 0.12)."""

import json
from typing import TypedDict

import reflex as rx


class TD(TypedDict, total=False):
    td_name: str
    td_cb: bool
    td_sw: bool
    range: list[str]
    td_num: int


def _dump(kind: str, form_data) -> str:
    if isinstance(form_data, rx.form.FormData):
        data = {
            "items": {k: form_data[k] for k in form_data},
            "getlist": {k: form_data.getlist(k) for k in form_data},
        }
    else:
        data = form_data
    return json.dumps(
        {"handler": kind, "type": type(form_data).__name__, "data": data},
        sort_keys=True,
        default=repr,
    )


class FS(rx.State):
    got: str = ""
    count: int = 0
    items: list[str] = ["x", "y"]
    dyn_hidden: bool = True

    @rx.event
    def on_dict(self, form_data: dict):
        self.count += 1
        self.got = _dump("dict", form_data)

    @rx.event
    def on_noann(self, form_data):
        self.count += 1
        self.got = _dump("noann", form_data)

    @rx.event
    def on_td(self, form_data: TD):
        self.count += 1
        self.got = _dump("td", form_data)

    @rx.event
    def on_fd(self, form_data: rx.form.FormData):
        self.count += 1
        self.got = _dump("formdata", form_data)

    @rx.event
    def toggle_hidden(self):
        self.dyn_hidden = not self.dyn_hidden


def zoo_controls(prefix: str):
    """The same set of controls, prefixed so each form's keys are distinct."""
    p = prefix
    return [
        rx.input(id=f"{p}id_only_input", default_value="v_id_only_input"),
        rx.input(id=f"{p}same", name=f"{p}same", default_value="v_same"),
        rx.input(name=f"{p}name_only", default_value="v_name_only"),
        rx.input(id=f"{p}idx", name=f"{p}namex", default_value="v_id_ne_name"),
        # id equal to another control's name: did id replace the named value?
        rx.input(name=f"{p}dup", default_value="v_dup_by_name"),
        rx.input(id=f"{p}dup", default_value="v_dup_by_id"),
        rx.text_area(id=f"{p}ta_id_only", default_value="v_ta_id"),
        rx.text_area(name=f"{p}ta_named", default_value="v_ta_named"),
        rx.select(["s1", "s2"], default_value="s2", name=f"{p}sel_named"),
        rx.select(["s1", "s2"], default_value="s1", id=f"{p}sel_id_only"),
        rx.checkbox(id=f"{p}cb_id_only", default_checked=True),
        rx.checkbox(name=f"{p}cb_named", default_checked=True),
        rx.checkbox(name=f"{p}cb_named_off"),
        rx.switch(id=f"{p}sw_id_only", default_checked=True),
        rx.switch(name=f"{p}sw_named", default_checked=True),
        rx.radio_group(["r1", "r2"], default_value="r1", name=f"{p}rg_named"),
        rx.radio_group(["r1", "r2"], default_value="r2", id=f"{p}rg_id_only"),
        rx.slider(default_value=[40], name=f"{p}slider1"),
        rx.slider(default_value=[20, 80], name=f"{p}range"),
        rx.slider(default_value=[30], id=f"{p}slider_id_only"),
        rx.el.input(id=f"{p}el_input_id_only", default_value="v_el_id"),
        rx.el.input(name=f"{p}el_input_named", default_value="v_el_named"),
        rx.el.textarea(id=f"{p}el_ta_id_only", default_value="v_el_ta_id"),
        rx.el.select(
            rx.el.option("o1", value="o1"),
            rx.el.option("o2", value="o2"),
            id=f"{p}el_sel_id_only",
            default_value="o2",
        ),
        rx.el.select(
            rx.el.option("o1", value="o1"),
            rx.el.option("o2", value="o2"),
            name=f"{p}el_sel_named",
            default_value="o1",
        ),
        rx.form.field(
            rx.form.label("field"),
            rx.form.control(rx.input(default_value="v_field_ctrl"), as_child=True),
            name=f"{p}field_named",
        ),
        rx.foreach(
            FS.items,
            lambda it: rx.input(name=f"{p}fe_" + it, default_value="v_fe_" + it),
        ),
        rx.foreach(
            FS.items,
            lambda it: rx.input(id=f"{p}fid_" + it, default_value="v_fid_" + it),
        ),
        rx.input(type="hidden", name=f"{p}hidden_named", value="v_hidden_named"),
        rx.input(type="hidden", id=f"{p}hidden_id_only", value="v_hidden_id"),
        rx.input(id=f"{p}disabled_id_only", disabled=True, default_value="v_dis"),
    ]


def index():
    return rx.vstack(
        rx.heading("formzoo"),
        rx.el.pre(FS.got, id="got"),
        rx.text(FS.count, id="count"),
        rx.form(
            *zoo_controls("a_"),
            rx.button("submit dict", type="submit", id="submit_dict"),
            on_submit=FS.on_dict,
            id="form_dict",
        ),
        rx.form(
            *zoo_controls("b_"),
            rx.button("submit noann", type="submit", id="submit_noann"),
            on_submit=FS.on_noann,
            reset_on_submit=True,
        ),
        rx.form(
            *zoo_controls("c_"),
            rx.button("submit fd", type="submit", id="submit_fd"),
            on_submit=FS.on_fd,
        ),
        rx.form(
            rx.input(name="td_name", default_value="v_td_name"),
            rx.checkbox(name="td_cb", default_checked=True),
            rx.switch(name="td_sw"),
            rx.slider(default_value=[20, 80], name="range"),
            rx.input(id="td_num", default_value="7"),
            rx.button("submit td", type="submit", id="submit_td"),
            on_submit=FS.on_td,
        ),
    )


app = rx.App()
app.add_page(index)
