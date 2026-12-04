import reflex as rx


class HS(rx.State):
    n: int = 0


def index():
    return rx.text("hooks ", HS.n, id="t")


app = rx.App()
app.add_page(index)
# touched
