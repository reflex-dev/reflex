"""QA app for #8224: linked rx.SharedState with substates, private values, yields, bg tasks."""

import asyncio
import os

import reflex as rx

assert f"/envs/{os.environ.get('EXPECT_VENV', 'new')}/" in rx.__file__, rx.__file__


class Room(rx.SharedState):
    title: str = "default-title"
    items: list[str] = []
    _backend_secret: str = ""

    @rx.var
    def is_linked(self) -> bool:
        return bool(self._linked_to)

    @rx.var
    def n_items(self) -> int:
        return len(self.items)

    @rx.var
    def backend_view(self) -> str:
        return f"bk:{self._backend_secret}"

    @rx.event
    async def link(self, form_data: dict):
        await self._link_to(form_data["v"])

    @rx.event
    async def unlink(self, form_data: dict | None = None):
        return await self._unlink()

    @rx.event
    def set_title(self, form_data: dict):
        self.title = form_data["v"]

    @rx.event
    def set_backend(self, form_data: dict):
        self._backend_secret = form_data["v"]

    @rx.event
    def add_item(self, form_data: dict):
        self.items.append(form_data["v"])

    @rx.event
    async def yield_then(self, form_data: dict):
        v = form_data["v"]
        # different vars before and after the yield
        self.items.append(f"{v}-pre")
        yield
        await asyncio.sleep(1.0)
        self.title = f"{v}-post"

    @rx.event
    async def mod_then_unlink(self, form_data: dict):
        # change the linked state, then unlink in the same event
        self.title = form_data["v"]
        return await self._unlink()

    @rx.event
    async def unlink_then_mod(self, form_data: dict):
        # unlink, then write (should land in the private copy)
        ev = await self._unlink()
        room = await self.get_state(Room)
        room.title = form_data["v"]
        return ev

    @rx.event(background=True)
    async def bg_add(self, form_data: dict):
        n = int(form_data["v"] or 3)
        for i in range(n):
            async with self:
                self.items.append(f"bg{i}")
            await asyncio.sleep(0.2)


class RoomSub(Room):
    note: str = "default-note"
    counter: int = 0

    @rx.var
    def note_upper(self) -> str:
        return self.note.upper()

    @rx.event
    def set_note(self, form_data: dict):
        self.note = form_data["v"]

    @rx.event
    def inc(self, form_data: dict | None = None):
        self.counter += 1


class Priv(rx.State):
    secret: str = "nosecret"
    pid: int = 0

    @rx.event
    def set_secret(self, form_data: dict):
        self.secret = form_data["v"]
        self.pid = os.getpid()

    @rx.event
    async def set_note_via_priv(self, form_data: dict):
        sub = await self.get_state(RoomSub)
        sub.note = form_data["v"]

    @rx.var
    async def view(self) -> str:
        sub = await self.get_state(RoomSub)
        return f"{self.secret}|{sub.note}|{sub.counter}"

    @rx.var
    async def title_view(self) -> str:
        room = await self.get_state(Room)
        return f"T:{room.title}"


def act(name: str, handler) -> rx.Component:
    return rx.form(
        rx.hstack(
            rx.input(name="v", id=f"in_{name}", placeholder=name),
            rx.button(name, id=f"btn_{name}", type="submit"),
        ),
        on_submit=handler,
        reset_on_submit=True,
    )


def index() -> rx.Component:
    return rx.vstack(
        rx.heading("shared"),
        rx.text("linked: ", rx.text.span(rx.cond(Room.is_linked, "yes", "no"), id="linked")),
        rx.text(Room.title, id="title"),
        rx.text(Room.n_items, id="n_items"),
        rx.text(Room.backend_view, id="backend_view"),
        rx.box(rx.foreach(Room.items, lambda i: rx.text(i, class_name="item")), id="items"),
        rx.text(RoomSub.note, id="note"),
        rx.text(RoomSub.note_upper, id="note_upper"),
        rx.text(RoomSub.counter, id="counter"),
        rx.text(Priv.secret, id="secret"),
        rx.text(Priv.pid, id="pid"),
        rx.text(Priv.view, id="view"),
        rx.text(Priv.title_view, id="title_view"),
        act("link", Room.link),
        act("unlink", Room.unlink),
        act("set_title", Room.set_title),
        act("set_backend", Room.set_backend),
        act("add_item", Room.add_item),
        act("yield_then", Room.yield_then),
        act("mod_then_unlink", Room.mod_then_unlink),
        act("unlink_then_mod", Room.unlink_then_mod),
        act("bg_add", Room.bg_add),
        act("set_note", RoomSub.set_note),
        act("inc", RoomSub.inc),
        act("set_secret", Priv.set_secret),
        act("set_note_via_priv", Priv.set_note_via_priv),
        rx.link("page2", href="/page2", id="to_page2"),
    )


def page2() -> rx.Component:
    return rx.vstack(
        rx.text(Room.title, id="title"),
        rx.text(RoomSub.note, id="note"),
        rx.link("home", href="/", id="to_home"),
    )


class RC(rx.State):
    n: int = 0
    ticks: int = 0
    bg_status: str = "idle"

    @rx.event
    def inc(self):
        self.n += 1

    @rx.event(background=True)
    async def run_bg(self):
        async with self:
            self.bg_status = "running"
        for _ in range(40):
            async with self:
                self.ticks += 1
            await asyncio.sleep(0.5)
        async with self:
            self.bg_status = "done"


def redis_page() -> rx.Component:
    return rx.vstack(
        rx.text(RC.n, id="rc_n"),
        rx.text(RC.ticks, id="rc_ticks"),
        rx.text(RC.bg_status, id="rc_bg"),
        rx.button("inc", id="rc_inc", on_click=RC.inc),
        rx.button("bg", id="rc_bgbtn", on_click=RC.run_bg),
    )


class Evt(rx.State):
    progress: int = 0
    counter: int = 0
    worker_pids: list[int] = []

    @rx.event(background=True)
    async def prog(self):
        for _ in range(5):
            await asyncio.sleep(0.1)
            async with self:
                self.progress += 1
                if os.getpid() not in self.worker_pids:
                    self.worker_pids.append(os.getpid())

    @rx.event(background=True)
    async def count20(self):
        for _ in range(20):
            async with self:
                self.counter += 1
            await asyncio.sleep(0.01)

    @rx.event
    def start(self):
        return [Evt.prog] + [Evt.count20] * 5


def evt_page() -> rx.Component:
    return rx.vstack(
        rx.text(Evt.progress, id="ev_progress"),
        rx.text(Evt.counter, id="ev_counter"),
        rx.text(Evt.worker_pids.join(","), id="ev_pids"),
        rx.button("start", id="ev_start", on_click=Evt.start),
    )


app = rx.App()
app.add_page(evt_page, route="/evt")
app.add_page(redis_page, route="/redis")
app.add_page(index)
app.add_page(page2, route="/page2")
