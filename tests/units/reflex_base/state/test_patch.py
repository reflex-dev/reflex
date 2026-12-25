"""Tests for sending the changed items of large vars (reflex_base.state.patch)."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import gc
import json
import logging
import operator
import pickle
import random
import weakref
from collections import UserDict, UserList, deque
from collections.abc import Callable
from contextlib import nullcontext
from types import MappingProxyType
from typing import Any, cast

import pytest
import wrapt
from reflex_base.event import Event, get_hydrate_event
from reflex_base.event.context import EventContext
from reflex_base.state import patch
from reflex_base.state.delta import _suppress_delta_recording
from reflex_base.utils import serializers
from reflex_base.utils.format import json_dumps
from reflex_base.utils.types import is_mutable_type

import reflex as rx
from reflex.middleware.hydrate_middleware import HydrateMiddleware
from reflex.state import BaseState, State, StateUpdate, UpdateVarsInternalState

SIZE = 60


@dataclasses.dataclass
class Row:
    """A row with a nested list."""

    name: str
    tags: list[str] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class TreeRow:
    """A row that can hold other rows."""

    name: str
    children: list[TreeRow] = dataclasses.field(default_factory=list)


@dataclasses.dataclass(slots=True)
class SlottedRow:
    """A row without an instance dict."""

    name: str
    extra: Any = None


class PatchState(BaseState):
    """A state with large vars of each kind."""

    rows: list[dict[str, Any]] = []
    numbers: list[int] = []
    table: dict[str, dict[str, Any]] = {}
    records: list[Row] = []
    trees: list[TreeRow] = []
    slotted: list[SlottedRow] = []
    pairs: list[tuple[int, int]] = []

    @rx.var
    def total(self) -> int:
        """Count the rows.

        Returns:
            The number of rows.
        """
        return len(self.rows)


class Browser:
    """Applies updates as `utils/state.js` does."""

    def __init__(self) -> None:
        """Start without any value."""
        self.values: dict[str, Any] = {}
        self.revisions: dict[str, int] = {}
        self.missed: list[str] = []

    def receive(self, update: StateUpdate) -> dict[str, Any]:
        """Apply an update.

        Args:
            update: The update.

        Returns:
            The update as it was sent.
        """
        message = json.loads(json_dumps(update))
        [delta] = message.get("delta", {"": {}}).values()
        [revisions] = message.get("revisions", {"": {}}).values()
        for key, value in delta.items():
            self.values[key] = value
            self.revisions.pop(key, None)
        self.revisions |= revisions
        [patches] = message.get("patches", {"": {}}).values()
        for key, (base, revision, removed, changed) in patches.items():
            if self.revisions.get(key) != base:
                self.missed.append(key)
                continue
            self.revisions[key] = revision
            if isinstance(value := self.values[key], list):
                value = list(value)
                if removed is not None:
                    start, count, inserted = removed
                    value[start : start + count] = inserted
                for index, item in changed.items():
                    value[int(index)] = item
            else:
                value = {k: v for k, v in value.items() if k not in removed} | changed
            self.values[key] = value
        return message


@pytest.fixture
def state() -> PatchState:
    """A state whose browser applies patches and holds every var.

    Returns:
        The state.
    """
    state = PatchState()
    patch.set_enabled(state, True)
    state.rows = [{"id": i, "tags": ["a"]} for i in range(SIZE)]
    state.numbers = list(range(SIZE))
    state.table = {f"k{i}": {"id": i} for i in range(SIZE)}
    state.records = [Row(f"r{i}") for i in range(SIZE)]
    state.trees = [TreeRow(f"t{i}") for i in range(SIZE)]
    state.slotted = [SlottedRow(f"s{i}") for i in range(SIZE)]
    state.pairs = [(i, i) for i in range(SIZE)]
    return state


@pytest.fixture
def browser(state: PatchState) -> Browser:
    """A browser holding the vars of the state.

    Returns:
        The browser.
    """
    browser = Browser()
    send(state, browser)
    return browser


async def _resolved(state: BaseState) -> StateUpdate:
    update = StateUpdate(delta=await state._get_resolved_delta())
    state._clean()
    return update


def send(state: BaseState, browser: Browser) -> dict[str, Any]:
    """Send the changes of a state to a browser.

    Args:
        state: The state.
        browser: The browser.

    Returns:
        The update as it was sent.
    """
    update = StateUpdate(delta=state.get_delta())
    state._clean()
    return browser.receive(update)


def held(browser: Browser, name: str) -> Any:
    """Get what a browser holds of a var.

    Args:
        browser: The browser.
        name: The name of the var.

    Returns:
        The value.
    """
    return browser.values[name + "_rx_state_"]


def encoded(value: Any) -> Any:
    """Get a value as a browser gets it.

    Args:
        value: The value.

    Returns:
        The decoded JSON of the value.
    """
    return json.loads(json_dumps(value))


def edit_row(state: PatchState) -> None:
    """Change one field of a row."""
    state.rows[5]["id"] = -1


def edit_rows_in_loop(state: PatchState) -> None:
    """Change rows read by iterating."""
    for row in state.rows:
        if row["id"] in (3, 9):
            row["id"] = -1


def insert_and_edit(state: PatchState) -> None:
    """Insert a row at the top and change another."""
    state.rows.insert(0, {"id": -2})
    state.rows[10]["id"] = -1


@pytest.mark.parametrize(
    ("name", "change", "expected"),
    [
        pytest.param(
            "rows", edit_row, [None, {"5": {"id": -1, "tags": ["a"]}}], id="edit"
        ),
        pytest.param(
            "rows",
            edit_rows_in_loop,
            [
                None,
                {"3": {"id": -1, "tags": ["a"]}, "9": {"id": -1, "tags": ["a"]}},
            ],
            id="edit-in-loop",
        ),
        pytest.param(
            "rows",
            insert_and_edit,
            [[0, 0, [{"id": -2}]], {"10": {"id": -1, "tags": ["a"]}}],
            id="insert-and-edit",
        ),
        pytest.param(
            "rows", lambda s: s.rows.pop(7), [[7, 1, []], {}], id="remove-row"
        ),
        pytest.param(
            "numbers",
            lambda s: s.numbers.extend([1, 2]),
            [[SIZE, 0, [1, 2]], {}],
            id="extend",
        ),
        pytest.param(
            "numbers",
            lambda s: s.numbers.__setitem__(4, 1000),
            [None, {"4": 1000}],
            id="set-item",
        ),
        pytest.param(
            "table",
            lambda s: s.table["k3"].update(id=-1),
            [[], {"k3": {"id": -1}}],
            id="dict-edit",
        ),
        pytest.param(
            "table",
            lambda s: (s.table.pop("k3"), s.table.update(new={"id": 1})),
            [["k3"], {"new": {"id": 1}}],
            id="dict-remove-and-add",
        ),
        pytest.param(
            "records",
            lambda s: setattr(s.records[2], "name", "x"),
            [None, {"2": {"name": "x", "tags": []}}],
            id="dataclass",
        ),
    ],
)
def test_in_place_change_sends_only_changed_items(
    state: PatchState,
    browser: Browser,
    name: str,
    change: Callable[[PatchState], Any],
    expected: list[Any],
) -> None:
    """A change to a few items is sent as a patch that brings the browser up to date."""
    key = name + "_rx_state_"
    revision = browser.revisions[key]
    change(state)
    message = send(state, browser)
    assert message["patches"] == {
        PatchState.get_full_name(): {key: [revision, revision + 1, *expected]}
    }
    assert key not in message.get("delta", {}).get(PatchState.get_full_name(), {})
    assert held(browser, name) == encoded(getattr(state, name))
    if name == "table":
        assert list(held(browser, name)) == list(state.table)


def reinsert_edited(state: PatchState) -> None:
    """Take out the last row, change it, and put it back."""
    row = state.rows.pop()
    row["id"] = -1
    state.rows.append(row)


def edit_twice_listed(state: PatchState) -> None:
    """List a row twice, then change it."""
    state.rows.append(state.rows[0])
    state.rows[0]["id"] = -1


def share_tags(state: PatchState) -> None:
    """Change a list that two rows share."""
    state.rows[1]["tags"] = state.rows[0]["tags"]
    state.rows[0]["tags"].append("b")


def edit_taken_tags(state: PatchState) -> None:
    """Change a list taken out of a row that another row still holds."""
    state.rows[1]["tags"] = state.rows[0].setdefault("tags", [])
    state.rows[0].pop("tags").append("b")


def replace_then_edit(state: PatchState) -> None:
    """Assign the var and change it in place afterwards."""
    state.rows = [{"id": i} for i in range(SIZE)]
    state.rows[0]["id"] = -1


def edit_then_replace(state: PatchState) -> None:
    """Change the var in place and assign it afterwards."""
    state.rows[0]["id"] = -1
    state.rows = [{"id": i} for i in range(SIZE)]


def move_dict_key(state: PatchState) -> None:
    """Move a key to the end, which changes the rendering order."""
    state.table["k0"] = state.table.pop("k0")


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("rows", reinsert_edited),
        ("rows", edit_twice_listed),
        ("rows", share_tags),
        ("rows", edit_taken_tags),
        ("rows", replace_then_edit),
        ("rows", edit_then_replace),
        ("rows", lambda s: s.rows.reverse()),
        ("rows", lambda s: s.rows.clear()),
        ("table", move_dict_key),
        ("trees", lambda s: setattr(s.trees[0], "name", "x")),
        ("pairs", lambda s: s.pairs.append((1, 1))),
    ],
)
def test_browser_matches_after_change_that_is_hard_to_describe(
    state: PatchState,
    browser: Browser,
    name: str,
    change: Callable[[PatchState], Any],
) -> None:
    """Shared, moved and replaced items end up right, and so does the next change."""
    for step in (change, lambda s: s.rows.append({"id": 1}), change):
        if not state.rows:
            break
        step(state)
        send(state, browser)
        assert held(browser, name) == encoded(getattr(state, name))
        assert list(held(browser, name)) == list(encoded(getattr(state, name)))
    assert browser.missed == []


@pytest.mark.parametrize("mode", ["dev", "prod"])
@pytest.mark.parametrize(
    ("name", "hold", "edit"),
    [
        pytest.param(
            "rows",
            lambda s, rows: rows[1].update(child=rows[0]),
            lambda s: s.rows[0].update(id="x"),
            id="dict",
        ),
        pytest.param(
            "rows",
            lambda s, rows: rows[1].update(child=[{"deep": (rows[0],)}]),
            lambda s: s.rows[0].update(id="x"),
            id="deep",
        ),
        *(
            pytest.param(
                "rows",
                lambda s, rows, wrap=wrap: rows[1].update(child=wrap(rows[0])),
                lambda s: s.rows[0].update(id="x"),
                id=type(wrap({})).__name__,
            )
            for wrap in (
                lambda row: UserDict(row=row),
                lambda row: MappingProxyType({"row": row}),
                lambda row: UserList([row]),
                lambda row: deque([row]),
            )
        ),
        pytest.param(
            "rows",
            lambda s, rows: s.rows[1].update(child=s.rows[0]),
            lambda s: s.rows[0].update(id="x"),
            id="through-the-state",
        ),
        pytest.param(
            "rows",
            lambda s, rows: rows[1].update(child=rows[0]),
            lambda s: (s.rows[0].update(id="x"), s.rows.pop(0)),
            id="removed",
        ),
        pytest.param(
            "table",
            lambda s, rows: rows["k1"].update(child=rows["k0"]),
            lambda s: s.table["k0"].update(id="x"),
            id="dict-of-dicts",
        ),
        pytest.param(
            "trees",
            lambda s, rows: rows[1].children.append(rows[0]),
            lambda s: setattr(s.trees[0], "name", "x"),
            id="dataclass",
        ),
        pytest.param(
            "slotted",
            lambda s, rows: setattr(rows[1], "extra", rows[0]),
            lambda s: setattr(s.slotted[0], "name", "x"),
            id="slots",
        ),
    ],
)
def test_change_to_an_item_that_another_holds_updates_both(
    state: PatchState,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    mode: str,
    name: str,
    hold: Callable[[PatchState, Any], Any],
    edit: Callable[[PatchState], Any],
) -> None:
    """A row inside another one is not left outdated, nor its change reported."""
    monkeypatch.setenv("REFLEX_ENV_MODE", mode)
    hold(state, vars(state)[name])
    browser = Browser()
    send(state, browser)
    edit(state)
    with caplog.at_level(logging.ERROR, logger=patch.__name__):
        message = send(state, browser)
    assert "patches" not in message
    assert held(browser, name) == encoded(getattr(state, name))
    assert caplog.messages == []


def test_rows_that_hold_themselves_do_not_hang(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cycle that a serializer would cut is walked once."""
    rows = [SlottedRow(f"s{i}") for i in range(SIZE)]
    rows[1].extra = [rows[1]]
    assert patch._is_held(rows, [rows[0]]) is False
    assert patch._is_held(rows, [rows[1]]) is True


