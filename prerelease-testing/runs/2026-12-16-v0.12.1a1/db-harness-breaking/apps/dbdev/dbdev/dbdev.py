import sqlalchemy as sa

import reflex as rx

from .models import Item, Thing


class S(rx.State):
    items: int = 0
    things: int = 0

    @rx.event
    def add(self):
        with rx.session() as s:
            s.add(Item(name="x"))
            s.commit()
            self.items = s.exec(sa.select(sa.func.count()).select_from(Item)).one()[0]
        with rx.session() as s:
            s.execute(sa.insert(Thing).values(label="t"))
            s.commit()
            self.things = s.execute(sa.select(sa.func.count()).select_from(Thing)).scalar_one()


def index():
    return rx.vstack(
        rx.button("add", on_click=S.add, id="add"),
        rx.text("items=", S.items, " things=", S.things, id="counts"),
    )


app = rx.App()
app.add_page(index)
