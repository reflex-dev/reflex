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
