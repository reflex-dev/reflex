"""Build the deltas of state changes sent to the client."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import time
from collections.abc import Collection, Iterator, Mapping
from contextvars import Context, ContextVar, copy_context
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event.context import EventContext
from reflex_base.vars.base import AsyncComputedVar

if TYPE_CHECKING:
    from reflex_base.state.node import StateNode
    from reflex_base.vars.base import ComputedVar

Delta = dict[str, dict[str, Any]]
DeltaMapping = Mapping[str, Mapping[str, Any]]


# Sentinel a delta-value coroutine may resolve to in order to suppress its key:
# when ``_resolve_delta`` awaits a coroutine value and gets this object back, it
# drops the key from the delta instead of writing it. Lets a value whose
# inclusion can only be decided asynchronously be deferred into the delta as a
# coroutine and then omitted post-hoc. Compared by identity (the object itself is
# the contract); never serialized into a delta sent to the client.
_DROP_FROM_DELTA: Final = object()

# Whether the delta currently being built reaches the client at all. Carried out
# of band rather than as an argument so that every internal call stays
# ``get_delta()``/``_get_resolved_delta()``: downstream packages patch those
# methods with signatures taking no arguments, and the flag describes the whole
# traversal rather than any single state in it. A ContextVar, not a global:
# deltas for different clients are built in concurrent tasks, and leaking a
# discarded traversal's flag into one of those would suppress a real update.
_record_delta_values: ContextVar[bool] = ContextVar(
    "_record_delta_values", default=True
)


# Replay browser storage and cached dependents without blanket invalidation.
# Real assignments invalidate their caches eagerly. Uncached values are left
# to the normal event delta, avoiding an extra evaluation during hydration.
_replay_client_storage: ContextVar[bool] = ContextVar(
    "_replay_client_storage", default=False
)


# Collects the errors of frontend computed vars that raise while hydration
# builds its snapshot and follow-up deltas, so that those leave them out instead
# of failing as a whole; None outside of hydration. A computed var of any state
# is evaluated there, so one that raises would otherwise break hydration of
# every page.
_snapshot_errors: ContextVar[list[Exception] | None] = ContextVar(
    "_snapshot_errors", default=None
)


class _DeltaRecord(NamedTuple):
    """An uncached var value that counts as sent once the delta delivers it."""

    state_name: str
    key: str
    value: Any
    instance: StateNode
    attr: str
    stored: tuple[str, Any] | None


# Records gathered while a delta is built, for the caller that delivers it; None
# when nobody is collecting, in which case the values computed never count as
# sent. Recording has to wait for the delta to come back out of ``get_delta``:
# a downstream override may drop an entry or replace it with a placeholder, and
# a value the client never received has to be sent again later.
_pending_delta_records: ContextVar[list[_DeltaRecord] | None] = ContextVar(
    "_pending_delta_records", default=None
)


_deferred_delta_records: ContextVar[list[_DeltaRecord] | None] = ContextVar(
    "_deferred_delta_records", default=None
)


@contextlib.contextmanager
def _defer_delta_recording() -> Iterator[list[_DeltaRecord]]:
    """Collect delivery records when the caller will emit the delta later.

    Yields:
        Records to commit only after the caller has successfully emitted.
    """
    pending: list[_DeltaRecord] = []
    token = _deferred_delta_records.set(pending)
    try:
        yield pending
    finally:
        _deferred_delta_records.reset(token)


@contextlib.contextmanager
def _suppress_delta_recording() -> Iterator[None]:
    """Stop delta values built in this block from counting as sent to the client.

    For a delta that is computed for its side effects and then discarded, whose
    values the client never receives. Clears the collector as well, so that a
    block nested inside a traversal that is recording still records nothing.

    Yields:
        None, with recording suppressed.
    """
    token = _record_delta_values.set(False)
    records_token = _pending_delta_records.set(None)
    try:
        yield
    finally:
        _pending_delta_records.reset(records_token)
        _record_delta_values.reset(token)


def _commit_delta_records(pending: list[_DeltaRecord], delta: Delta) -> None:
    """Record what a delivered delta leaves the client holding for each value.

    A value counts as sent only where the delta still holds the very object that
    was computed for it. A ``get_delta`` override may instead have dropped the
    key, leaving the client on the value the existing record already describes,
    or replaced it with a placeholder, which makes that record wrong: the client
    now holds something this side never computed, so the record is discarded and
    the next value is sent whatever it turns out to be.

    Args:
        pending: The records gathered while the delta was built.
        delta: The delta as it comes back out of ``get_delta``, resolved.
    """
    for state_name, key, value, instance, attr, stored in pending:
        subdelta = delta.get(state_name)
        if subdelta is None or key not in subdelta:
            # Withheld entirely: the client keeps what it already had.
            continue
        if stored is None or subdelta[key] is not value:
            # A value that can never be compared, or a placeholder delivered in
            # its place: forget what the client has, so the next value is sent
            # whatever it is.
            try:
                delattr(instance, attr)
            except AttributeError:
                # Nothing was recorded, so there is nothing to serialize.
                continue
        else:
            if getattr(instance, attr, None) == stored:
                continue
            setattr(instance, attr, stored)
        # Ensure the recorded value gets serialized to redis.
        instance._was_touched = True


async def _resolve_delta(delta: Delta) -> Delta:
    """Await all coroutines in the delta, dropping keys that resolve to the drop sentinel.

    Args:
        delta: The delta to process.

    Returns:
        The same delta dict with all coroutines resolved to their return value,
        and any key whose coroutine resolved to ``_DROP_FROM_DELTA`` removed
        (along with any state subdict left empty by such removals).
    """
    tasks = {}
    for state_name, state_delta in delta.items():
        for var_name, value in state_delta.items():
            if inspect.iscoroutine(value):
                tasks[state_name, var_name] = asyncio.create_task(
                    value,
                    name=f"reflex_resolve_delta|{state_name}|{var_name}|{time.time()}",
                )
    if len(tasks) > 1:
        await _resolve_getters(tasks.values())
    for (state_name, var_name), task in tasks.items():
        resolved = await task
        if resolved is _DROP_FROM_DELTA:
            del delta[state_name][var_name]
            if not delta[state_name]:
                del delta[state_name]
        else:
            delta[state_name][var_name] = resolved
    return delta


async def _resolve_getters(tasks: Collection[asyncio.Task[Any]]) -> None:
    """Observe the first getter failure even when an earlier getter is blocked.

    Args:
        tasks: Concurrent getters for one delta.
    """
    group = asyncio.gather(*tasks)
    try:
        # Let the caller cancel without waiting for gather to finish cleanup.
        await asyncio.shield(group)
    except BaseException:
        for task in tasks:
            task.cancel()
        # Also retrieve the group's error if the caller cancelled its shield.
        drain = asyncio.gather(group, *tasks, return_exceptions=True)
        await asyncio.wait({drain}, timeout=1)
        if not drain.done():
            # Interrupt a getter stuck awaiting cleanup in a finally block.
            for task in tasks:
                task.cancel()
            await asyncio.sleep(0)
        raise


def _close_coroutines(*subdeltas: Mapping[str, Any]) -> None:
    """Close the coroutines among the values of a delta that is never resolved.

    Args:
        *subdeltas: The state subdeltas, or parts of them, holding the values.
    """
    for subdelta in subdeltas:
        for value in subdelta.values():
            if inspect.iscoroutine(value):
                value.close()


def _computed_value(state: StateNode, name: str) -> Any:
    """Get a frontend computed var's value for ``BaseState.dict``.

    While hydration collects errors, a computed var that raises is recorded and
    left out instead of failing the whole snapshot. The collector is looked up
    per computed var, so a state without any pays nothing for it.

    Args:
        state: The state the computed var belongs to.
        name: The name of the computed var.

    Returns:
        The value, a coroutine resolving to it for an async computed var, or
        ``_DROP_FROM_DELTA`` when computing it raised during hydration.
    """
    errors = _snapshot_errors.get()
    if errors is None:
        return state.get_value(name)
    return _snapshot_value(state, name, errors)


def _snapshot_value(state: StateNode, name: str, errors: list[Exception]) -> Any:
    """Get a computed var's value for a snapshot, recording an error instead of raising it.

    Args:
        state: The state the computed var belongs to.
        name: The name of the computed var.
        errors: The list to append an error raised while computing it to.

    Returns:
        The value, a coroutine resolving to it for an async computed var, or
        ``_DROP_FROM_DELTA`` when computing it raised.
    """
    if isinstance(state.computed_vars.get(name), AsyncComputedVar):
        # Get the getter coroutine only once the wrapper is awaited, so that a
        # wrapper closed unawaited leaves none behind, yet in the context of
        # this call, which decides what it computes (an initial dict's value).
        return _await_snapshot_value(state, name, errors, copy_context())
    try:
        return state.get_value(name)
    except Exception as err:
        errors.append(err)
        return _DROP_FROM_DELTA


async def _await_snapshot_value(
    state: StateNode, name: str, errors: list[Exception], context: Context
) -> Any:
    """Await an async computed var's value for a snapshot, recording an error instead of raising it.

    Args:
        state: The state the computed var belongs to.
        name: The name of the computed var.
        errors: The list to append an error raised while awaiting it to.
        context: The context to get the getter coroutine in.

    Returns:
        The value, or ``_DROP_FROM_DELTA`` when awaiting it raised.
    """
    try:
        return await context.run(state.get_value, name)
    except Exception as err:
        errors.append(err)
        return _DROP_FROM_DELTA


def _record_or_drop_delta_value(
    cvar: ComputedVar,
    instance: StateNode,
    value: Any,
    token: str,
    state_name: str,
    key: str,
    pending: list[_DeltaRecord],
) -> Any:
    """Keep an uncached computed var value in the delta unless the client has it.

    Args:
        cvar: The computed var that produced the value.
        instance: The state instance the computed var is attached to.
        value: The computed value, already resolved.
        token: The client token the delta is being produced for.
        state_name: The full name of the state the value belongs to.
        key: The delta key the value is stored under.
        pending: The records to append to once the value is kept.

    Returns:
        The value, or ``_DROP_FROM_DELTA`` when it matches the last value that
        was recorded as sent to the client outside hydration.
    """
    attr, record = cvar._pending_delta_record(value, token)
    # During hydration we are correcting a fresh snapshot. It may differ
    # from the previous delivery even when the correction matches it.
    if (
        record is not None
        and _deferred_delta_records.get() is None
        and getattr(instance, attr, None) == record
    ):
        return _DROP_FROM_DELTA
    pending.append(_DeltaRecord(state_name, key, value, instance, attr, record))
    return value


async def _drop_unchanged_delta_value(
    cvar: AsyncComputedVar,
    instance: StateNode,
    token: str,
    state_name: str,
    key: str,
    pending: list[_DeltaRecord],
) -> Any:
    """Await an async uncached computed var, dropping it if the value did not change.

    Args:
        cvar: The async computed var to resolve.
        instance: The state instance the computed var is attached to.
        token: The client token the delta is being produced for.
        state_name: The full name of the state the value belongs to.
        key: The delta key the resolved value is stored under.
        pending: The records to append to once the value is kept.

    Returns:
        The resolved value, or ``_DROP_FROM_DELTA`` when it matches the last
        value that was sent to the client.
    """
    return _record_or_drop_delta_value(
        cvar,
        instance,
        await cvar.__get__(instance, type(instance)),  # pyright: ignore[reportCallIssue, reportArgumentType]
        token,
        state_name,
        key,
        pending,
    )


def build_delta(state: StateNode) -> Delta:
    """Get the delta for a state and its dirty substates.

    Recurses through each substate's ``get_delta`` method, so an override of it
    applies. The uncached computed var values it computes only count as sent to
    the client once ``resolve_delta`` finds them in the delta that comes back
    out of such an override.

    Args:
        state: The state.

    Returns:
        The delta.
    """
    delta = {}

    if _replay_client_storage.get():
        delta_vars = state.dirty_vars & state._frontend_var_names
        delta_vars.difference_update(state._always_dirty_computed_vars)
    else:
        state._mark_dirty_computed_vars()
        delta_vars = state.dirty_vars & state._frontend_var_names

    always_dirty_computed_vars = state._always_dirty_computed_vars
    # Where to leave the values this traversal sends, for whoever delivers
    # the delta to record them; None when nothing is collecting them.
    pending = _pending_delta_records.get() if always_dirty_computed_vars else None
    # Token of the client this delta is for, used to know which values it has.
    token = (
        ctx.token
        if pending is not None and (ctx := EventContext._context_var.get(None))
        else ""
    )
    full_name = state.get_full_name()
    # Read stored fields straight from the instance dict; computed vars and
    # defaults not stored yet go through `get_value`.
    values = state.__dict__
    subdelta: dict[str, Any] = {}
    try:
        for prop in delta_vars:
            key = prop + FIELD_MARKER
            if pending is not None and prop in always_dirty_computed_vars:
                # Uncached computed vars are recomputed for every delta; only
                # send them when the recomputed value actually changed. Nothing
                # is left out of a delta nobody collects: what the client has is
                # only known for the values a delivered delta recorded.
                cvar = state.computed_vars[prop]
                if isinstance(cvar, AsyncComputedVar):
                    # Create the getter coroutine only when the wrapper is awaited:
                    # a filter may close the wrapper without ever starting it.
                    value = _drop_unchanged_delta_value(
                        cvar, state, token, full_name, key, pending
                    )
                    # An async value cannot be compared to what the client has
                    # until it is awaited, and a filter that withholds it closes
                    # the coroutine before that. Stake the key on the wrapper
                    # now, so that a placeholder delivered in its place still
                    # invalidates the record; the real one, appended while the
                    # delta resolves, comes after this and wins.
                    pending.append(
                        _DeltaRecord(
                            full_name,
                            key,
                            value,
                            state,
                            cvar._last_delta_key_attr,
                            None,
                        )
                    )
                else:
                    value = _record_or_drop_delta_value(
                        cvar,
                        state,
                        state.get_value(prop),
                        token,
                        full_name,
                        key,
                        pending,
                    )
            elif prop in values:
                value = values[prop]
            elif (errors := _snapshot_errors.get()) is None:
                value = state.get_value(prop)
            else:
                value = _snapshot_value(state, prop, errors)
            if value is _DROP_FROM_DELTA:
                continue
            subdelta[key] = value

        if subdelta:
            delta[full_name] = subdelta

        substates = state.substates
        for substate in state.dirty_substates.union(state._always_dirty_substates):
            delta.update(substates[substate].get_delta())
    except BaseException:
        # Nothing resolves a delta that failed to build: close the coroutines
        # made for it so far, or each warns that it was never awaited.
        _close_coroutines(subdelta, *delta.values())
        raise
    return delta


async def resolve_delta(state: StateNode) -> Delta:
    """Get the delta to deliver to the client, with all coroutines resolved.

    Record uncached values after downstream filters have run. Hydration
    merges this result into a snapshot and defers recording until it emits.

    Args:
        state: The root of the states to get the delta for.

    Returns:
        The resolved delta.
    """
    # No collector at all when this delta is not delivered, so that nothing
    # it carries counts as sent, at any depth of the traversal.
    pending: list[_DeltaRecord] | None = [] if _record_delta_values.get() else None
    records_token = _pending_delta_records.set(pending)
    try:
        delta = await _resolve_delta(state.get_delta())
    finally:
        _pending_delta_records.reset(records_token)
    if pending:
        if (deferred := _deferred_delta_records.get()) is None:
            _commit_delta_records(pending, delta)
        else:
            deferred.extend(pending)
    return delta


def clean_state(state: StateNode) -> None:
    """Reset the dirty vars of a state and, through their ``_clean``, its dirty substates.

    Args:
        state: The state.
    """
    substates = state.substates
    for substate in state.dirty_substates:
        if substate in substates:
            substates[substate]._clean()
    state.dirty_vars = set()
    state.dirty_substates = set()
