"""Tests for state manager token expiration."""

import asyncio
import gc
import time
import weakref
from collections.abc import AsyncGenerator, Callable

import pytest
import pytest_asyncio
from reflex_base.state.token import BaseStateToken, StateToken

from reflex.istate.manager import _SessionRenewals
from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.memory import StateManagerMemory
from reflex.state import BaseState
from reflex.utils import prerequisites


class ExpiringState(BaseState):
    """A test state for expiration-specific manager tests."""

    value: int = 0


class ExpiringChildState(ExpiringState):
    """A substate of the expiration test state."""

    child_value: int = 0


class OtherExpiringRoot(BaseState):
    """The root of another state tree."""


def test_session_renewals_are_due_after_a_tenth_of_the_lifetime():
    """A session is due a new deadline a tenth of the token expiration after its last."""
    renewals = _SessionRenewals()
    token = BaseStateToken(ident="session", cls=ExpiringChildState)
    assert renewals.last(token, 1000, 100) is None

    renewals.record(token, 1000, 100)
    # Any token of the session's tree names the session.
    for cls in (ExpiringState, ExpiringChildState):
        assert renewals.last(token.with_cls(cls), 1000, 100) == 1000
        assert renewals.last(token.with_cls(cls), 1009.9, 100) == 1000
        assert renewals.last(token.with_cls(cls), 1010, 100) is None
    # A shorter lifetime makes the same renewal due earlier.
    assert renewals.last(token, 1005, 50) is None

    # Another session and another tree of the same client renew on their own.
    assert (
        renewals.last(BaseStateToken(ident="other", cls=ExpiringState), 1001, 100)
        is None
    )
    other_tree = BaseStateToken(ident="session", cls=OtherExpiringRoot)
    assert renewals.last(other_tree, 1001, 100) is None
    renewals.record(other_tree, 1005, 100)
    assert renewals.last(other_tree, 1012, 100) == 1005
    assert renewals.last(token, 1012, 100) is None


def test_session_renewals_skip_standalone_tokens():
    """A token with no siblings has no deadline to share, so it is always due."""
    renewals = _SessionRenewals()
    token = StateToken(ident="standalone", cls=dict)
    renewals.record(token, 1000, 100)
    assert renewals.last(token, 1000, 100) is None
    assert renewals._renewed_at == {}


def test_session_renewals_forget_sessions_due_again():
    """Recording a renewal drops those old enough to be due, so idle sessions do not pile up."""
    renewals = _SessionRenewals()
    tokens = [BaseStateToken(ident=f"session-{i}", cls=ExpiringState) for i in range(4)]
    for i, token in enumerate(tokens):
        renewals.record(token, 1000 + i, 100)
    assert renewals._renewed_at == {
        (f"session-{i}", ExpiringState): 1000 + i for i in range(4)
    }

    # Renewing a session again moves it behind the others.
    renewals.record(tokens[0], 1004, 100)
    assert list(renewals._renewed_at.items()) == [
        (("session-1", ExpiringState), 1001),
        (("session-2", ExpiringState), 1002),
        (("session-3", ExpiringState), 1003),
        (("session-0", ExpiringState), 1004),
    ]

    renewals.record(tokens[3], 1012, 100)
    assert list(renewals._renewed_at.items()) == [
        (("session-0", ExpiringState), 1004),
        (("session-3", ExpiringState), 1012),
    ]

    # With no lifetime every renewal is due at once, and none is kept.
    renewals.record(tokens[1], 1012, 0)
    assert renewals._renewed_at == {}


