"""entgrid: rxe ModelWrapper (infinite + SSRM), State-valued column_defs, REST event API, bg task."""

import asyncio
import datetime

import reflex as rx
import sqlmodel
from sqlmodel import Column, DateTime, Field, func

import reflex_enterprise as rxe


class Friend(rx.Model, table=True):
    """Friend row."""

    name: str
    age: int
    owes_me: bool = False
    # no datetime column: the add dialog's datetime failure is the known ENT-32


class Flag(rx.Model, table=True):
    """Verifier: bool defaulting to True, and an Optional[bool]."""

    label: str
    active: bool = True
    maybe: bool | None = None


def _seed():
    engine = rx.model.get_engine()
    sqlmodel.SQLModel.metadata.create_all(engine)
    with sqlmodel.Session(engine) as s:
        if s.exec(sqlmodel.select(Friend)).first() is None:
            for i in range(60):
                s.add(Friend(name=f"Friend {i:02d}", age=20 + i, owes_me=i % 3 == 0))
            s.commit()


_seed()


class FriendSSRM(rxe.ModelWrapperSSRM[Friend]):
    """SSRM wrapper."""


class GridState(rx.State):
    """State-valued column defs (ENT-29) + REST/bg probes."""

    column_defs: list[dict] = [
        {"field": "make", "headerName": "Make"},
        {"field": "price", "headerName": "Price"},
    ]
    rows: list[dict] = [
        {"make": "Tesla", "price": 1},
        {"make": "Ford", "price": 2},
    ]
    counter: int = 0
    bg_ticks: int = 0
    note: str = ""

    @rx.event
    def bump(self, amount: int = 1):
        """Bump the counter (also exposed over REST)."""
        self.counter += amount
        return rx.toast(f"bumped to {self.counter}")

    @rx.event
    def set_note(self, value: str):
        """Set a note (REST + websocket)."""
        self.note = value

    @rx.event(background=True)
    async def ticker(self):
        """Background task: 5 ticks, the 0.12 bg task gets the state itself."""
        for _ in range(5):
            await asyncio.sleep(0.3)
            async with self:
                self.bg_ticks += 1
        async with self:
            self.note = f"bg done {self.bg_ticks}"


def index():
    return rx.vstack(
        rx.heading("entgrid"),
        rx.text("counter: ", rx.text.span(GridState.counter, id="counter")),
        rx.text("note: ", rx.text.span(GridState.note, id="note")),
        rx.text("bg: ", rx.text.span(GridState.bg_ticks, id="bg")),
        rx.button("bump", on_click=GridState.bump(1), id="bump"),
        rx.button("ticker", on_click=GridState.ticker, id="ticker"),
        rx.link("model", href="/model", id="lnk-model"),
        rx.link("ssrm", href="/ssrm", id="lnk-ssrm"),
        rx.link("coldefs", href="/coldefs", id="lnk-coldefs"),
        rxe.ag_grid(
            id="state_grid",
            column_defs=GridState.column_defs,
            row_data=GridState.rows,
            width="400px",
            height="150px",
        ),
    )


def model_page():
    return rx.box(rxe.model_wrapper(model_class=Friend), width="100%", height="60vh")


def ssrm_page():
    return rx.box(FriendSSRM.create(model_class=Friend), width="100%", height="60vh")


def coldefs_page():
    return rx.box(
        rxe.ag_grid(
            id="coldefs_grid",
            column_defs=GridState.column_defs,
            row_data=GridState.rows,
            width="400px",
            height="150px",
        ),
    )


app = rxe.App()
app.add_page(index)
app.add_page(model_page, route="/model")
app.add_page(ssrm_page, route="/ssrm")
app.add_page(coldefs_page, route="/coldefs")
app.add_page(lambda: rx.box(rxe.model_wrapper(model_class=Flag), width="100%", height="60vh"), route="/flags")
