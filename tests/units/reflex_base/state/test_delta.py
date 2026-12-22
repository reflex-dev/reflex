"""Tests for building state deltas."""

import asyncio
import contextlib
import gc
import inspect
from collections.abc import Callable, Coroutine, Iterator
from typing import Any

import pytest
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.state.delta import (
    _DROP_FROM_DELTA,
    _resolve_delta,
    _snapshot_errors,
    _snapshot_value,
)
from reflex_base.state.proxy import MutableProxy

import reflex as rx
from reflex.state import BaseState


class DeltaState(BaseState):
    """A state with a plain, a mutable and a computed var."""

    count: int = 0
    items: list[int] = []

    @rx.var
    def doubled(self) -> int:
        """Double the count.

        Returns:
            Twice the count.
        """
        return self.count * 2


class DeltaSubstate(DeltaState):
    """A substate inheriting the vars of DeltaState."""


class RaisingState(BaseState):
    """A state whose computed vars raise while its data has no user."""

    _data: dict[str, str] = {}
    count: int = 0

    @rx.var
    def user(self) -> str:
        """Look the user up.

        Returns:
            The user.
        """
        return self._data["user"]

    @rx.var
    async def async_user(self) -> str:
        """Look the user up asynchronously.

        Returns:
            The user.
        """
        return self._data["user"]

    @rx.var
    def doubled(self) -> int:
        """Double the count.

        Returns:
            Twice the count.
        """
        return self.count * 2


class RaisingUncachedState(BaseState):
    """A state whose uncached computed vars raise while their keys are missing."""

    _data: dict[str, str] = {}
    count: int = 0

    @rx.var(cache=False)
    def uncached_user(self) -> str:
        """Look the sync user up without caching.

        Returns:
            The sync user.
        """
        return self._data["user"]

    @rx.var(cache=False)
    async def async_uncached_user(self) -> str:
        """Look the async user up without caching.

        Returns:
            The async user.
        """
        return self._data["async_user"]


class AsyncParentState(BaseState):
    """A state whose async computed var is built into a delta before its substates."""

    count: int = 0

    @rx.var
    async def async_doubled(self) -> int:
        """Double the count asynchronously.

        Returns:
            Twice the count.
        """
        return self.count * 2


class RaisingChildState(AsyncParentState):
    """A substate whose computed var raises while its data has no user."""

    _data: dict[str, str] = {}

    @rx.var
    def user(self) -> str:
        """Look the user up.

        Returns:
            The user.
        """
        return self._data["user"]


@contextlib.contextmanager
def _collecting_errors() -> Iterator[list[Exception]]:
    """Collect the errors of raising computed vars, as hydration does.

    Yields:
        The list the errors are appended to.
    """
    errors: list[Exception] = []
    token = _snapshot_errors.set(errors)
    try:
        yield errors
    finally:
        _snapshot_errors.reset(token)


async def _coro(value: Any) -> Any:  # noqa: RUF029 - a trivial coroutine value for the delta
    return value


async def test_resolve_delta_awaits_coroutines_and_keeps_plain_values():
    """_resolve_delta awaits coroutine values and leaves plain values untouched."""
    delta = {"s1": {"a": _coro(1), "b": 2}}
    resolved = await _resolve_delta(delta)
    assert resolved == {"s1": {"a": 1, "b": 2}}


async def test_resolve_delta_drops_keys_resolving_to_sentinel():
    """A coroutine resolving to _DROP_FROM_DELTA removes its key from the delta."""
    delta = {"s1": {"gone": _coro(_DROP_FROM_DELTA), "stay": _coro("kept"), "plain": 3}}
    resolved = await _resolve_delta(delta)
    assert resolved == {"s1": {"stay": "kept", "plain": 3}}


async def test_resolve_delta_pops_subdict_emptied_by_drops():
    """A state subdict left empty after dropping all its keys is removed entirely."""
    delta = {"s1": {"only": _coro(_DROP_FROM_DELTA)}, "s2": {"keep": 1}}
    resolved = await _resolve_delta(delta)
    assert resolved == {"s2": {"keep": 1}}


async def test_resolve_delta_pops_subdict_when_all_keys_drop():
    """A subdict is removed when multiple coroutines all resolve to _DROP_FROM_DELTA."""
    delta = {
        "s1": {"a": _coro(_DROP_FROM_DELTA), "b": _coro(_DROP_FROM_DELTA)},
        "s2": {"keep": 1},
    }
    resolved = await _resolve_delta(delta)
    assert resolved == {"s2": {"keep": 1}}


