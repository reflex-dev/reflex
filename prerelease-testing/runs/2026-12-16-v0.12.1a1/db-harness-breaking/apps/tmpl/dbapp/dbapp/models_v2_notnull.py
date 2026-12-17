import reflex as rx
import sqlmodel


def slug_default(context):
    return context.get_current_parameters()["name"].lower()


class Item(rx.Model, table=True):
    name: str
    slug: str = sqlmodel.Field(sa_column_kwargs={"default": slug_default, "nullable": False})
