"""Tests for state manager lock isolation."""

import asyncio
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import pytest
from reflex_base.utils.exceptions import ReflexRuntimeError

from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.redis import StateManagerRedis
from reflex.istate.manager.token import BaseStateToken
from reflex.state import BaseState
from reflex.utils import prerequisites
from tests.units.mock_redis import mock_redis


class StateManagerWithLock(Protocol):
    """State manager protocol exposing the internal manager lock."""

    _state_manager_lock: asyncio.Lock


class LinkedRootState(BaseState):
    """A root state that holds links to shared states, like rx.State."""

    _reflex_internal_links: dict[str, str] | None = None


def _memory_state_manager_factory(
    _: Path, __: pytest.MonkeyPatch
) -> Callable[[], StateManagerMemory]:
    """Create in-memory state managers.

    Returns:
        A factory for in-memory state managers.
    """
    return StateManagerMemory


def _disk_state_manager_factory(
    states_directory: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[], StateManagerDisk]:
    """Create disk state managers isolated to a temporary states directory.

    Args:
        states_directory: The temporary directory for disk state files.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        A factory for isolated disk state managers.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: states_directory)
    return StateManagerDisk


def _redis_state_manager_factory(
    _: Path, __: pytest.MonkeyPatch
) -> Callable[[], StateManagerRedis]:
    """Create redis state managers backed by mock redis.

    Returns:
        A factory for redis state managers.
    """
    return lambda: StateManagerRedis(redis=mock_redis())


@pytest.mark.parametrize(
    "state_manager_factory_factory",
    [
        pytest.param(_memory_state_manager_factory, id="memory"),
        pytest.param(_disk_state_manager_factory, id="disk"),
        pytest.param(_redis_state_manager_factory, id="redis"),
    ],
)
def test_state_manager_lock_is_instance_local(
    state_manager_factory_factory: Callable[
        [Path, pytest.MonkeyPatch], Callable[[], StateManagerWithLock]
    ],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Each state manager instance should own its manager lock."""
    state_manager_factory = state_manager_factory_factory(tmp_path, monkeypatch)
    first = state_manager_factory()
    second = state_manager_factory()

    assert first._state_manager_lock is not second._state_manager_lock


async def test_modify_state_with_links_releases_the_lock_when_linking_fails(
    monkeypatch: pytest.MonkeyPatch,
):
    """The state lock is released when patching in the linked states raises.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
    """
    manager = StateManagerMemory()
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=LinkedRootState)
    async with manager.modify_state(token) as state:
        state._reflex_internal_links = {}
    # Fail the link setup at its import of the shared-state machinery.
    monkeypatch.setitem(sys.modules, "reflex.istate.shared", None)

    with pytest.raises(ImportError):
        async with manager.modify_state_with_links(token):
            pass

    assert not manager._states_locks[token.lock_key].locked()
    await manager.close()


