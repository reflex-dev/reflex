"""A stateless app of plain elements: no state, no event, no theme."""

import reflex as rx

import elements

app = rx.App(enable_state=False)
app.add_page(
    lambda: elements.landing(rx.el.a("Get started", href="#docs")),
    route="/",
    title="Acme",
)