def test_build_delta_reads_stored_fields_from_instance_dict(
    monkeypatch: pytest.MonkeyPatch,
):
    """Stored fields skip get_value, computed vars still go through it."""
    state = DeltaState()
    state.count = 2
    state.items.append(1)
    get_value = DeltaState.get_value
    read = []

    def spy(self: DeltaState, key: str) -> Any:
        read.append(key)
        return get_value(self, key)

    monkeypatch.setattr(DeltaState, "get_value", spy)
    delta = state.get_delta()[DeltaState.get_full_name()]

    assert read == ["doubled"]
    assert delta == {
        "count" + FIELD_MARKER: 2,
        "items" + FIELD_MARKER: [1],
        "doubled" + FIELD_MARKER: 4,
    }
    items = delta["items" + FIELD_MARKER]
    assert not isinstance(items, MutableProxy)
    assert items is get_value(state, "items")


def test_build_delta_stores_default_of_unread_field():
    """A dirty field never read yet gets its default stored and sent."""
    state = DeltaState()
    state.dirty_vars.add("items")
    assert "items" not in state.__dict__

    delta = state.get_delta()[DeltaState.get_full_name()]

    assert delta == {"items" + FIELD_MARKER: []}
    assert delta["items" + FIELD_MARKER] is state.__dict__["items"]


def test_build_delta_sends_inherited_var_under_its_owner():
    """An inherited var set through a substate is sent with the state owning it."""
    state = DeltaState()
    substate = state.substates[DeltaSubstate.get_name()]
    substate.count = 3
    assert "count" not in substate.__dict__

    assert state.get_delta() == {
        DeltaState.get_full_name(): {
            "count" + FIELD_MARKER: 3,
            "doubled" + FIELD_MARKER: 6,
        }
    }


async def test_snapshot_value_records_errors_of_raising_vars():
    """A raising sync or async computed var resolves to the drop sentinel and records its error."""
    state = RaisingState()
    errors: list[Exception] = []

    assert _snapshot_value(state, "doubled", errors) == 0
    assert _snapshot_value(state, "user", errors) is _DROP_FROM_DELTA
    assert await _snapshot_value(state, "async_user", errors) is _DROP_FROM_DELTA
    assert [(type(e), e.args) for e in errors] == [
        (KeyError, ("user",)),
        (KeyError, ("user",)),
    ]

    state._data = {"user": "alice"}
    errors.clear()
    assert _snapshot_value(state, "user", errors) == "alice"
    assert await _snapshot_value(state, "async_user", errors) == "alice"
    assert errors == []


def test_snapshot_value_closed_unawaited_leaves_no_coroutine(
    async_var_coroutines: Callable[[type[BaseState]], list[Coroutine[Any, Any, Any]]],
):
    """An async var's snapshot value closed unawaited leaves no getter coroutine behind.

    A ``get_delta`` override that withholds a value closes the coroutine it
    finds in the delta, and a delta that fails to build closes its own: a
    getter coroutine made beforehand would warn that it was never awaited.

    Args:
        async_var_coroutines: Records the coroutines of async computed vars.
    """
    made = async_var_coroutines(RaisingState)
    state = RaisingState()
    state._data = {"user": "alice"}

    _snapshot_value(state, "async_user", []).close()

    assert made == []


async def test_build_delta_leaves_out_raising_computed_vars_while_collecting():
    """While errors are collected, a delta leaves out computed vars that raise."""
    state = RaisingState()
    state.count = 2
    state._data = {}

    with _collecting_errors() as errors:
        delta = await _resolve_delta(state.get_delta())

    assert delta == {
        RaisingState.get_full_name(): {
            "count" + FIELD_MARKER: 2,
            "doubled" + FIELD_MARKER: 4,
        }
    }
    assert [(type(e), e.args) for e in errors] == [
        (KeyError, ("user",)),
        (KeyError, ("user",)),
    ]


def test_build_delta_raises_for_raising_computed_var_outside_collection(
    async_var_coroutines: Callable[[type[BaseState]], list[Coroutine[Any, Any, Any]]],
):
    """Outside of hydration a computed var that raises still fails the delta.

    Whether the async var was made into a coroutine before the raise depends on
    the order of the dirty vars; if it was, the coroutine is closed.

    Args:
        async_var_coroutines: Records the coroutines of async computed vars.
    """
    made = async_var_coroutines(RaisingState)
    state = RaisingState()
    state._data = {}

    with pytest.raises(KeyError, match=r"^'user'$"):
        state.get_delta()

    assert [inspect.getcoroutinestate(c) for c in made] == [inspect.CORO_CLOSED] * len(
        made
    )


