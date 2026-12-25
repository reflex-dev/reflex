"""Large vars are sent as patches, and loops keep the DOM of unchanged items."""

from __future__ import annotations

import json
import re
from collections.abc import Generator
from typing import Any

import pytest
from playwright.sync_api import Page, WebSocketRoute, expect

from reflex.testing import AppHarness


def StatePatchesApp():
    """App editing a list and a dict large enough for patches."""
    import reflex as rx

    class PatchesState(rx.State):
        rows: list[dict[str, str | int]] = []
        table: dict[str, int] = {}
        color: str = "red"
        loads: int = 0

        @rx.event
        def load(self):
            self.loads += 1
            self.rows = [{"id": i, "name": f"row {i}"} for i in range(200)]
            self.table = {f"k{i}": i for i in range(100)}

        @rx.event
        def edit(self):
            self.rows[5]["name"] = f"{self.rows[5]['name']}!"

        @rx.event
        def insert(self):
            self.rows.insert(1, {"id": len(self.rows), "name": "new"})

        @rx.event
        def remove(self):
            self.rows.pop(0)

        @rx.event
        def edit_outside(self):
            row = self.rows.pop()
            row["name"] = f"{row['name']}#"
            self.rows.append(row)

        @rx.event
        def edit_table(self):
            self.table["k3"] = -1
            del self.table["k0"]

        @rx.event
        def pick(self, name: str):
            self.color = name

        @rx.event(background=True)
        async def edit_in_background(self):
            for _ in range(3):
                async with self:
                    self.rows[6]["name"] = f"{self.rows[6]['name']}?"

    def index():
        return rx.box(
            rx.el.button("edit", id="edit", on_click=PatchesState.edit),
            rx.el.button("insert", id="insert", on_click=PatchesState.insert),
            rx.el.button("remove", id="remove", on_click=PatchesState.remove),
            rx.el.button("outside", id="outside", on_click=PatchesState.edit_outside),
            rx.el.button("table", id="edit-table", on_click=PatchesState.edit_table),
            rx.el.button(
                "background", id="bg", on_click=PatchesState.edit_in_background
            ),
            rx.text(PatchesState.loads, id="loads"),
            rx.el.ul(
                rx.foreach(
                    PatchesState.rows,
                    lambda row: rx.el.li(
                        row["name"],
                        rx.el.input(),
                        key=row["id"],
                        color=PatchesState.color,
                        on_click=PatchesState.pick(row["name"].to(str)),
                    ),
                ),
                id="rows",
            ),
            rx.el.ul(
                rx.foreach(
                    PatchesState.table,
                    lambda item, i: rx.el.li(f"{i} {item[0]}={item[1]}"),
                ),
                id="table",
            ),
        )

    app = rx.App()
    app.add_page(index, on_load=PatchesState.load)