def test_rows_of_a_tree_type_are_patched(state: PatchState, browser: Browser) -> None:
    """Rows that could hold each other, but do not, are sent one by one."""
    key = "trees_rx_state_"
    revision = browser.revisions[key]
    state.trees[0].name = "x"
    assert send(state, browser)["patches"] == {
        PatchState.get_full_name(): {
            key: [revision, revision + 1, None, {"0": {"name": "x", "children": []}}]
        }
    }


@pytest.mark.parametrize("mode", ["dev", "prod"])
@pytest.mark.parametrize("seed", range(20))
def test_random_changes_keep_browser_in_sync(
    seed: int,
    mode: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Random sequences of changes, storage round trips included, never diverge."""
    monkeypatch.setenv("REFLEX_ENV_MODE", mode)
    rng = random.Random(seed)
    state = PatchState()
    patch.set_enabled(state, True)
    state.rows = [{"id": i, "tags": ["a"]} for i in range(SIZE)]
    state.table = {f"k{i}": {"id": i} for i in range(SIZE)}
    browser = Browser()
    send(state, browser)

    def changes() -> list[Callable[[], Any]]:
        rows, table = state.rows, state.table
        i, j = rng.randrange(len(rows)), rng.randrange(len(rows))
        key = rng.choice(list(table))

        def move_changed_row() -> None:
            row = rows.pop(i)
            row["id"] = rng.random()
            rows.insert(rng.choice([i, j]), row)

        def move_changed_value() -> None:
            value = table.pop(key)
            value["id"] = rng.random()
            table[key] = value

        return [
            move_changed_row,
            move_changed_value,
            lambda: rows[i].update(id=rng.random()),
            lambda: rows[i]["tags"].append("b"),
            lambda: rows.insert(i, {"id": rng.random(), "tags": []}),
            lambda: rows.pop(i),
            lambda: rows.append(rows[i]),
            lambda: rows.__setitem__(slice(i, i + 3), [{"id": 1, "tags": []}]),
            lambda: rows.__setitem__(i, rows[j]),
            lambda: rows.append(rows.pop(i)),
            lambda: rows.extend({"id": n, "tags": []} for n in range(4)),
            lambda: rows[i].__setitem__("tags", rows[j]["tags"]),
            lambda: rows.sort(key=operator.itemgetter("id")),
            lambda: setattr(state, "rows", [dict(row) for row in rows]),
            lambda: table[key].update(id=rng.random()),
            lambda: table.pop(key),
            lambda: table.update({f"n{rng.random()}": {"id": 1}}),
            lambda: table.__setitem__(key, table[rng.choice(list(table))]),
        ]

    patched = 0
    for _ in range(150):
        for _ in range(rng.randrange(1, 4)):
            rng.choice(changes())()
        if len(state.rows) < 40:
            state.rows.extend({"id": n, "tags": []} for n in range(30))
        if len(state.table) < 40:
            state.table.update({f"m{rng.random()}": {"id": n} for n in range(30)})
        patched += "patches" in send(state, browser)
        assert held(browser, "rows") == encoded(state.rows)
        assert held(browser, "table") == encoded(state.table)
        assert list(held(browser, "table")) == list(state.table)
        if rng.random() < 0.2:
            state = pickle.loads(pickle.dumps(state))
    assert browser.missed == []
    assert patched > 10
    assert caplog.messages == []


def test_not_patched_unless_enabled() -> None:
    """Without a browser asking for patches the update is the same as ever."""
    state = PatchState()
    state.numbers = list(range(SIZE))
    state._clean()
    state.numbers.append(1)
    update = StateUpdate(delta=state.get_delta())
    assert json.loads(json_dumps(update)) == {
        "delta": {
            PatchState.get_full_name(): {
                "numbers_rx_state_": [*range(SIZE), 1],
            }
        }
    }
    assert patch.REVISIONS_KEY not in state.__dict__


def test_disabling_sends_whole_values(state: PatchState, browser: Browser) -> None:
    """A browser that does not apply patches never gets one from an earlier session."""
    patch.set_enabled(state, False)
    state.rows[0]["id"] = -1
    message = send(state, browser)
    assert set(message) == {"delta"}
    assert held(browser, "rows") == encoded(state.rows)


async def test_value_withheld_by_override_is_sent_whole_later(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The browser is not taken to hold a value that `get_delta` dropped."""
    get_delta = PatchState.get_delta
    state.rows[0]["id"] = -1
    monkeypatch.setattr(PatchState, "get_delta", lambda self: get_delta(self) and {})
    browser.receive(await _resolved(state))
    monkeypatch.undo()
    state.rows[1]["id"] = -1
    message = browser.receive(await _resolved(state))
    assert "patches" not in message
    assert held(browser, "rows") == encoded(state.rows)
    state.rows[2]["id"] = -1
    assert "patches" in browser.receive(await _resolved(state))
    assert held(browser, "rows") == encoded(state.rows)


async def test_failed_update_is_not_taken_for_sent(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After an update that could not be made, the next one is a whole value."""

    async def fail() -> None:  # noqa: RUF029
        msg = "computed var failed"
        raise ValueError(msg)

    get_delta = PatchState.get_delta
    monkeypatch.setattr(
        PatchState,
        "get_delta",
        lambda self: get_delta(self) | {"other": {"var": fail()}},
    )
    state.rows[0]["id"] = -1
    with pytest.raises(ValueError, match=r"^computed var failed$"):
        await _resolved(state)
    monkeypatch.undo()
    state.rows[1]["id"] = -1
    message = browser.receive(await _resolved(state))
    assert "patches" not in message
    assert browser.missed == []
    assert held(browser, "rows") == encoded(state.rows)


async def test_discarded_update_is_not_taken_for_sent(
    state: PatchState, browser: Browser
) -> None:
    """An update made only for its side effects leaves no revision behind."""
    state.rows[0]["id"] = -1
    with _suppress_delta_recording():
        await _resolved(state)
    state.rows[1]["id"] = -1
    message = browser.receive(await _resolved(state))
    assert "patches" not in message
    assert browser.missed == []
    assert held(browser, "rows") == encoded(state.rows)


def _filtered(self: PatchState, get_delta: Callable[[PatchState], Any]) -> Any:
    delta = get_delta(self)
    for values in delta.values():
        if "rows_rx_state_" in values:
            values["rows_rx_state_"].pop(0)
    return delta


async def test_value_edited_by_override_is_sent_whole_later(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A row that `get_delta` takes out is not taken for one the browser holds."""
    get_delta = PatchState.get_delta
    monkeypatch.setattr(
        PatchState, "get_delta", lambda self: _filtered(self, get_delta)
    )
    for i in (1, 2):
        state.rows[i]["id"] = -1
        browser.receive(await _resolved(state))
        assert held(browser, "rows") == encoded(state.rows[1:])
    assert browser.missed == []


async def test_change_made_while_resolving_is_sent(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An async computed var that changes a var is not ahead of the browser."""

    async def change() -> int:  # noqa: RUF029
        state.rows.append({"id": "late"})
        state.rows[1]["id"] = "late"
        return 1

    get_delta = PatchState.get_delta

    def with_async_var(self: PatchState) -> Any:
        delta = get_delta(self)
        delta[PatchState.get_full_name()]["extra"] = change()
        return delta

    monkeypatch.setattr(PatchState, "get_delta", with_async_var)
    state.rows[0]["id"] = -1
    browser.receive(await _resolved(state))
    monkeypatch.undo()
    assert held(browser, "rows") == encoded(state.rows)
    state.rows[2]["id"] = -1
    browser.receive(await _resolved(state))
    assert held(browser, "rows") == encoded(state.rows)
    assert browser.missed == []


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("rows", lambda s, item: s.rows.append(item)),
        ("rows", lambda s, item: s.rows.extend([item])),
        ("rows", lambda s, item: s.rows.extend(iter([item]))),
        ("rows", lambda s, item: s.rows.__iadd__([item])),
        ("rows", lambda s, item: s.rows.insert(len(s.rows), item)),
        ("rows", lambda s, item: s.rows.__setitem__(slice(59, 60), [item])),
        ("table", lambda s, item: s.table.update({"k59": item})),
        ("table", lambda s, item: s.table.update(k59=item)),
        ("table", lambda s, item: s.table.__setitem__("k59", item)),
        ("table", lambda s, item: s.table.setdefault("k59", item)),
    ],
)
def test_item_taken_out_changed_and_put_back_is_sent(
    state: PatchState,
    browser: Browser,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    change: Callable[[PatchState, Any], Any],
) -> None:
    """`pop` returns the plain item, so changes to it are not recorded one by one."""
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    item = state.rows.pop() if name == "rows" else state.table.pop("k59")
    item["id"] = "changed"
    change(state, item)
    message = send(state, browser)
    assert "patches" in message
    assert held(browser, name) == encoded(getattr(state, name))
    assert browser.missed == []


def test_item_listed_twice_is_sent_twice(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An item read from the state and added again is the same item."""
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    state.rows.append(state.rows[3])
    state.table["again"] = state.table["k3"]
    send(state, browser)
    state.rows[3]["id"] = "changed"
    state.table["k3"]["id"] = "changed"
    assert set(send(state, browser)) == {"delta", "patches"}
    assert held(browser, "rows") == encoded(state.rows)
    assert held(browser, "table") == encoded(state.table)


def test_filtered_items_are_still_patched(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A list made of items read from the state takes patches like any other."""
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    state.rows = [row for row in state.rows if row["id"] != 1]
    send(state, browser)
    state.rows[0]["id"] = "changed"
    assert set(send(state, browser)) == {"delta", "patches"}
    assert held(browser, "rows") == encoded(state.rows)


def test_item_changed_in_a_copy_and_put_in_with_a_mapping_is_sent(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`update` takes any mapping."""
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    value = state.table.copy()["k3"]
    value["id"] = "changed"
    state.table.update(MappingProxyType({"k3": value}))
    assert "patches" in send(state, browser)
    assert held(browser, "table") == encoded(state.table)


def test_wrappers_of_an_app_stay_in_its_state(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the proxies of Reflex are taken off the items of a var."""
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    wrappers = [wrapt.ObjectProxy({"id": i}) for i in range(SIZE)]
    state.rows = cast("list[dict[str, Any]]", list(wrappers))
    state.get_delta()
    state._clean()
    state.rows.append(state.rows.pop(0))
    state.get_delta()
    assert list(map(id, vars(state)["rows"])) == [
        *map(id, wrappers[1:]),
        id(wrappers[0]),
    ]


def test_item_changed_in_a_copy_and_set_is_sent(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Setting an item sends it, also if it is the object that was there."""
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    row = state.rows.copy()[3]
    row["id"] = "changed"
    state.rows[3] = row
    assert "patches" in send(state, browser)
    assert held(browser, "rows") == encoded(state.rows)


def test_revision_does_not_depend_on_the_seed_of_the_app() -> None:
    """An app that seeds `random` does not give two values the same revision."""
    revisions = set()
    for _ in range(2):
        random.seed(7)
        state = PatchState()
        patch.set_enabled(state, True)
        state.numbers = list(range(SIZE))
        message = json.loads(json_dumps(StateUpdate(delta=state.get_delta())))
        revisions.add(
            message["revisions"][PatchState.get_full_name()]["numbers_rx_state_"]
        )
    assert len(revisions) == 2


def test_disabling_is_saved_for_a_state_without_revisions() -> None:
    """A state that only remembers that patches are on is saved when they are not."""
    root = SharedParent()
    patch.set_enabled(root, True)
    child = root.get_substate([PlainRows.get_name()])
    assert isinstance(child, PlainRows)
    child.rows = list(range(SIZE))
    root.get_delta()
    root._clean()
    child.rows.append(1)
    child._was_touched = False
    patch.set_enabled(root, False)
    assert child._was_touched


def test_restart_keeps_the_choice(state: PatchState, browser: Browser) -> None:
    """A browser sent a snapshot without revisions still gets patches after it."""
    patch.restart(state, from_browser=False)
    for expected in ({"delta", "revisions"}, {"delta", "patches"}):
        state.rows[0]["id"] = -1
        assert set(send(state, browser)) == expected
        assert held(browser, "rows") == encoded(state.rows)
    patch.set_enabled(state, False)
    patch.restart(state, from_browser=False)
    state.rows[0]["id"] = -2
    assert set(send(state, browser)) == {"delta"}


@pytest.mark.parametrize("parent", [None, "parent"], ids=["browser", "backend"])
@pytest.mark.parametrize("through", ["handler", "middleware"])
async def test_only_a_browser_that_hydrates_the_old_way_ends_patches(
    parent: str | None, through: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The browser sends this event if it cannot apply patches, the backend for others."""

    class Context:
        emit_delta_impl = None
        parent_txid = parent

    monkeypatch.setattr(EventContext, "get", Context)
    root = State()
    patch.set_enabled(root, True)
    if through == "handler":
        await root.hydrate()
    else:
        event = Event(name=get_hydrate_event(root))
        app = cast("rx.App", None)
        assert await HydrateMiddleware().preprocess(app, root, event) is not None
    assert (patch.REVISIONS_KEY in vars(root)) == (parent is not None)


def test_late_update_replaces_the_one_it_was_made_for(
    state: PatchState, browser: Browser
) -> None:
    """A patch of a value that was not sent yet is sent as the whole value."""
    state.rows = [{"id": i} for i in range(SIZE)]
    delta = state.get_delta()
    state.rows[0]["id"] = -1
    patch.merge_late(delta, state.get_delta())
    state._clean()
    message = browser.receive(StateUpdate(delta=delta))
    assert "patches" not in message
    assert held(browser, "rows") == encoded(state.rows)
    state.rows[1]["id"] = -1
    assert "patches" in send(state, browser)
    assert held(browser, "rows") == encoded(state.rows)


def test_snapshot_of_unknown_states_is_left_alone(state: PatchState) -> None:
    """An override may add entries that no state of the tree stands for."""
    name = PatchState.get_full_name()
    delta = {
        f"{name}.missing.child": {"rows_rx_state_": state.rows},
        "other": {"rows_rx_state_": state.rows},
        name: {"numbers_rx_state_": vars(state)["numbers"]},
    }
    patch.track_snapshot(state, delta)
    assert {
        state_name: [type(value) for value in values.values()]
        for state_name, values in delta.items()
    } == {
        f"{name}.missing.child": [type(state.rows)],
        "other": [type(state.rows)],
        name: [patch.OutgoingList],
    }


def test_field_may_have_any_name() -> None:
    """What patches keep with a state cannot be mistaken for a field of an app."""

    class NamedState(BaseState):
        _patch_revisions: dict[str, int] = {"mine": 1}
        rows: list[int] = []

    state = NamedState()
    patch.set_enabled(state, True)
    state._patch_revisions = {"mine": 2}
    state.rows = list(range(SIZE))
    state.get_delta()
    assert state._patch_revisions == {"mine": 2}


def test_client_storage_is_sent_whole() -> None:
    """The browser writes the value it receives to its storage, never a patch."""

    class StorageState(BaseState):
        stored: list[int] = rx.LocalStorage([])  # pyright: ignore[reportArgumentType, reportAssignmentType]
        plain: list[int] = []

    state = StorageState()
    patch.set_enabled(state, True)
    state.stored = list(range(SIZE))
    state.plain = list(range(SIZE))
    [values] = state.get_delta().values()
    assert {key: type(value) for key, value in values.items()} == {
        "stored_rx_state_": list,
        "plain_rx_state_": patch.OutgoingList,
    }


def test_change_never_sent_leads_to_whole_value(
    state: PatchState, browser: Browser
) -> None:
    """A change cleaned away unsent does not leave the browser outdated for good."""
    state.rows[0]["id"] = -1
    state._clean()
    state.rows[1]["id"] = -1
    assert "patches" not in send(state, browser)
    assert held(browser, "rows") == encoded(state.rows)


def test_update_survives_pickling(state: PatchState, browser: Browser) -> None:
    """An update relayed by another app instance reads the same."""
    state.rows[0]["id"] = -1
    state.numbers = [*state.numbers, 1]
    update = StateUpdate(delta=state.get_delta())
    expected = json_dumps(update)
    assert json_dumps(pickle.loads(pickle.dumps(update))) == expected
    browser.receive(pickle.loads(pickle.dumps(update)))
    assert held(browser, "rows") == encoded(state.rows)
    assert held(browser, "numbers") == encoded(state.numbers)


def test_unrecorded_change_is_reported_in_development(
    state: PatchState, browser: Browser, caplog: pytest.LogCaptureFixture
) -> None:
    """A row changed behind the state's back is logged, and the browser still right."""
    row = {"id": 100, "tags": []}
    state.rows.append(row)
    send(state, browser)
    row["id"] = -1
    state.rows[0]["id"] = -1
    with caplog.at_level(logging.ERROR, logger=patch.__name__):
        message = send(state, browser)
    assert "patches" not in message
    assert held(browser, "rows") == encoded(state.rows)
    assert caplog.messages == [
        (
            f"An item of `{PatchState.get_full_name()}.rows` changed without Reflex"
            " noticing, so the whole value is sent. In production the browser would"
            " keep showing the old item. Change items through the state, like"
            " `self.rows[i]`, or assign `self.rows` again afterwards."
        )
    ]


def test_unrecorded_change_is_reported_after_a_reload(
    state: PatchState, browser: Browser, caplog: pytest.LogCaptureFixture
) -> None:
    """A state stored between events is checked like one kept in memory."""
    state = pickle.loads(pickle.dumps(state))
    vars(state)["rows"][5]["id"] = "hidden"
    state.rows[0]["id"] = -1
    with caplog.at_level(logging.ERROR, logger=patch.__name__):
        message = send(state, browser)
    assert "patches" not in message
    assert held(browser, "rows") == encoded(state.rows)
    assert len(caplog.messages) == 1


class SharedParent(BaseState):
    """The root of a state tree with a shared state in it."""


class PlainRows(SharedParent):
    """A state below the root."""

    rows: list[int] = []


class SharedRows(SharedParent):
    """A state marked like the ones that serve several browsers from one instance."""

    _linked_from: set[str] = set()
    rows: list[int] = []


def test_shared_state_is_sent_whole() -> None:
    """The browsers of a shared state may hold different values, so none gets a patch."""
    root = SharedParent()
    patch.set_enabled(root, True)
    state = root.get_substate([SharedRows.get_name()])
    assert isinstance(state, SharedRows)
    for size in (SIZE, SIZE + 1):
        state.rows = list(range(size))
        [values] = root.get_delta().values()
        assert {key: type(value) for key, value in values.items()} == {
            "rows_rx_state_": list
        }
        root._clean()


class ResendState(State):
    """A state reachable from the internal event states."""

    rows: list[int] = []
    stored: str = rx.LocalStorage("", sync=True)
    _secret: list[int] = []
    flag: bool = False
    other: list[dict[str, Any]] = []
    label: str = ""

    @rx.var
    def checked(self) -> int:
        """A var that fails once the flag is set.

        Returns:
            Zero.

        Raises:
            ValueError: If the flag is set.
        """
        if self.flag:
            msg = "flagged"
            raise ValueError(msg)
        return 0

    @rx.var
    def total(self) -> int:
        """A var that depends on the rows.

        Returns:
            The number of rows.

        Raises:
            ValueError: Once the rows are marked as broken.
        """
        if self._secret:
            msg = "broken"
            raise ValueError(msg)
        return len(self.rows)


async def test_resend_vars_sends_whole_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """A browser that missed a patch gets the var, and nothing it did not ask for."""
    root = State()
    patch.set_enabled(root, True)
    state = await root.get_state(ResendState)
    state.rows = list(range(SIZE))
    root.get_delta()
    root._clean()
    state.rows.append(1)
    root.get_delta()
    root._clean()
    # The computed var would fail if it was computed again for this.
    vars(state)["_secret"].append(1)
    internal = await root.get_state(UpdateVarsInternalState)
    name = ResendState.get_full_name()
    emitted = []

    class Context:
        emit_delta_impl = True

        async def emit_delta(self, delta: Any) -> None:
            emitted.append(json.loads(json_dumps(StateUpdate(delta=delta))))

    monkeypatch.setattr(EventContext, "get", Context)
    await internal.resend_vars([
        f"{name}.gone.rows_rx_state_",
        "nothing",
        f"{name}.gone_rx_state_",
        f"{name}.stored_rx_state_",
        f"{name}._secret",
    ])
    assert emitted == []
    await internal.resend_vars([f"{name}.rows_rx_state_"])
    assert emitted == [
        {
            "delta": {name: {"rows_rx_state_": [*range(SIZE), 1]}},
            "revisions": {
                name: {"rows_rx_state_": vars(state)[patch.REVISIONS_KEY]["rows"]}
            },
        }
    ]
    assert not state.dirty_vars

    # A change made before the event, as by a middleware, is left to its own delta.
    emitted.clear()
    state.flag = True
    await internal.resend_vars([f"{name}.rows_rx_state_"])
    assert [message["delta"] for message in emitted] == [
        {name: {"rows_rx_state_": [*range(SIZE), 1]}}
    ]
    assert "flag" in state.dirty_vars
    with pytest.raises(ValueError, match=r"^flagged$"):
        root.get_delta()


@pytest.mark.parametrize("raises", [False, True])
async def test_resend_vars_leaves_other_changes_to_the_event(
    raises: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What `get_delta` changes on its way is sent with the event, by a valid patch."""
    root = State()
    patch.set_enabled(root, True)
    state = await root.get_state(ResendState)
    state.rows = list(range(SIZE))
    state.other = [{"id": i} for i in range(SIZE)]
    browser = Browser()
    name = ResendState.get_full_name()
    get_delta = ResendState.get_delta

    def send_event() -> dict[str, Any]:
        message = browser.receive(StateUpdate(delta={name: root.get_delta()[name]}))
        root._clean()
        return message

    send_event()
    internal = await root.get_state(UpdateVarsInternalState)

    class Context:
        emit_delta_impl = True

        async def emit_delta(self, delta: Any) -> None:
            browser.receive(StateUpdate(delta=delta))

    def changing(self: ResendState) -> Any:
        self.other[2]["id"] = "late"
        delta = get_delta(self)
        self.label = "new"
        if raises:
            msg = "broken"
            raise ValueError(msg)
        return delta

    monkeypatch.setattr(EventContext, "get", Context)
    # As by a middleware.
    state.other[0]["id"] = "early"
    with monkeypatch.context() as during:
        during.setattr(ResendState, "get_delta", changing)
        with pytest.raises(ValueError, match=r"^broken$") if raises else nullcontext():
            await internal.resend_vars([f"{name}.rows_rx_state_"])
    message = send_event()
    assert message["delta"][name]["label_rx_state_"] == "new"
    assert held(browser, "other") == encoded(state.other)
    assert held(browser, "rows") == encoded(state.rows)
    assert browser.missed == []
    state.other[1]["id"] = "patched"
    assert "patches" in send_event()
    assert held(browser, "other") == encoded(state.other)


class ResendSibling(State):
    """A state that the browser did not ask for."""

    count: int = 0


async def test_resend_vars_visits_only_the_states_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An override of another changed state runs with the event, not for the resend."""
    root = State()
    patch.set_enabled(root, True)
    state = await root.get_state(ResendState)
    sibling = await root.get_state(ResendSibling)
    state.rows = list(range(SIZE))
    root.get_delta()
    root._clean()
    internal = await root.get_state(UpdateVarsInternalState)
    name = ResendState.get_full_name()
    emitted = []
    visited = []

    class Context:
        emit_delta_impl = True

        async def emit_delta(self, delta: Any) -> None:
            emitted.append(delta)

    for cls in (ResendState, ResendSibling):

        def visit(self: Any, get_delta: Any = cls.get_delta) -> Any:
            visited.append(type(self))
            return get_delta(self)

        monkeypatch.setattr(cls, "get_delta", visit)
    monkeypatch.setattr(EventContext, "get", Context)
    # As by a middleware.
    sibling.count = 1
    await internal.resend_vars([f"{name}.rows_rx_state_"])
    assert visited == [ResendState]
    assert emitted == [{name: {"rows_rx_state_": state.rows}}]
    visited.clear()
    assert root.get_delta()[ResendSibling.get_full_name()] == {"count_rx_state_": 1}
    assert visited == [ResendSibling]


@pytest.mark.parametrize("copied", [copy.copy, copy.deepcopy])
async def test_override_may_copy_a_value(
    state: PatchState,
    browser: Browser,
    monkeypatch: pytest.MonkeyPatch,
    copied: Callable[[Any], Any],
) -> None:
    """A copy is a list like the var, and what an override makes of it is sent."""
    get_delta = PatchState.get_delta
    kinds = []

    def without_first_row(self: PatchState) -> Any:
        delta = get_delta(self)
        values = delta[PatchState.get_full_name()]
        for key in ("rows_rx_state_", "table_rx_state_"):
            values[key] = copied(values[key])
            kinds.append(type(values[key]))
        values["rows_rx_state_"].pop(0)
        return delta

    monkeypatch.setattr(PatchState, "get_delta", without_first_row)
    for i in (1, 2):
        state.rows[i]["id"] = -1
        state.table["k1"]["id"] = -i
        browser.receive(await _resolved(state))
        assert held(browser, "rows") == encoded(state.rows[1:])
        assert held(browser, "table") == encoded(state.table)
    assert kinds == [list, dict] * 2
    assert browser.missed == []


class Fragile:
    """A value whose serializer can fail."""


def test_state_loads_while_a_serializer_fails(
    state: PatchState, caplog: pytest.LogCaptureFixture
) -> None:
    """The check for unrecorded changes is skipped rather than the state lost."""
    working = True

    def serialize(value: Fragile) -> str:
        if not working:
            msg = "no context"
            raise RuntimeError(msg)
        return "fragile"

    rx.serializer(serialize)
    try:
        state.rows[0]["fragile"] = Fragile()
        browser = Browser()
        send(state, browser)
        stored = pickle.dumps(state)
        working = False
        state = pickle.loads(stored)
        working = True
        state.rows[1]["id"] = -1
        with caplog.at_level(logging.ERROR, logger=patch.__name__):
            message = send(state, browser)
        assert [*message["patches"][PatchState.get_full_name()]] == ["rows_rx_state_"]
        assert held(browser, "rows") == encoded(state.rows)
        assert caplog.messages == []
    finally:
        serializers.SERIALIZERS.pop(Fragile)
        serializers.get_serializer.cache_clear()
        serializers.get_serializer_type.cache_clear()


def test_row_types_are_not_kept(state: PatchState, browser: Browser) -> None:
    """A row type made at runtime can go away with its rows."""
    row_type = dataclasses.make_dataclass("Generated", [("id", int)])
    out = patch._outgoing([row_type(i) for i in range(SIZE)], 1, None)
    assert patch._is_patchable(out)
    dropped = weakref.ref(row_type)
    del out, row_type
    # Bounded, unlike a cache of our own.
    is_mutable_type.cache_clear()
    gc.collect()
    assert dropped() is None


async def test_task_of_a_getter_does_not_keep_what_was_sent(
    state: PatchState, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A task started while a delta resolves holds none of its values afterwards."""
    done = asyncio.Event()
    tasks = []
    collected = []

    async def work() -> None:
        collected.append(patch._sent.get())
        await done.wait()

    async def start() -> int:
        tasks.append(asyncio.create_task(work()))
        await asyncio.sleep(0)
        return 1

    get_delta = PatchState.get_delta

    def with_async_var(self: PatchState) -> Any:
        delta = get_delta(self)
        delta[PatchState.get_full_name()]["extra"] = start()
        return delta

    monkeypatch.setattr(PatchState, "get_delta", with_async_var)
    state.rows[0]["id"] = -1
    try:
        browser.receive(await _resolved(state))
        assert collected == [[]]
    finally:
        done.set()
        await asyncio.gather(*tasks)
