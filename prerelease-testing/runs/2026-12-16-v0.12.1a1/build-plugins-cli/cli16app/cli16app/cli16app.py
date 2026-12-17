import reflex as rx


class S(rx.State):
    n: int = 0


def index():
    return rx.text(S.n)


app = rx.App()
app.add_page(index)