@pytest.mark.parametrize(
    "state_manager_factory_factory",
    [
        pytest.param(_memory_state_manager_factory, id="memory"),
        pytest.param(_disk_state_manager_factory, id="disk"),
    ],
)
async def test_local_lock_cycle_detection(
    state_manager_factory_factory: Callable[
        [Path, pytest.MonkeyPatch], Callable[[], StateManagerMemory | StateManagerDisk]
    ],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Acquiring local state locks in a cycle raises immediately instead of hanging."""
    manager = state_manager_factory_factory(tmp_path, monkeypatch)()
    tok_a = BaseStateToken(ident="tok-a", cls=LinkedRootState)
    tok_b = BaseStateToken(ident="tok-b", cls=LinkedRootState)
    barrier = asyncio.Barrier(2)

    async def take_in_order(first: BaseStateToken, second: BaseStateToken) -> None:
        async with manager.modify_state(first):
            await barrier.wait()
            async with manager.modify_state(second):
                pass

    try:
        async with asyncio.timeout(2.0):
            results = await asyncio.gather(
                take_in_order(tok_a, tok_b),
                take_in_order(tok_b, tok_a),
                return_exceptions=True,
            )

        if results[0] is None:
            assert isinstance(results[1], ReflexRuntimeError)
            assert (
                str(results[1])
                == "Deadlock detected while acquiring lock for token tok-a."
            )
        else:
            assert results[1] is None
            assert isinstance(results[0], ReflexRuntimeError)
            assert (
                str(results[0])
                == "Deadlock detected while acquiring lock for token tok-b."
            )

        async with asyncio.timeout(2.0):
            with pytest.raises(ReflexRuntimeError) as exc_info:
                async with manager.modify_state(tok_a):
                    async with manager.modify_state(tok_a):
                        pass
        assert (
            str(exc_info.value)
            == "Deadlock detected while acquiring lock for token tok-a."
        )
        assert not manager._states_locks[tok_a.lock_key].locked()
        assert not manager._states_locks[tok_b.lock_key].locked()
    finally:
        await manager.close()


async def test_evicted_lock_release_does_not_clear_replacement_owner():
    """Releasing an evicted lock must not erase the replacement lock's owner tracking."""
    manager = StateManagerMemory()
    tok = BaseStateToken(ident="tok-evict", cls=LinkedRootState)
    holder1_entered = asyncio.Event()
    holder1_release = asyncio.Event()
    waiter1_done = asyncio.Event()

    async def holder1():
        async with manager.modify_state(tok):
            holder1_entered.set()
            await holder1_release.wait()

    async def waiter_on_evicted_lock():
        await holder1_entered.wait()
        async with manager.modify_state(tok):
            waiter1_done.set()

    async def run_replacement():
        async with manager.modify_state(tok):
            new_lock = manager._states_locks[tok.lock_key]
            assert new_lock is not old_lock
            # Release holder1 and drain waiter1 on old_lock while new_lock is held.
            holder1_release.set()
            await t_holder1
            await t_waiter1
            assert waiter1_done.is_set()
            # Same task re-entering the replacement lock must still detect a cycle.
            async with asyncio.timeout(1.0):
                with pytest.raises(ReflexRuntimeError) as exc_info:
                    async with manager.modify_state(tok):
                        pass
            assert (
                str(exc_info.value)
                == f"Deadlock detected while acquiring lock for token {tok.lock_key}."
            )

    t_holder1 = asyncio.create_task(holder1())
    t_waiter1 = asyncio.create_task(waiter_on_evicted_lock())
    try:
        await holder1_entered.wait()
        # Let waiter1 grab the old lock reference and queue on it.
        await asyncio.sleep(0)
        old_lock = manager._states_locks[tok.lock_key]
        # Evict the old token entry so the next caller allocates a replacement lock.
        manager._purge_token(tok)

        await run_replacement()
    finally:
        holder1_release.set()
        await asyncio.gather(t_holder1, t_waiter1, return_exceptions=True)
        await manager.close()


async def test_handoff_waiter_still_tracks_wait_for_cycle():
    """Waiting on an unlocked lock during waiter handoff must still register waiting_for."""
    manager = StateManagerMemory()
    tok_a = BaseStateToken(ident="tok-handoff-a", cls=LinkedRootState)
    tok_b = BaseStateToken(ident="tok-handoff-b", cls=LinkedRootState)
    holder_entered = asyncio.Event()
    holder_release = asyncio.Event()

    async def initial_holder() -> None:
        async with manager.modify_state(tok_a):
            holder_entered.set()
            await holder_release.wait()

    async def woken_waiter() -> None:
        await holder_entered.wait()
        async with manager.modify_state(tok_a), manager.modify_state(tok_b):
            pass

    t_holder = asyncio.create_task(initial_holder())
    t_waiter = asyncio.create_task(woken_waiter())
    try:
        await holder_entered.wait()
        # Let woken_waiter enter _acquire_local_lock and queue on lock_a.
        await asyncio.sleep(0)
        lock_a = manager._states_locks[tok_a.lock_key]
        assert lock_a in manager._lock_waiters

        async with manager.modify_state(tok_b):
            holder_release.set()
            # One yield lets initial_holder release lock_a, waking t_waiter without
            # letting t_waiter run yet: lock_a.locked() is False during handoff.
            await asyncio.sleep(0)
            assert not lock_a.locked()
            assert lock_a in manager._lock_waiters
            async with asyncio.timeout(2.0), manager.modify_state(tok_a):
                pass

        with pytest.raises(ReflexRuntimeError) as exc_info:
            await t_waiter
        assert (
            str(exc_info.value)
            == f"Deadlock detected while acquiring lock for token {tok_b.lock_key}."
        )
        assert manager._lock_waiters == {}
        assert manager._waiting_for == {}
    finally:
        holder_release.set()
        await asyncio.gather(t_holder, t_waiter, return_exceptions=True)
        await manager.close()
