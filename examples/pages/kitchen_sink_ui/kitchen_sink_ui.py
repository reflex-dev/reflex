"""The kitchen sink on the compiled components of `rx.ui`."""

import reflex as rx

import kitchen_sink

app = rx.App()
app.add_page(lambda: kitchen_sink.page(rx.ui), route="/", title="Acme settings")
