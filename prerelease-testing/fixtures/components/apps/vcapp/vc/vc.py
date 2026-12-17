"""Verifier app for #8233 (dialog close submit) and #8279 (toast portal)."""

import os

import reflex as rx

EXPECT = os.environ.get("EXPECT_VENV", "")  # <venv name>; unset: any venv
assert f"/envs/{EXPECT}/".replace("//", "/") in rx.__file__, rx.__file__

TOASTER = os.environ.get("QA_TOASTER", "inline")  # inline | app | default
ACCENT = os.environ.get("QA_ACCENT", "")  # e.g. "grass"


class S(rx.State):
    log: list[str] = []
    label: str = "Save"
    busy: bool = False

    @rx.event
    def note(self, case: str):
        self.log.append(f"{case}:note")

    @rx.event
    def record(self, form_data: dict):
        self.log.append(f"{form_data.get('case')}:record:{form_data.get('name')}")

    @rx.event
    def reset_log(self):
        self.log = []


def note(case):
    return lambda: S.note(case)


# Each case: (id, root namespace, content, close-wrapper builder)
CASES = {
    "A": ("dialog", lambda c: rx.dialog.close(rx.button("Save", on_click=note(c)))),
    "B": ("dialog", lambda c: rx.dialog.close(rx.hstack(rx.button("Save")))),
    "C": ("dialog", lambda c: rx.dialog.close(rx.button("Save"))),
    "D": ("dialog", lambda c: rx.dialog.close(rx.button("Save", type="submit", on_click=note(c)))),
    "E": ("alert", lambda c: rx.alert_dialog.action(rx.button("Save", on_click=note(c)))),
    "F": ("alert", lambda c: rx.alert_dialog.action(rx.button("Save"))),
    "G": ("dialog", lambda c: rx.dialog.close(rx.el.button("Save", on_click=note(c)))),
    "H": ("dialog", lambda c: rx.dialog.close(rx.el.button("Save"))),
    "I": ("dialog", lambda c: rx.dialog.close(rx.button("Save", type="submit"))),
    "J": ("alert", lambda c: rx.alert_dialog.action(rx.button("Save", type="submit", on_click=note(c)))),
    "K": ("dialog", lambda c: rx.dialog.close(rx.button(S.label))),
    "L": ("dialog", lambda c: rx.dialog.close(rx.button("Save", disabled=S.busy))),
}


def case_dialog(case, kind, close):
    ns = rx.dialog if kind == "dialog" else rx.alert_dialog
    return ns.root(
        ns.trigger(rx.button(f"Open {case}")),
        ns.content(
            ns.title(f"Case {case}"),
            rx.form(
                rx.el.input(type="hidden", name="case", value=case),
                rx.input(name="name", id=f"in-{case}"),
                close(case),
                on_submit=S.record,
                reset_on_submit=False,
            ),
        ),
    )


def index():
    return rx.vstack(
        rx.button("Reset", on_click=S.reset_log, id="reset"),
        rx.text(S.log.to_string(), id="log"),
        *[case_dialog(c, k, f) for c, (k, f) in CASES.items()],
    )


TOAST_STYLE = {"background": rx.color("accent", 3), "color": rx.color("accent", 11)}


def toast_page():
    children = [
        rx.button("Plain toast", on_click=rx.toast("plain message"), id="t-plain"),
        rx.button(
            "Styled per-call toast",
            on_click=rx.toast("percall message", style=TOAST_STYLE),
            id="t-percall",
        ),
        rx.box("accent probe", id="probe", background=rx.color("accent", 3)),
    ]
    if TOASTER == "inline":
        children.insert(0, rx.toast.provider(toast_options=rx.toast.options(style=TOAST_STYLE)))
    return rx.container(*children)


kw = {}
if TOASTER == "inline":
    kw["toaster"] = None
elif TOASTER == "app":
    kw["toaster"] = rx.toast.provider(toast_options=rx.toast.options(style=TOAST_STYLE))
if ACCENT:
    kw["theme"] = rx.theme(accent_color=ACCENT)

app = rx.App(**kw)
app.add_page(index, route="/")
app.add_page(toast_page, route="/toast")