async def _poll_until(
    predicate: Callable[[], bool],
    *,
    timeout: float = 3.0,
    interval: float = 0.05,
):
    """Poll until a predicate succeeds.

    Args:
        predicate: The predicate to evaluate.
        timeout: The maximum time to wait.
        interval: The delay between attempts.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(interval)
    assert predicate()


@pytest_asyncio.fixture(loop_scope="function")
async def state_manager_memory() -> AsyncGenerator[StateManagerMemory]:
    """Create a memory state manager with a short expiration.

    Yields:
        The memory state manager under test.
    """
    state_manager = StateManagerMemory(token_expiration=1)
    yield state_manager
    await state_manager.close()


@pytest.mark.asyncio
async def test_memory_state_manager_evicts_expired_state(
    state_manager_memory: StateManagerMemory,
    token: str,
):
    """Expired states should be removed from the in-memory cache and locks."""
    state_token = BaseStateToken(ident=token, cls=ExpiringState)

    async with state_manager_memory.modify_state(state_token) as state:
        state.value = 42

    assert token in state_manager_memory.states
    assert token in state_manager_memory._states_locks
    assert token in state_manager_memory._token_expires_at

    await _poll_until(
        lambda: (
            token not in state_manager_memory.states
            and token not in state_manager_memory._states_locks
            and token not in state_manager_memory._token_expires_at
        )
    )


@pytest.mark.asyncio
async def test_memory_state_manager_frees_expired_state_tree(
    state_manager_memory: StateManagerMemory,
    token: str,
):
    """Expired state trees should be freed without a cyclic garbage collection."""
    root = await state_manager_memory.get_state(
        BaseStateToken(ident=token, cls=ExpiringChildState)
    )
    root_ref = weakref.ref(root)
    child_ref = weakref.ref(await root.get_state(ExpiringChildState))
    del root

    gc.disable()
    try:
        await _poll_until(lambda: token not in state_manager_memory.states)
        assert root_ref() is None
        assert child_ref() is None
    finally:
        gc.enable()


@pytest_asyncio.fixture(loop_scope="function")
async def state_manager_disk(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[StateManagerDisk]:
    """Create a disk state manager with a short expiration and no write debounce.

    Args:
        tmp_path: A temporary directory for the state files.
        monkeypatch: The pytest monkeypatch fixture.

    Yields:
        The disk state manager under test.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(token_expiration=1, _write_debounce_seconds=0)
    yield state_manager
    await state_manager.close()


@pytest.mark.asyncio
async def test_disk_state_manager_evicts_expired_lock_and_state_tree(
    state_manager_disk: StateManagerDisk,
    token: str,
):
    """Expired tokens should drop their lock and free their state tree."""
    async with state_manager_disk.modify_state(
        BaseStateToken(ident=token, cls=ExpiringChildState)
    ) as root:
        root_ref = weakref.ref(root)
        child_ref = weakref.ref(await root.get_state(ExpiringChildState))
    del root
    assert token in state_manager_disk._states_locks

    gc.disable()
    try:
        await _poll_until(lambda: token not in state_manager_disk.states)
        assert token not in state_manager_disk._states_locks
        assert root_ref() is None
        assert child_ref() is None
    finally:
        gc.enable()


@pytest.mark.asyncio
async def test_disk_state_manager_keeps_held_token(
    state_manager_disk: StateManagerDisk,
    token: str,
):
    """A token whose lock is held should not expire until the lock is released."""
    state_token = BaseStateToken(ident=token, cls=ExpiringChildState)
    async with state_manager_disk.modify_state(state_token) as root:
        await asyncio.sleep(1.5)
        assert state_manager_disk.states[token] is root
        assert state_manager_disk._states_locks[token].locked()
        assert len(root.substates) == 1

    await _poll_until(lambda: token not in state_manager_disk._states_locks)
    assert token not in state_manager_disk.states


@pytest.mark.asyncio
async def test_disk_state_manager_set_state_refreshes_expiration(
    state_manager_disk: StateManagerDisk,
    token: str,
):
    """Persisting a state should start a fresh expiration window."""
    state_token = BaseStateToken(ident=token, cls=ExpiringChildState)
    state = await state_manager_disk.get_state(state_token)
    touched_at, _ = state_manager_disk._token_last_touched[token]

    await asyncio.sleep(0.05)
    await state_manager_disk.set_state(state_token, state)

    assert state_manager_disk._token_last_touched[token][0] > touched_at


@pytest.mark.asyncio
async def test_disk_state_manager_writes_expired_pending_state_tree(
    state_manager_disk: StateManagerDisk,
    token: str,
):
    """A state tree that expires before its debounced write is still fully written."""
    state_manager_disk._write_debounce_seconds = 2
    first_token = BaseStateToken(ident=f"{token}-first", cls=ExpiringChildState)
    pending_token = BaseStateToken(ident=token, cls=ExpiringChildState)
    async with state_manager_disk.modify_state(first_token):
        pass
    await asyncio.sleep(0.5)
    async with state_manager_disk.modify_state(pending_token) as root:
        child = await root.get_state(ExpiringChildState)
        child.child_value = 1
    del root, child

    await _poll_until(lambda: token not in state_manager_disk.states, timeout=5)
    written_child = await state_manager_disk.load_state(pending_token)
    assert isinstance(written_child, ExpiringChildState)
    assert written_child.child_value == 1


