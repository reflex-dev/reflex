import reflex as rx

from .models import *  # noqa: F403


def index():
    return rx.text("db app")


app = rx.App()
app.add_page(index)
