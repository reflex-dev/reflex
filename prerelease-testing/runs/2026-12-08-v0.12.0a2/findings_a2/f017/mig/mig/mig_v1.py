import enum

import sqlmodel

import reflex as rx


class Status(enum.Enum):
    A = "a"
    B = "b"


class Item(rx.Model, table=True):
    name: str = ""


def index():
    return rx.text("mig")


app = rx.App()
app.add_page(index)
