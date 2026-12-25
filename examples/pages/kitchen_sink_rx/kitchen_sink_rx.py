"""The kitchen sink on the Radix components of `rx`."""

import reflex as rx

import kitchen_sink

app = rx.App()
app.add_page(lambda: kitchen_sink.page(rx), route="/", title="Acme settings")
