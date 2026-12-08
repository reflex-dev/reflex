import reflex as rx

from .helpers import label


class State(rx.State):
    n: int = 0


from newname.pages.about import about_page  # noqa: E402


def index():
    return rx.text(label(), State.n)


app = rx.App()
app.add_page(index)
app.add_page(about_page, route="/about")
