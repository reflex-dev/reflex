"""A page of one `rx.ui.button`."""

import reflex as rx

app = rx.App()
app.add_page(lambda: rx.ui.button("Save"), route="/", title="Button")
