"""The kitchen sink on `rx.ui`, under UI SDK's look."""

import reflex as rx

import kitchen_sink

app = rx.App()
app.add_page(lambda: kitchen_sink.page(rx.ui), route="/", title="Acme settings")