async def test_resolve_delta_leaves_out_raising_uncached_computed_vars_while_collecting():
    """While errors are collected, resolve_delta drops raising cache=False vars and keeps last-sent records."""
    state = RaisingUncachedState()
    full_name = RaisingUncachedState.get_full_name()
    state._data = {"user": "alice", "async_user": "alice"}

    assert await state._get_resolved_delta() == {
        full_name: {
            "uncached_user" + FIELD_MARKER: "alice",
            "async_uncached_user" + FIELD_MARKER: "alice",
        }
    }
    state._clean()

    # Now both uncached vars raise: collect their errors and keep healthy vars.
    state.count = 2
    state._data = {}
    with _collecting_errors() as errors:
        delta = await state._get_resolved_delta()
    state._clean()

    assert delta == {full_name: {"count" + FIELD_MARKER: 2}}
    assert sorted((type(e), e.args) for e in errors) == [
        (KeyError, ("async_user",)),
        (KeyError, ("user",)),
    ]

    # The previous last-sent record was left untouched: returning to "alice"
    # stays deduplicated, while moving to "bob" delivers the new value.
    state._data = {"user": "alice", "async_user": "alice"}
    assert await state._get_resolved_delta() == {}
    state._clean()

    state._data = {"user": "bob", "async_user": "bob"}
    assert await state._get_resolved_delta() == {
        full_name: {
            "uncached_user" + FIELD_MARKER: "bob",
            "async_uncached_user" + FIELD_MARKER: "bob",
        }
    }
    state._clean()


@pytest.mark.parametrize(
    ("data", "missing_key"),
    [
        ({"async_user": "alice"}, "user"),
        ({"user": "alice"}, "async_user"),
    ],
    ids=["sync_raises", "async_raises"],
)
async def test_resolve_delta_raises_for_raising_uncached_computed_var_outside_collection(
    async_var_coroutines: Callable[[type[BaseState]], list[Coroutine[Any, Any, Any]]],
    data: dict[str, str],
    missing_key: str,
):
    """Outside error collection, raising sync or async cache=False vars still fail resolve_delta.

    Args:
        async_var_coroutines: Records the coroutines of async computed vars.
        data: The state data with either the sync or async key missing.
        missing_key: The missing key expected in the KeyError.
    """
    made = async_var_coroutines(RaisingUncachedState)
    state = RaisingUncachedState()
    state._data = data

    with pytest.raises(KeyError, match=rf"^'{missing_key}'$"):
        await state._get_resolved_delta()

    assert [inspect.getcoroutinestate(c) for c in made] == [inspect.CORO_CLOSED] * len(
        made
    )


def test_build_delta_closes_its_coroutines_when_a_substate_raises(
    async_var_coroutines: Callable[[type[BaseState]], list[Coroutine[Any, Any, Any]]],
):
    """A delta that fails to build closes the async var coroutines it already made.

    Nothing resolves such a delta, so each would warn that it was never awaited.

    Args:
        async_var_coroutines: Records the coroutines of async computed vars.
    """
    made = async_var_coroutines(AsyncParentState)
    state = AsyncParentState()
    state.count = 1
    state.substates[RaisingChildState.get_name()]._data = {}

    with pytest.raises(KeyError, match=r"^'user'$"):
        state.get_delta()

    assert [inspect.getcoroutinestate(c) for c in made] == [inspect.CORO_CLOSED]


async def test_resolve_delta_cancels_the_other_values_when_one_raises():
    """A value that raises cancels the values still resolving and retrieves their errors.

    Left running, a getter would outlive the event that locked its state, and
    an error of one that already failed would be logged as never retrieved.
    """
    loop = asyncio.get_running_loop()
    reported: list[str] = []
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _, context: reported.append(context["message"]))
    cancelled: list[str] = []

    async def fail(error: Exception) -> Any:  # noqa: RUF029
        raise error

    async def wait_forever() -> Any:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.append("wait_forever")
            raise

    try:
        with pytest.raises(KeyError, match=r"^'user'$"):
            await _resolve_delta({
                "s1": {"a": fail(KeyError("user")), "b": fail(ValueError("other"))},
                "s2": {"c": wait_forever()},
            })
        gc.collect()
    finally:
        loop.set_exception_handler(previous_handler)

    assert cancelled == ["wait_forever"]
    assert reported == []


@pytest.mark.parametrize("blocked_first", [True, False])
async def test_resolve_delta_failure_does_not_wait_forever(blocked_first: bool):
    """A stuck getter or its cleanup cannot hide a sibling's error.

    Args:
        blocked_first: Whether the stuck getter comes before the failure.
    """
    started = asyncio.Event()
    release = asyncio.Event()
    stopped = asyncio.Event()

    async def blocked():
        try:
            started.set()
            await release.wait()
        finally:
            try:
                if not blocked_first:
                    await release.wait()
            finally:
                stopped.set()

    async def fail():
        await started.wait()
        msg = "getter failed"
        raise ValueError(msg)

    values = {"a": blocked(), "b": fail()}
    if not blocked_first:
        values = dict(reversed(values.items()))
    task = asyncio.create_task(_resolve_delta({"state": values}))
    try:
        await asyncio.wait({task}, timeout=2)
        assert task.done()
        with pytest.raises(ValueError, match=r"^getter failed$"):
            task.result()
        assert stopped.is_set()
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)
