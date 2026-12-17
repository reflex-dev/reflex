import reflex as rx


class Item(rx.Model, table=True):
    name: str
