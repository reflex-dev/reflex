"""Dialog/alert-dialog + form patterns as 0.12.0 users wrote them (docs + common variants), for the #8233 upgrade check.

Each section records which handlers ran in State.log so the browser driver can compare prev vs new.
A: 0.12.0 docs dialog example verbatim (untyped Cancel in dialog.close, type=submit Submit in dialog.close).
B: untyped "Save" inside dialog.close inside a form (common pre-0.12.1 pattern).
C: untyped button in alert_dialog.action inside a form.
D: type=submit inside dialog.close + on_click handler on the button (ordering of on_click vs on_submit).
E: dialog.close outside the form + on_click (data_visualisation pattern).
"""

import reflex as rx


class State(rx.State):
    log: list[str] = []

    @rx.event
    def submitted(self, section: str, form_data: dict):
        self.log.append(f"{section}:submit:{form_data.get('name', '')}")

    @rx.event
    def clicked(self, section: str):
        self.log.append(f"{section}:click")

    @rx.event
    def opened(self, section: str, value: bool):
        self.log.append(f"{section}:open:{value}")

    @rx.event
    def clear(self):
        self.log = []


def form_dialog(section: str, buttons, root=rx.dialog, close=None):
    close = close or root.close
    return root.root(
        root.trigger(rx.button(f"Open {section}", id=f"open-{section}")),
        root.content(
            root.title(f"Dialog {section}"),
            rx.form(
                rx.flex(
                    rx.input(name="name", id=f"name-{section}", placeholder="name"),
                    rx.flex(*buttons(close), spacing="3"),
                    direction="column",
                    spacing="3",
                ),
                on_submit=lambda fd: State.submitted(section, fd),
                reset_on_submit=False,
            ),
        ),
        on_open_change=lambda v: State.opened(section, v),
    )


def index() -> rx.Component:
    return rx.vstack(
        rx.heading("dialog form upgrade probe"),
        form_dialog("A", lambda c: [
            c(rx.button("Cancel", variant="soft", color_scheme="gray", id="A-cancel")),
            c(rx.button("Submit", type="submit", id="A-submit")),
        ]),
        form_dialog("B", lambda c: [c(rx.button("Save", id="B-save"))]),
        form_dialog("C", lambda c: [
            rx.alert_dialog.cancel(rx.button("Cancel", id="C-cancel")),
            c(rx.button("Confirm", id="C-confirm")),
        ], root=rx.alert_dialog, close=rx.alert_dialog.action),
        form_dialog("D", lambda c: [c(rx.button("Save", type="submit", id="D-save", on_click=State.clicked("D")))]),
        rx.dialog.root(
            rx.dialog.trigger(rx.button("Open E", id="open-E")),
            rx.dialog.content(
                rx.dialog.title("Dialog E"),
                rx.form(rx.input(name="name", id="name-E"), rx.button("Inner submit", type="submit", id="E-inner"),
                        on_submit=lambda fd: State.submitted("E", fd)),
                rx.dialog.close(rx.button("Submit Item", id="E-item", on_click=State.clicked("E"))),
            ),
        ),
        rx.button("clear", on_click=State.clear, id="clear"),
        rx.text(State.log.join("|"), id="log"),
    )


app = rx.App()
app.add_page(index)
