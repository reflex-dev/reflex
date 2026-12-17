"""Dialog/alert-dialog form submission matrix for #8233 (0.12.0 vs 0.12.1a1)."""

import os

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', '')}/".replace('//', '/') in rx.__file__, rx.__file__  # EXPECT_VENV=<venv name>; unset: any venv
print("DLGAPP reflex from", rx.__file__)


class S(rx.State):
    log: list[str] = []
    ctl_open: bool = False
    rows: list[str] = ["row1"]

    @rx.event
    def record(self, form_data: dict):
        sc = form_data.get("scenario", "?")
        rest = ",".join(f"{k}={v}" for k, v in sorted(form_data.items()) if k != "scenario")
        self.log.append(f"submit:{sc}:{rest}")

    @rx.event
    def note(self, what: str):
        self.log.append(f"click:{what}")

    @rx.event
    def set_ctl_open(self, v: bool):
        self.ctl_open = v
        self.log.append(f"open_change:{v}")

    @rx.event
    def clear(self):
        self.log = []


def hidden(sc):
    return rx.el.input(type="hidden", name="scenario", value=sc)


def dlg(sc, form_children, buttons, *, alert=False, form_kwargs=None, root_kwargs=None, outside=None):
    ns = rx.alert_dialog if alert else rx.dialog
    form_kwargs = {"on_submit": S.record, "reset_on_submit": False, **(form_kwargs or {})}
    content = rx.form(
        hidden(sc),
        rx.vstack(*form_children, rx.hstack(*buttons)),
        id=f"form-{sc}",
        **form_kwargs,
    ) if outside is None else rx.vstack(*form_children, rx.hstack(*buttons))
    return rx.box(
        ns.root(
            ns.trigger(rx.button(f"open {sc}", id=f"open-{sc}")),
            ns.content(
                ns.title(f"Dialog {sc}"),
                ns.description(f"scenario {sc}"),
                content,
                id=f"content-{sc}",
            ),
            **(root_kwargs or {}),
        ),
        outside if outside is not None else rx.fragment(),
    )


def name_input(sc, **kw):
    return rx.input(name="name", id=f"name-{sc}", placeholder="name", **kw)


@rx.memo
def memo_btn(label: str, bid: str) -> rx.Component:
    return rx.button(label, id=bid)


@rx.memo
def memo_submit_btn(label: str, bid: str) -> rx.Component:
    return rx.button(label, id=bid, type="submit")


@rx.memo
def memo_dialog() -> rx.Component:
    return dlg("R1", [name_input("R1")], [rx.dialog.close(rx.button("Save", id="save-R1", type="submit"))])


class Editor(rx.ComponentState):
    saved: list[str] = []

    @rx.event
    def save(self, form_data: dict):
        self.saved.append(form_data.get("name", ""))

    @classmethod
    def get_component(cls, **props):
        return rx.box(
            dlg("R3", [name_input("R3")], [rx.dialog.close(rx.button("Save", id="save-R3", type="submit"))],
                form_kwargs={"on_submit": [S.record, cls.save]}),
            rx.text(cls.saved.join(","), id="r3-saved"),
        )