@pytest.mark.asyncio
async def test_memory_state_manager_get_state_refreshes_expiration(
    state_manager_memory: StateManagerMemory,
    token: str,
):
    """Accessing a state should extend its expiration window."""
    state_token = BaseStateToken(ident=token, cls=ExpiringState)
    state = await state_manager_memory.get_state(state_token)
    assert isinstance(state, ExpiringState)
    state.value = 7
    expires_at = state_manager_memory._token_expires_at[token]

    await asyncio.sleep(0.6)

    same_state = await state_manager_memory.get_state(state_token)
    assert same_state is state
    assert state_manager_memory._token_expires_at[token] > expires_at

    await asyncio.sleep(0.6)

    assert token in state_manager_memory.states

    await _poll_until(lambda: token not in state_manager_memory.states)


@pytest.mark.asyncio
async def test_memory_state_manager_set_state_refreshes_expiration(
    state_manager_memory: StateManagerMemory,
    token: str,
):
    """Persisting a state should extend its expiration window."""
    state_token = BaseStateToken(ident=token, cls=ExpiringState)
    state = await state_manager_memory.get_state(state_token)
    assert isinstance(state, ExpiringState)
    state.value = 17
    expires_at = state_manager_memory._token_expires_at[token]

    await asyncio.sleep(0.6)

    await state_manager_memory.set_state(state_token, state)

    assert state_manager_memory._token_expires_at[token] > expires_at

    await asyncio.sleep(0.6)

    assert token in state_manager_memory.states

    await _poll_until(lambda: token not in state_manager_memory.states)


@pytest.mark.asyncio
async def test_memory_state_manager_multiple_accesses_extend_expiration(
    state_manager_memory: StateManagerMemory,
    token: str,
):
    """Repeated accesses should keep the state alive until it goes idle."""
    state_token = BaseStateToken(ident=token, cls=ExpiringState)
    state = await state_manager_memory.get_state(state_token)
    assert isinstance(state, ExpiringState)
    expires_at = state_manager_memory._token_expires_at[token]

    for _ in range(3):
        await asyncio.sleep(0.25)
        assert await state_manager_memory.get_state(state_token) is state
        assert state_manager_memory._token_expires_at[token] > expires_at
        expires_at = state_manager_memory._token_expires_at[token]

    await asyncio.sleep(0.6)

    assert token in state_manager_memory.states

    await _poll_until(lambda: token not in state_manager_memory.states)


@pytest.mark.asyncio
async def test_memory_state_manager_returns_fresh_state_after_eviction(
    state_manager_memory: StateManagerMemory,
    token: str,
):
    """A token should get a fresh state after the previous one expires."""
    state_token = BaseStateToken(ident=token, cls=ExpiringState)
    state = await state_manager_memory.get_state(state_token)
    assert isinstance(state, ExpiringState)
    state.value = 99

    await _poll_until(lambda: token not in state_manager_memory.states)

    fresh_state = await state_manager_memory.get_state(state_token)
    assert isinstance(fresh_state, ExpiringState)
    assert fresh_state is not state
    assert fresh_state.value == 0


@pytest.mark.asyncio
async def test_memory_state_manager_close_cancels_expiration_task(
    state_manager_memory: StateManagerMemory,
    token: str,
):
    """Closing the manager should cancel the expiration task cleanly."""
    await state_manager_memory.get_state(BaseStateToken(ident=token, cls=ExpiringState))

    expiration_task = state_manager_memory._expiration_task
    assert expiration_task is not None
    assert not expiration_task.done()

    await state_manager_memory.close()

    assert state_manager_memory._expiration_task is None
    assert expiration_task.done()

    await state_manager_memory.close()


@pytest.mark.asyncio
async def test_memory_state_manager_refreshes_expiration_after_locked_access(
    state_manager_memory: StateManagerMemory,
    token: str,
):
    """Releasing a long-held state should start a fresh expiration window."""
    state_token = BaseStateToken(ident=token, cls=ExpiringState)

    async with state_manager_memory.modify_state(state_token) as state:
        state.value = 5
        expires_at = state_manager_memory._token_expires_at[token]
        await asyncio.sleep(1.2)
        assert token in state_manager_memory.states

    assert state_manager_memory._token_expires_at[token] > expires_at

    await asyncio.sleep(0.6)

    assert token in state_manager_memory.states

    await _poll_until(lambda: token not in state_manager_memory.states)