@pytest.fixture(scope="module")
def state_patches_app(
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[AppHarness, None, None]:
    """Start the app with patches on, in dev or production mode.

    Yields:
        The running app harness.
    """
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("REFLEX_STATE_PATCHES", "1")
        with app_harness_env.create(
            root=tmp_path_factory.mktemp("state_patches"),
            app_name=f"statepatches_{app_harness_env.__name__.lower()}",
            app_source=StatePatchesApp,
        ) as harness:
            yield harness


class Wire:
    """The updates a page received, some of which can be lost on the way."""

    def __init__(self, page: Page) -> None:
        """Relay the socket of a page.

        Args:
            page: The page, before it is opened.
        """
        self.updates: list[dict[str, Any]] = []
        self.lose_next_patch = False
        page.route_web_socket(re.compile(r"/_event/"), self._relay)

    def _relay(self, socket: WebSocketRoute) -> None:
        server = socket.connect_to_server()

        def receive(message: str | bytes) -> None:
            if isinstance(message, str) and message.startswith("42/_event,"):
                name, *args = json.loads(message.removeprefix("42/_event,"))
                if name == "event":
                    if self.lose_next_patch and "patches" in args[0]:
                        self.lose_next_patch = False
                        return
                    self.updates.append(args[0])
            socket.send(message)

        server.on_message(receive)

    def take(self) -> list[dict[str, Any]]:
        """Get the kinds of values received since the last call.

        Returns:
            For each update with vars of the app, the names sent whole and the
            names sent as patches.
        """
        taken = []
        for update in self.updates:
            names = {
                kind: sorted(
                    key.removesuffix("_rx_state_")
                    for state, values in update.get(kind, {}).items()
                    if state.endswith("patches_state")
                    for key in values
                )
                for kind in ("delta", "patches")
            }
            if any(names.values()):
                taken.append(names)
        self.updates.clear()
        return taken


PATCHED_ROWS = {"delta": [], "patches": ["rows"]}


@pytest.fixture
def wire(state_patches_app: AppHarness, page: Page) -> Wire:
    """Open the app and wait until it holds the rows.

    Returns:
        The updates of the page.
    """
    assert state_patches_app.frontend_url is not None
    wire = Wire(page)
    page.goto(state_patches_app.frontend_url)
    expect(page.locator("#rows li")).to_have_count(200)
    expect(page.locator("#table li")).to_have_count(100)
    wire.take()
    return wire


def test_changes_arrive_as_patches(wire: Wire, page: Page) -> None:
    """Edits, insertions and removals show, are sent as patches, and keep the DOM."""
    rows = page.locator("#rows li")
    typed = rows.nth(10).locator("input")
    typed.fill("typed")

    page.click("#edit")
    expect(rows.nth(5)).to_have_text("row 5!")
    assert wire.take() == [PATCHED_ROWS]
    page.click("#insert")
    expect(rows.nth(1)).to_have_text("new")
    expect(rows).to_have_count(201)
    assert wire.take() == [PATCHED_ROWS]
    expect(rows.nth(11).locator("input")).to_have_value("typed")
    page.click("#remove")
    expect(rows).to_have_count(200)
    expect(rows.nth(0)).to_have_text("new")
    assert wire.take() == [PATCHED_ROWS]
    expect(rows.nth(10).locator("input")).to_have_value("typed")

    page.click("#bg")
    expect(rows.nth(6)).to_have_text("row 6???")
    assert wire.take() == [PATCHED_ROWS] * 3

    page.click("#outside")
    expect(rows.nth(199)).to_have_text("row 199#")
    assert wire.take() == [PATCHED_ROWS]

    page.click("#edit-table")
    entries = page.locator("#table li")
    expect(entries).to_have_count(99)
    expect(entries.nth(0)).to_have_text("0 k1=1")
    expect(entries.nth(2)).to_have_text("2 k3=-1")
    assert wire.take() == [{"delta": [], "patches": ["table"]}]


def test_rows_render_again_when_other_state_changes(wire: Wire, page: Page) -> None:
    """A handler and a style reading other state are not left outdated."""
    rows = page.locator("#rows li")
    expect(rows.nth(3)).to_have_css("color", "rgb(255, 0, 0)")
    page.click("#edit")
    expect(rows.nth(5)).to_have_text("row 5!")
    # The color is no valid css value then, so the rows fall back to the default.
    rows.nth(5).click(position={"x": 2, "y": 2})
    expect(rows.nth(3)).not_to_have_css("color", "rgb(255, 0, 0)")


def test_lost_patch_is_recovered(wire: Wire, page: Page) -> None:
    """A page that missed a patch gets the var whole, without loading again."""
    rows = page.locator("#rows li")
    loads = page.locator("#loads")
    expect(loads).to_have_text("1")
    wire.lose_next_patch = True
    page.click("#edit")
    page.click("#insert")
    expect(rows.nth(6)).to_have_text("row 5!")
    expect(rows).to_have_count(201)
    assert wire.take() == [PATCHED_ROWS, {"delta": ["rows"], "patches": []}]
    page.click("#edit")
    expect(rows.nth(5)).to_have_text("row 4!")
    assert wire.take() == [PATCHED_ROWS]
    expect(loads).to_have_text("1")


def test_reload_starts_over(wire: Wire, page: Page) -> None:
    """A reloaded page gets whole values first and patches after."""
    page.click("#edit")
    rows = page.locator("#rows li")
    expect(rows.nth(5)).to_have_text("row 5!")
    page.reload()
    expect(rows.nth(5)).to_have_text("row 5")
    expect(page.locator("#loads")).to_have_text("2")
    wire.take()
    page.click("#edit")
    expect(rows.nth(5)).to_have_text("row 5!")
    assert wire.take() == [PATCHED_ROWS]
