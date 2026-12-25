"""Tests for sending the changed items of large vars (reflex_base.state.patch)."""

from __future__ import annotations

import dataclasses
import json
import logging
import operator
import pickle
import random
from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.state import patch
from reflex_base.state.delta import _suppress_delta_recording
from reflex_base.utils.format import json_dumps

import reflex as rx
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


class PatchState(BaseState):
    """A state with large vars of each kind."""

    rows: list[dict[str, Any]] = []
    numbers: list[int] = []
    table: dict[str, dict[str, Any]] = {}
    records: list[Row] = []
    trees: list[TreeRow] = []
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


@pytest.mark.parametrize("seed", range(20))
def test_random_changes_keep_browser_in_sync(seed: int) -> None:
    """Random sequences of changes, storage round trips included, never diverge."""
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
        return [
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
    assert patch._REVISIONS not in state.__dict__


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


class SharedParent(BaseState):
    """The root of a state tree with a shared state in it."""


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
    _secret: list[int] = []


async def test_resend_vars_sends_whole_value() -> None:
    """A browser that missed a patch gets the var, and nothing it may not have."""
    root = State()
    patch.set_enabled(root, True)
    state = await root.get_state(ResendState)
    state.rows = list(range(SIZE))
    root.get_delta()
    root._clean()
    state.rows.append(1)
    root.get_delta()
    root._clean()
    internal = await root.get_state(UpdateVarsInternalState)
    name = ResendState.get_full_name()
    await internal.resend_vars([f"{name}.rows_rx_state_", f"{name}._secret"])
    message = json.loads(json_dumps(StateUpdate(delta=root.get_delta())))
    assert "patches" not in message
    assert message["delta"][name] == {"rows_rx_state_": [*range(SIZE), 1]}
    assert set(message["revisions"]) == {name}
    assert "_secret" not in state.dirty_vars