def index():
    C = rx.dialog.close
    A = rx.alert_dialog.action
    X = rx.alert_dialog.cancel
    return rx.vstack(
        rx.heading("dialog form matrix"),
        rx.button("clear", id="clear", on_click=S.clear),
        rx.el.pre(rx.foreach(S.log, lambda l: rx.text(l)), id="log"),
        # A: 0.12.0 docs pattern: Cancel untyped first, Submit typed
        dlg("A", [name_input("A")], [
            C(rx.button("Cancel", id="cancel-A", variant="soft")),
            C(rx.button("Submit", id="save-A", type="submit")),
        ]),
        # B: untyped Save only
        dlg("B", [name_input("B")], [C(rx.button("Save", id="save-B"))]),
        # C: typed Save + Cancel type=button (new recommended)
        dlg("C", [name_input("C")], [
            C(rx.button("Cancel", id="cancel-C", type="button")),
            C(rx.button("Save", id="save-C", type="submit")),
        ]),
        # D: required field, typed save
        dlg("D", [name_input("D", required=True)], [C(rx.button("Save", id="save-D", type="submit"))]),
        # E: required field, untyped save
        dlg("E", [name_input("E", required=True)], [C(rx.button("Save", id="save-E"))]),
        # F: alert dialog, untyped action (destructive confirm form)
        dlg("F", [name_input("F")], [X(rx.button("Keep", id="cancel-F")), A(rx.button("Delete", id="save-F", color_scheme="red"))], alert=True),
        # G: alert dialog, typed action
        dlg("G", [name_input("G")], [X(rx.button("Keep", id="cancel-G", type="button")), A(rx.button("Delete", id="save-G", type="submit"))], alert=True),
        # H: rx.el.button untyped and typed
        dlg("H", [name_input("H")], [C(rx.el.button("el-untyped", id="save-H"))]),
        dlg("H2", [name_input("H2")], [C(rx.el.button("el-typed", id="save-H2", type="submit"))]),
        # I: on_click + typed submit on same button
        dlg("I", [name_input("I")], [C(rx.button("Save", id="save-I", type="submit", on_click=S.note("I")))]),
        # I2: on_click + untyped on same button
        dlg("I2", [name_input("I2")], [C(rx.button("Save", id="save-I2", on_click=S.note("I2")))]),
        # J: icon button typed, clicking the svg
        dlg("J", [name_input("J")], [C(rx.icon_button(rx.icon("check", id="icon-J"), id="save-J", type="submit"))]),
        # K: input type=submit
        dlg("K", [name_input("K")], [C(rx.el.input(type="submit", value="go", id="save-K"))]),
        # L: reset_on_submit=True
        dlg("L", [name_input("L")], [C(rx.button("Save", id="save-L", type="submit"))], form_kwargs={"reset_on_submit": True}),
        # M: controlled dialog
        dlg("M", [name_input("M")], [C(rx.button("Save", id="save-M", type="submit"))], root_kwargs={"open": S.ctl_open, "on_open_change": S.set_ctl_open}),
        # N/N2: form outside dialog via form= attribute
        dlg("N", [rx.input(name="name", id="name-N", form="outer-N")], [C(rx.button("Save", id="save-N", type="submit", form="outer-N"))],
            outside=rx.form(hidden("N"), id="outer-N", on_submit=S.record, reset_on_submit=False)),
        dlg("N2", [rx.input(name="name", id="name-N2", form="outer-N2")], [C(rx.button("Save", id="save-N2", form="outer-N2"))],
            outside=rx.form(hidden("N2"), id="outer-N2", on_submit=S.record, reset_on_submit=False)),
        # O: submit button named with value (submitter data)
        dlg("O", [name_input("O")], [C(rx.button("Approve", id="save-O", type="submit", name="action", value="approve"))]),
        # P: dialog.close wrapping a non-form button (plain close) next to form submit button outside close
        dlg("P", [name_input("P")], [rx.button("Save-noclose", id="save-P", type="submit"), C(rx.button("Close", id="cancel-P"))]),
        # Q: rx.el.form (no reflex handleSubmit? ) 
        # Q: untyped button nested in a layout inside close
        dlg("Q", [name_input("Q")], [C(rx.hstack(rx.button("Save", id="save-Q")))]),
        # Q2: typical edit dialog: untyped Save with on_click (state side effect) inside a form
        dlg("Q2", [name_input("Q2")], [C(rx.button("Cancel", id="cancel-Q2", variant="soft")), C(rx.button("Save", id="save-Q2", on_click=S.note("Q2")))]),
        # S: rx.memo button untyped / typed
        dlg("S", [name_input("S")], [C(memo_btn(label="Save", bid="save-S"))]),
        dlg("S2", [name_input("S2")], [C(memo_submit_btn(label="Save", bid="save-S2"))]),
        # R1: whole dialog inside rx.memo
        memo_dialog(),
        # R2: dialog inside foreach over state
        rx.foreach(S.rows, lambda r: dlg("R2", [name_input("R2")], [C(rx.button("Save " + r, id="save-R2", type="submit"))])),
        # R3: ComponentState
        Editor.create(),
        # --- a2 re-verify additions (FINDING-004 reviewer cases) ---
        # T1: required field, direct untyped Cancel (Radix gives it type=button) + typed Save
        dlg("T1", [name_input("T1", required=True)], [C(rx.button("Cancel", id="cancel-T1", variant="soft")), C(rx.button("Save", id="save-T1", type="submit"))]),
        # T2: required field, untyped Cancel WITH on_click (Flex-wrapped, stays an implicit submitter) + typed Save
        dlg("T2", [name_input("T2", required=True)], [C(rx.button("Cancel", id="cancel-T2", variant="soft", on_click=S.note("T2"))), C(rx.button("Save", id="save-T2", type="submit"))]),
        # T3: required field, untyped Cancel nested in hstack + typed Save
        dlg("T3", [name_input("T3", required=True)], [C(rx.hstack(rx.button("Cancel", id="cancel-T3", variant="soft"))), C(rx.button("Save", id="save-T3", type="submit"))]),
        # T4: required field, untyped Save with on_click only (no typed button)
        dlg("T4", [name_input("T4", required=True)], [C(rx.button("Save", id="save-T4", on_click=S.note("T4")))]),
        # U: type=button + on_click: only closes
        dlg("U", [name_input("U")], [C(rx.button("Close", id="save-U", type="button", on_click=S.note("U")))]),
        # V: alert action, untyped nested in hstack; V2: alert action untyped with on_click
        dlg("V", [name_input("V")], [X(rx.button("Keep", id="cancel-V", type="button")), A(rx.hstack(rx.button("Delete", id="save-V")))], alert=True),
        dlg("V2", [name_input("V2")], [X(rx.button("Keep", id="cancel-V2", type="button")), A(rx.button("Delete", id="save-V2", on_click=S.note("V2")))], alert=True),
        # W: rx.el.button untyped with on_click
        dlg("W", [name_input("W")], [C(rx.el.button("Save", id="save-W", on_click=S.note("W")))]),
        rx.box(id="end"),
        padding="1em",
    )


app = rx.App()
app.add_page(index)
