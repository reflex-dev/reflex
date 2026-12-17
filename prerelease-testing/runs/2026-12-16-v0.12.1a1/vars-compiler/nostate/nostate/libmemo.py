"""Stands in for a third-party library: defines rx.memo components at import time, one of them reads state."""
import reflex as rx


class LibState(rx.State):
    label: str = "lib"


@rx.memo
def lib_state_badge() -> rx.Component:
    return rx.badge(LibState.label)


@rx.memo
def lib_pure_card(title: rx.Var[str]) -> rx.Component:
    return rx.card(rx.heading(title), *([rx.text("useStateContext( literal text")] if __import__("os").environ.get("LITERAL", "1") == "1" else []))
