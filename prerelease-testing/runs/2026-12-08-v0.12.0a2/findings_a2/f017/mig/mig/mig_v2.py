import enum

import sqlalchemy
import sqlmodel

import reflex as rx


class Status(enum.Enum):
    A = "a"
    B = "b"


class Item(rx.Model, table=True):
    name: str = ""
    status: Status = Status.B
    tags: list[str] = sqlmodel.Field(default=[], sa_column=sqlalchemy.Column(sqlalchemy.JSON, default=[], nullable=True))
    meta: dict = sqlmodel.Field(default={"k": 1}, sa_column=sqlalchemy.Column(sqlalchemy.JSON, default={"k": 1}, nullable=True))


def index():
    return rx.text("mig")


app = rx.App()
app.add_page(index)
