"""Tests specific to redis state manager."""

import asyncio
import contextlib
import enum
import gc
import logging
import os
import time
import uuid
from collections import Counter
from collections.abc import AsyncGenerator, Awaitable, Callable
from types import ModuleType
from typing import Any, cast
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio
from redis.backoff import ConstantBackoff
from redis.exceptions import (
    AuthenticationError,
    ClusterDownError,
    ReadOnlyError,
    RedisError,
    ResponseError,
)
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from reflex_base.constants import Env
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.environment import environment
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import EnvironmentVarValueError, LockExpiredError
from reflex_base.vars.base import computed_var

from reflex.istate.manager import redis as redis_manager
from reflex.istate.manager.redis import (
    _ACQUIRE_LOCK_SCRIPT,
    _RELEASE_LOCK_SCRIPT,
    LEASE_CHANGES_LOST_MESSAGE,
    RedisPubSubMessage,
    StateManagerRedis,
    _CachedStateLock,
    _default_lock_expiration,
    _default_oplock_hold_time_ms,
)
from reflex.istate.storage import Cookie, LocalStorage, SessionStorage
from reflex.state import _RESEND_VAR_ERRORS_MESSAGE, BaseState
from reflex.utils import prerequisites
from tests.units.mock_redis import mock_redis, real_redis


class RedisTestState(BaseState):
    """A test state for redis state manager tests."""

    foo: str = "bar"
    count: int = 0


class SubState1(RedisTestState):
    """A test substate for redis state manager tests."""

    child_value: str = ""


class SubState2(RedisTestState):
    """A test substate for redis state manager tests."""


class TreeRoot(BaseState):
    """The root of a state tree with a value in each state."""

    root_value: int = 0


class TreeFirst(TreeRoot):
    """A substate of the tree root."""

    first_value: int = 0


class TreeSecond(TreeRoot):
    """Another substate of the tree root."""

    second_value: int = 0


class RedisAppObjectState(BaseState):
    """A root state holding an instance of an app-defined class."""

    _value: Any = None


class ResyncRoot(BaseState):
    """The root of a state tree whose client has to be resynced."""

    count: int = 0

    @computed_var(cache=False)
    def doubled(self) -> int:
        """Twice the count, recomputed for every delta.

        Returns:
            Twice the count.
        """
        return self.count * 2


class ResyncChild(ResyncRoot):
    """A substate of the tree to resync."""

    child_count: int = 0


class ResyncOtherChild(ResyncRoot):
    """A substate that the modifications after the loss do not load themselves."""

    other_count: int = 0


# Whether the service ResyncServiceRoot.status reads is up.
_resync_service = {"up": True}


class ResyncServiceRoot(BaseState):
    """The root of a tree to resync with a computed var that raises while its service is down."""

    count: int = 0

    @computed_var
    def status(self) -> str:
        """The status of the service, with the count.

        Returns:
            The status.

        Raises:
            ConnectionError: While the service is down.
        """
        if not _resync_service["up"]:
            msg = "service down"
            raise ConnectionError(msg)
        return f"up {self.count}"


class StorageRoot(BaseState):
    """The root of a tree whose substates each hold a browser storage var."""


class CookieStorageState(StorageRoot):
    """A substate holding a cookie."""

    value: str = Cookie("")


class LocalStorageState(StorageRoot):
    """A substate holding a localStorage var."""

    value: str = LocalStorage("")


class CartStorageState(StorageRoot):
    """A storage preference and persisted data sharing one expiry."""

    sort: str = LocalStorage("")
    items: int = 0


class SessionStorageState(StorageRoot):
    """A substate holding a sessionStorage var."""

    value: str = SessionStorage("")


@pytest.mark.asyncio
async def test_get_state_reads_tree_in_one_command():
    """Read persisted and missing states together, preserving their tree positions."""
    redis = mock_redis()
    manager = StateManagerRedis(redis=redis)
    token = BaseStateToken(ident="batched-read", cls=RedisTestState)
    persisted = RedisTestState()
    persisted.foo = "persisted"
    classes = sorted(
        manager._get_required_state_classes(RedisTestState, subclasses=True),
        key=lambda cls: cls.get_full_name(),
    )
    redis.mget = AsyncMock(
        return_value=[
            persisted._serialize() if cls is RedisTestState else None for cls in classes
        ]
    )

    state = await manager.get_state(token)

    assert isinstance(state, RedisTestState)
    assert state.foo == "persisted"
    assert state.count == 0
    assert set(state.substates) == {SubState1.get_name(), SubState2.get_name()}
    assert all(child.parent_state is state for child in state.substates.values())
    redis.mget.assert_awaited_once_with([str(token.with_cls(cls)) for cls in classes])
    await manager.close()


@pytest.mark.asyncio
async def test_get_state_reuses_populated_tree_without_reading():
    """Fetching an already attached state must not contact Redis or replace it."""
    redis = mock_redis()
    manager = StateManagerRedis(redis=redis)
    token = BaseStateToken(ident="populated-read", cls=SubState1)
    state = RedisTestState()
    redis.mget = AsyncMock(return_value=[])
    redis.pipeline = Mock(side_effect=AssertionError("Unexpected Redis read"))

    child = await manager.get_state(token, top_level=False, for_state_instance=state)

    assert child is state.substates[SubState1.get_name()]
    redis.mget.assert_not_awaited()
    await manager.close()


@pytest.mark.asyncio
async def test_get_state_keeps_a_state_attached_while_it_was_reading():
    """A state another task attached during the read is not replaced by the one read.

    A background task can call ``get_state`` without the lock, on a tree it
    shares with the other tasks of its process. A task that holds the lock can
    attach the same state, and write to it, before the read returns.
    """
    redis = mock_redis()
    manager = StateManagerRedis(redis=redis)
    token = BaseStateToken(ident="racing-read", cls=TreeFirst)
    root = TreeRoot(init_substates=False, _reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    stale = TreeFirst(init_substates=False, _reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    attached = TreeFirst(init_substates=False, _reflex_internal_init=True)  # pyright: ignore[reportCallIssue]

    def read_while_another_task_attaches(keys: list[str]) -> list[bytes]:
        attached.parent_state = root
        root.substates[TreeFirst.get_name()] = attached
        attached.first_value = 1
        return [stale._serialize()]

    redis.mget = AsyncMock(side_effect=read_while_another_task_attaches)

    state = await manager.get_state(token, top_level=False, for_state_instance=root)

    assert state is attached
    assert root.substates == {TreeFirst.get_name(): attached}
    assert attached.first_value == 1
    await manager.close()


@pytest.fixture
def root_state() -> type[RedisTestState]:

    return RedisTestState


async def _subscribed(state_manager: StateManagerRedis) -> StateManagerRedis:
    """Wait until the manager's lock updates subscription is confirmed.

    Leases are only taken once it is, so tests that expect one must wait for it.

    Args:
        state_manager: The StateManagerRedis to wait for.

    Returns:
        The same StateManagerRedis.
    """
    await state_manager._ensure_lock_task_subscribed()
    return state_manager


@pytest_asyncio.fixture(loop_scope="function")
async def state_manager_redis(
    root_state: type[RedisTestState],
    request: pytest.FixtureRequest,
) -> AsyncGenerator[StateManagerRedis]:
    """Get a StateManagerRedis with a real or mocked redis client.

    Args:
        root_state: The root state class.
        request: Fixtures used by this test.

    Yields:
        The StateManagerRedis.
    """
    async with real_redis() as redis:
        if redis is None:
            redis = mock_redis()
        state_manager = StateManagerRedis(redis=redis)
        # Best effort: tests that need no lease must still run on a Redis that
        # rejects CONFIG, where the subscription never confirms.
        with contextlib.suppress(TimeoutError, asyncio.TimeoutError):
            await state_manager._ensure_lock_task_subscribed()
        test_start = time.monotonic()
        try:
            yield state_manager
            # Short leases deliberately expire or renew during the test. Their
            # fixture restores the default lifetime before this teardown runs.
            if "short_lock_expiration" not in request.fixturenames:
                elapsed_ms = (time.monotonic() - test_start) * 1000
                assert elapsed_ms < state_manager.lock_expiration
        finally:
            await state_manager.close()


@pytest_asyncio.fixture(loop_scope="function")
async def other_state_manager(
    state_manager_redis: StateManagerRedis,
) -> AsyncGenerator[Callable[[], Awaitable[StateManagerRedis]]]:
    """Get a factory for subscribed managers standing in for other app instances.

    On a real Redis each gets its own client, so closing one leaves the shared
    client usable; all of them are closed after the test.

    Args:
        state_manager_redis: The StateManagerRedis whose Redis they share.

    Yields:
        The factory.
    """
    async with contextlib.AsyncExitStack() as stack:

        async def create() -> StateManagerRedis:
            manager = StateManagerRedis(
                redis=prerequisites.get_redis() or state_manager_redis.redis
            )
            stack.push_async_callback(manager.close)
            return await _subscribed(manager)

        yield create


@pytest.fixture
def event_log(state_manager_redis: StateManagerRedis) -> list[dict[str, Any]]:
    """Get the redis event log from the state manager.

    Args:
        state_manager_redis: The StateManagerRedis.

    Returns:
        The redis event log.
    """
    return state_manager_redis.redis._internals["event_log"]  # pyright: ignore[reportAttributeAccessIssue]


@pytest.fixture
def event_log_on_update(state_manager_redis: StateManagerRedis) -> asyncio.Event:
    """Get the event for new event records being added to the redis event log.

    Wait for the events an operation causes with ``_wait_for_keyspace_events``:
    the next event to arrive may not be the one a test expects.

    Args:
        state_manager_redis: The StateManagerRedis.

    Returns:
        The event that is set when new events are added to the redis event log.
    """
    return state_manager_redis.redis._internals["event_log_on_update"]  # pyright: ignore[reportAttributeAccessIssue]


def _count_keyspace_events(
    event_log: list[dict[str, Any]], key_suffix: bytes, operation: bytes
) -> int:
    """Count the logged keyspace events of an operation on matching keys.

    Args:
        event_log: The redis event log.
        key_suffix: The end of the keys to count events of.
        operation: The operation, such as ``b"set"`` or ``b"del"``.

    Returns:
        The number of matching events.
    """
    return sum(
        1
        for ev in event_log
        if ev["channel"].endswith(key_suffix) and ev["data"] == operation
    )


async def _wait_for_keyspace_events(
    event_log: list[dict[str, Any]],
    event_log_on_update: asyncio.Event,
    key_suffix: bytes,
    operation: bytes,
    count: int,
) -> int:
    """Wait until the event log holds a number of events of an operation.

    A real redis delivers keyspace events on a connection of their own, so the
    next logged event may be any of those an operation causes, not the one a
    test expects.

    Args:
        event_log: The redis event log.
        event_log_on_update: The event set when the event log grows.
        key_suffix: The end of the keys to count events of.
        operation: The operation, such as ``b"set"`` or ``b"del"``.
        count: The number of events to wait for.

    Returns:
        The number of matching events, which may exceed count.
    """
    async with asyncio.timeout(5):
        while (
            logged := _count_keyspace_events(event_log, key_suffix, operation)
        ) < count:
            event_log_on_update.clear()
            await event_log_on_update.wait()
    return logged


@pytest.mark.asyncio
async def test_basic_get_set(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
):
    """Test basic operations of StateManagerRedis.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
    """
    state_manager_redis._oplock_enabled = False

    token = str(uuid.uuid4())

    fresh_state = await state_manager_redis.get_state(
        BaseStateToken(ident=token, cls=root_state)
    )
    fresh_state.foo = "baz"
    fresh_state.count = 42
    await state_manager_redis.set_state(
        BaseStateToken(ident=token, cls=root_state), fresh_state
    )


async def test_modify(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
):
    """Test modifying state with StateManagerRedis.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
    """
    state_manager_redis._oplock_enabled = False

    token = str(uuid.uuid4())

    # Initial modify should set count to 1
    async with state_manager_redis.modify_state(
        BaseStateToken(ident=token, cls=root_state)
    ) as new_state:
        new_state.count = 1

    # Subsequent modify should set count to 2
    async with state_manager_redis.modify_state(
        BaseStateToken(ident=token, cls=root_state)
    ) as new_state:
        assert isinstance(new_state, root_state)
        assert new_state.count == 1
        new_state.count += 2

    final_state = await state_manager_redis.get_state(
        BaseStateToken(ident=token, cls=root_state)
    )
    assert isinstance(final_state, root_state)
    assert final_state.count == 3


@pytest.mark.parametrize(
    "locking_path", ["disabled", "contended", "lease_ended", "cached"]
)
async def test_modify_cancelled_persists_state(
    state_manager_redis: StateManagerRedis,
    monkeypatch: pytest.MonkeyPatch,
    locking_path: str,
):
    """Keep mutations and cancellation cleanup visible to the next handler.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        monkeypatch: The pytest monkeypatch fixture.
        locking_path: The Redis locking path to exercise.
    """
    manager = state_manager_redis
    manager._oplock_enabled = locking_path != "disabled"
    if locking_path == "contended":
        monkeypatch.setattr(manager, "_n_lock_contenders", AsyncMock(return_value=1))
    elif locking_path == "lease_ended":
        monkeypatch.setattr(
            manager, "_create_lease_break_task", AsyncMock(return_value=None)
        )
    elif locking_path == "cached":
        await _subscribed(manager)

    token = BaseStateToken(ident=str(uuid.uuid4()), cls=RedisTestState)
    started = asyncio.Event()

    async def modify():
        """Mutate state before cancellation and again during handler cleanup."""
        async with manager.modify_state(token) as state:
            state.count = 1
            state.substates[SubState1.get_name()].child_value = "child update"
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                state.foo = "cancelled"

    task = asyncio.create_task(modify())
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel("superseded")
        with pytest.raises(asyncio.CancelledError, match="superseded"):
            await task
        assert task.cancelled()

        async with manager.modify_state(token) as state:
            assert isinstance(state, RedisTestState)
            assert state.count == 1
            assert state.foo == "cancelled"
            child = state.substates[SubState1.get_name()]
            assert isinstance(child, SubState1)
            assert child.child_value == "child update"
            state.count += 1

        # Closing flushes a cached lease; a fresh read must see persisted state.
        await manager.close()
        persisted = await manager.get_state(token)
        assert isinstance(persisted, RedisTestState)
        assert persisted.count == 2
        assert persisted.foo == "cancelled"
        persisted_child = persisted.substates[SubState1.get_name()]
        assert isinstance(persisted_child, SubState1)
        assert persisted_child.child_value == "child update"
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def test_repeated_cancellation_waits_for_state_save(
    state_manager_redis: StateManagerRedis,
    monkeypatch: pytest.MonkeyPatch,
):
    """Keep the Redis lock until a repeatedly cancelled handler finishes saving.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        monkeypatch: The pytest monkeypatch fixture.
    """
    manager = state_manager_redis
    manager._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=RedisTestState)
    started = asyncio.Event()
    saving = asyncio.Event()
    release_save = asyncio.Event()
    original_set_state = manager.set_state

    async def save(*args, **kwargs):
        """Pause the state write while the handler is cancelled again."""
        saving.set()
        await release_save.wait()
        await original_set_state(*args, **kwargs)

    monkeypatch.setattr(manager, "set_state", save)

    async def modify():
        """Mutate state and suspend until superseded."""
        async with manager.modify_state(token) as state:
            state.count = 1
            started.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(modify())
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel("superseded")
        await asyncio.wait_for(saving.wait(), timeout=5)
        for _ in range(2):
            task.cancel("shutdown")
            await asyncio.sleep(0)
        assert not task.done()
        assert await manager.redis.get(manager._lock_key(token)) is not None
        release_save.set()
        with pytest.raises(asyncio.CancelledError, match="superseded"):
            await task
        persisted = await manager.get_state(token)
        assert isinstance(persisted, RedisTestState)
        assert persisted.count == 1
        assert await manager.redis.get(manager._lock_key(token)) is None
    finally:
        release_save.set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


async def test_modify_exception_persists_state(
    state_manager_redis: StateManagerRedis,
):
    """Keep the writes of a handler that raises, like the other state managers.

    Args:
        state_manager_redis: The StateManagerRedis to test.
    """
    manager = state_manager_redis
    manager._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=RedisTestState)
    with pytest.raises(RuntimeError, match="handler failed"):
        async with manager.modify_state(token) as state:
            state.count = 1
            msg = "handler failed"
            raise RuntimeError(msg)
    persisted = await manager.get_state(token)
    assert isinstance(persisted, RedisTestState)
    assert persisted.count == 1


async def test_modify_cancelled_does_not_save_after_lock_expiry(
    state_manager_redis: StateManagerRedis,
):
    """Cancellation must not bypass the lock fence when saving state.

    Args:
        state_manager_redis: The StateManagerRedis to test.
    """
    manager = state_manager_redis
    manager._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=RedisTestState)
    async with manager.modify_state(token) as state:
        state.count = 1

    with pytest.raises(LockExpiredError):
        async with manager.modify_state(token) as state:
            state.count = 2
            await manager.redis.delete(manager._lock_key(token))
            raise asyncio.CancelledError
    persisted = await manager.get_state(token)
    assert isinstance(persisted, RedisTestState)
    assert persisted.count == 1


async def test_get_state_discards_unpicklable_state(
    state_manager_redis: StateManagerRedis,
    app_classes_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
):
    """A stored state that can no longer be unpickled is replaced.

    After a deploy changes a class held in a state var, unpickling the stored
    state fails before the schema check. The tab must get a fresh state instead
    of failing on every event until the redis key expires.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        app_classes_module: The module of app classes held in the state.
        monkeypatch: The pytest monkeypatch fixture.
    """
    state_manager_redis._oplock_enabled = False
    module = app_classes_module

    token = BaseStateToken(ident=str(uuid.uuid4()), cls=RedisAppObjectState)
    async with state_manager_redis.modify_state(token) as state:
        state._value = module.Color.BLUE

    # The deploy: the stored enum member no longer exists.
    monkeypatch.setattr(
        module, "Color", enum.Enum("Color", {"RED": "red"}, module=module.__name__)
    )

    fresh_state = await state_manager_redis.get_state(token)
    assert isinstance(fresh_state, RedisAppObjectState)
    assert fresh_state._value is None


async def test_modify_oplock(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    event_log: list[dict[str, Any]],
    event_log_on_update: asyncio.Event,
):
    """Test modifying state with StateManagerRedis with optimistic locking.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
        event_log: The redis event log.
        event_log_on_update: The event for new event records being added to the redis event log.
    """
    token = str(uuid.uuid4())

    state_manager_redis._debug_enabled = True
    state_manager_redis._oplock_enabled = True

    state_manager_2 = await other_state_manager()

    state_manager_2._debug_enabled = True
    state_manager_2._oplock_enabled = True

    # Initial modify should set count to 1
    async with state_manager_redis.modify_state(
        BaseStateToken(ident=token, cls=root_state),
    ) as new_state:
        new_state.count = 1

    # Initial state manager should be holding a lease
    lease_task_1 = state_manager_redis._local_leases.get(token)
    assert lease_task_1 is not None
    assert not lease_task_1.done()

    # The state should not be locked
    state_lock_1 = state_manager_redis._cached_states_locks.get(token)
    assert state_lock_1 is not None
    assert not state_lock_1.lock.locked()

    lock_events_before = await _wait_for_keyspace_events(
        event_log, event_log_on_update, b"lock", b"set", 1
    )
    assert lock_events_before == 1

    # The second modify should NOT trigger another redis lock
    async with state_manager_redis.modify_state(
        BaseStateToken(ident=token, cls=root_state),
    ) as new_state:
        new_state.count = 2
        assert state_lock_1.lock.locked()

    lock_events_after = _count_keyspace_events(event_log, b"lock", b"set")

    assert lock_events_before == lock_events_after

    # Contend the lock from another state manager
    async with state_manager_2.modify_state(
        BaseStateToken(ident=token, cls=root_state),
    ) as new_state:
        new_state.count = 3
        state_lock_2 = state_manager_2._cached_states_locks.get(token)
        assert state_lock_2 is not None
        assert state_lock_2.lock.locked()

    # The second manager should be holding the lease now
    lease_task_2 = state_manager_2._local_leases.get(token)
    assert lease_task_2 is not None
    assert not lease_task_2.done()
    assert not state_lock_2.lock.locked()

    # Lease task 1 should be cancelled by the time we have modified the state
    assert lease_task_1.done()
    assert lease_task_1.cancelled()
    assert token not in state_manager_redis._local_leases
    assert token not in state_manager_redis._cached_states
    assert token not in state_manager_redis._cached_states_locks

    # There should have been another redis lock taken.
    lock_events_after_2 = await _wait_for_keyspace_events(
        event_log, event_log_on_update, b"lock", b"set", lock_events_after + 1
    )
    assert lock_events_after_2 == lock_events_after + 1

    # And there should have been a lock release.
    unlock_events = await _wait_for_keyspace_events(
        event_log, event_log_on_update, b"lock", b"del", 1
    )
    assert unlock_events == 1

    # And a single token set.
    state_key_suffix = root_state.get_full_name().encode()
    token_set_events = await _wait_for_keyspace_events(
        event_log, event_log_on_update, state_key_suffix, b"set", 1
    )
    assert token_set_events == 1

    # Now close the contender to release its lease.
    await state_manager_2.close()
    assert token not in state_manager_2._cached_states_locks

    # Both locks should have been released.
    unlock_events = await _wait_for_keyspace_events(
        event_log, event_log_on_update, b"lock", b"del", 2
    )
    assert unlock_events == 2

    # And both tokens should have been set.
    token_set_events = await _wait_for_keyspace_events(
        event_log, event_log_on_update, state_key_suffix, b"set", 2
    )
    assert token_set_events == 2


async def test_oplock_prunes_idle_state_locks(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
):
    """Each lease expiry flushes its state and discards the idle local lock.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
    """
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = 1
    await _subscribed(state_manager_redis)

    for index in range(1, 21):
        token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
        async with state_manager_redis.modify_state(token) as state:
            state.count = index
            lease_task = state_manager_redis._local_leases[token.lock_key]
            assert token.lock_key in state_manager_redis._cached_states_locks
        await lease_task

        persisted_state = await state_manager_redis.get_state(token)
        assert isinstance(persisted_state, root_state)
        assert persisted_state.count == index

    assert state_manager_redis._local_leases == {}
    assert state_manager_redis._cached_states == {}
    assert state_manager_redis._cached_states_locks == {}


@pytest.mark.asyncio
async def test_cached_state_lock_stays_registered_while_used():
    """Keep a lock registered through a cancelled waiter and a release, until its last user exits."""
    manager = StateManagerRedis(redis=mock_redis())
    lock_key = "queued-users"
    state_lock = _CachedStateLock(manager, lock_key)
    manager._cached_states_locks[lock_key] = state_lock
    holder_entered = asyncio.Event()
    release_holder = asyncio.Event()
    entered: list[str] = []
    registered_after_release: dict[str, _CachedStateLock] = {}

    async def use(name: str) -> None:
        async with state_lock:
            entered.append(name)
            if name == "holder":
                holder_entered.set()
                await release_holder.wait()
        if name == "holder":
            # The release woke the queued user, which has not taken the lock yet.
            registered_after_release.update(manager._cached_states_locks)

    holder = asyncio.create_task(use("holder"))
    await holder_entered.wait()
    cancelled = asyncio.create_task(use("cancelled"))
    queued = asyncio.create_task(use("queued"))
    await asyncio.sleep(0)
    assert state_lock.users == 3

    cancelled.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cancelled
    assert state_lock.users == 2

    release_holder.set()
    await holder
    assert registered_after_release == {lock_key: state_lock}

    await queued
    assert entered == ["holder", "queued"]
    assert manager._cached_states_locks == {}
    await manager.close()


async def test_oplock_contention_queue(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    event_log: list[dict[str, Any]],
):
    """Test the oplock contention queue.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
        event_log: The redis event log.
    """
    token = str(uuid.uuid4())

    state_manager_redis._debug_enabled = True
    state_manager_redis._oplock_enabled = True

    state_manager_2 = await other_state_manager()

    state_manager_2._debug_enabled = True
    state_manager_2._oplock_enabled = True

    modify_started = asyncio.Event()
    modify_2_started = asyncio.Event()
    modify_1_continue = asyncio.Event()
    modify_2_continue = asyncio.Event()

    async def modify_1():
        async with state_manager_redis.modify_state(
            BaseStateToken(ident=token, cls=root_state),
        ) as new_state:
            assert isinstance(new_state, root_state)
            new_state.count += 1
            modify_started.set()
            await modify_1_continue.wait()

    async def modify_2():
        await modify_started.wait()
        modify_2_started.set()
        async with state_manager_2.modify_state(
            BaseStateToken(ident=token, cls=root_state),
        ) as new_state:
            assert isinstance(new_state, root_state)
            new_state.count += 1
            await modify_2_continue.wait()

    async def modify_3():
        await modify_started.wait()
        modify_2_started.set()
        async with state_manager_2.modify_state(
            BaseStateToken(ident=token, cls=root_state),
        ) as new_state:
            assert isinstance(new_state, root_state)
            new_state.count += 1
            await modify_2_continue.wait()

    task_1 = asyncio.create_task(modify_1())
    task_2 = asyncio.create_task(modify_2())
    task_3 = asyncio.create_task(modify_3())

    await modify_2_started.wait()

    # Let modify 1 complete
    modify_1_continue.set()

    # Let modify 2 complete
    modify_2_continue.set()

    await task_1
    await task_2
    await task_3

    interim_state = await state_manager_redis.get_state(
        BaseStateToken(ident=token, cls=root_state)
    )
    assert isinstance(interim_state, root_state)
    assert interim_state.count == 1

    await state_manager_2.close()

    final_state = await state_manager_redis.get_state(
        BaseStateToken(ident=token, cls=root_state)
    )
    assert isinstance(final_state, root_state)
    assert final_state.count == 3

    # There should only be two lock acquisitions
    lock_events = len([
        ev
        for ev in event_log
        if ev["channel"].endswith(b"lock") and ev["data"] == b"set"
    ])
    assert lock_events == 2


async def test_oplock_late_own_waiter_keeps_lease(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    event_log: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
):
    """A waiter that queues behind its own instance's lease does not break it.

    Its first lock attempt can return only after another modification of its
    instance took the lock and a lease, as when it waits for a new connection.
    Registering then announces its instance as a contender to that instance.

    Args:
        state_manager_redis: Reads the state as another instance would.
        other_state_manager: Creates the instance that modifies the state.
        root_state: The root state class.
        event_log: The redis event log.
        monkeypatch: Hooks the contention handler of the modifying instance.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    contention_handled = asyncio.Event()
    handle_lock_contention = StateManagerRedis._handle_lock_contention

    async def handle_and_signal(
        manager: StateManagerRedis, message: RedisPubSubMessage
    ) -> None:
        await handle_lock_contention(manager, message)
        if message["data"] == b"sadd":
            contention_handled.set()

    # Before the manager subscribes, which binds its handlers.
    monkeypatch.setattr(StateManagerRedis, "_handle_lock_contention", handle_and_signal)
    state_manager = await other_state_manager()
    state_manager._oplock_enabled = True

    first_done = asyncio.Event()
    try_get_lock = state_manager._try_get_lock
    late_attempts = 0

    async def late_try_get_lock(lock_key: bytes, lock_id: bytes) -> bool | None:
        nonlocal late_attempts
        if asyncio.current_task() is late_task:
            late_attempts += 1
            if late_attempts == 1:
                await first_done.wait()
            elif late_attempts == 2:
                # Registered as a contender: let the instance see it first.
                await contention_handled.wait()
        return await try_get_lock(lock_key, lock_id)

    monkeypatch.setattr(state_manager, "_try_get_lock", late_try_get_lock)

    async def modify(done: asyncio.Event | None = None):
        async with state_manager.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1
        if done is not None:
            done.set()

    late_task = asyncio.create_task(modify())
    await modify(first_done)
    await late_task

    interim_state = await state_manager_redis.get_state(token)
    assert isinstance(interim_state, root_state)
    assert interim_state.count == 0
    assert late_attempts == 2

    await state_manager.close()

    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 2
    assert _count_keyspace_events(event_log, b"_lock", b"set") == 1


async def test_oplock_contention_no_lease(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    event_log: list[dict[str, Any]],
    event_log_on_update: asyncio.Event,
):
    """Test the oplock contention queue, when no waiters can share.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
        event_log: The redis event log.
        event_log_on_update: The event set when the event log grows.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)

    state_manager_redis._debug_enabled = True
    state_manager_redis._oplock_enabled = True

    state_manager_2 = await other_state_manager()

    state_manager_2._debug_enabled = True
    state_manager_2._oplock_enabled = True

    state_manager_3 = await other_state_manager()
    state_manager_3._debug_enabled = True
    state_manager_3._oplock_enabled = True

    leased_contenders: list[StateManagerRedis] = []

    async def modify_contender(manager: StateManagerRedis) -> None:
        async with manager.modify_state(token) as state:
            assert isinstance(state, root_state)
            if token.lock_key in manager._local_leases:
                leased_contenders.append(manager)
            state.count += 1

    async with (
        asyncio.TaskGroup() as contenders,
        state_manager_redis.modify_state(token) as state,
    ):
        assert isinstance(state, root_state)
        assert token.lock_key in state_manager_redis._local_leases
        state.count += 1
        contenders.create_task(modify_contender(state_manager_2))
        contenders.create_task(modify_contender(state_manager_3))
        assert (
            await _wait_for_keyspace_events(
                event_log, event_log_on_update, b"_lock_waiters", b"sadd", 2
            )
            == 2
        )

    # The first contender makes a single update while the other is waiting.
    assert len(leased_contenders) == 1
    assert await leased_contenders[0]._get_local_lease(token.lock_key) is not None

    await state_manager_2.close()
    await state_manager_3.close()

    final_state = await state_manager_2.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 3

    # There should be three lock acquisitions
    lock_events = len([
        ev
        for ev in event_log
        if ev["channel"].endswith(b"lock") and ev["data"] == b"set"
    ])
    assert lock_events == 3


@pytest.mark.parametrize("racer_delay", [None, 0, 0.1])
@pytest.mark.asyncio
async def test_oplock_contention_racers(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    racer_delay: float | None,
):
    """Test the oplock contention queue with racers.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
        racer_delay: The delay before the second racer starts.
    """
    token = str(uuid.uuid4())

    state_manager_redis._debug_enabled = True
    state_manager_redis._oplock_enabled = True

    state_manager_2 = await other_state_manager()
    state_manager_2._debug_enabled = True
    state_manager_2._oplock_enabled = True
    lease_1 = None
    lease_2 = None

    async def modify_1():
        nonlocal lease_1
        async with state_manager_redis.modify_state(
            BaseStateToken(ident=token, cls=root_state),
        ) as new_state:
            lease_1 = await state_manager_redis._get_local_lease(token)
            assert isinstance(new_state, root_state)
            new_state.count += 1

    async def modify_2():
        if racer_delay is not None:
            await asyncio.sleep(racer_delay)
        nonlocal lease_2
        async with state_manager_2.modify_state(
            BaseStateToken(ident=token, cls=root_state),
        ) as new_state:
            lease_2 = await state_manager_2._get_local_lease(token)
            assert isinstance(new_state, root_state)
            new_state.count += 1

    await asyncio.gather(
        modify_1(),
        modify_2(),
    )

    if lease_1 is not None and lease_2 is not None:
        # A broken lease is only cancelled() once its final flush completes.
        await asyncio.wait({lease_1, lease_2}, return_when=asyncio.FIRST_COMPLETED)

    if lease_1 is None or lease_1.cancelled():
        assert lease_2 is not None
        assert not lease_2.cancelled()
    elif lease_2 is None or lease_2.cancelled():
        assert lease_1 is not None
        assert not lease_1.cancelled()
    else:
        pytest.fail(
            "One lease should have been cancelled, other should still be active."
        )


@pytest.mark.asyncio
async def test_oplock_lease_waits_for_lock_updates_subscriber(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """Test that no lease is taken until redis confirms the lock updates subscription.

    A lease taken before the subscriber listens could miss the contention
    notification that breaks it, stalling other instances for the full hold time.
    Events before the confirmation must not wait for it either, since a
    subscriber that never confirms would then stall every event.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: The pytest monkeypatch fixture.
    """
    state_token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    redis = state_manager_redis.redis
    pubsub = redis.pubsub
    confirm = asyncio.Event()

    @contextlib.asynccontextmanager
    async def delayed_confirmation_pubsub():
        async with pubsub() as ps:
            listen = ps.listen

            async def delayed_listen():
                await confirm.wait()
                async for message in listen():
                    yield message

            ps.listen = delayed_listen
            yield ps

    # Restart the subscriber with its subscription confirmation held back.
    if (lock_task := state_manager_redis._lock_task) is not None:
        lock_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await lock_task
    monkeypatch.setattr(redis, "pubsub", delayed_confirmation_pubsub)

    async def modify() -> int:
        async with state_manager_redis.modify_state(state_token) as new_state:
            assert isinstance(new_state, root_state)
            new_state.count += 1
            return new_state.count

    # Before the confirmation, an event updates without a lease instead of
    # waiting out the subscribe timeout (2s).
    assert await asyncio.wait_for(modify(), timeout=1) == 1
    assert not state_manager_redis._lock_updates_subscribed.is_set()
    assert await state_manager_redis._get_local_lease(state_token.lock_key) is None
    assert await redis.get(state_manager_redis._lock_key(state_token)) is None

    confirm.set()
    await state_manager_redis._ensure_lock_task_subscribed()
    assert await modify() == 2
    assert await state_manager_redis._get_local_lease(state_token.lock_key) is not None


@pytest.mark.asyncio
async def test_lock_task_runs_on_the_serving_loop():
    """Test that the lock task starts on the loop that uses the manager, not the one that built it.

    AppHarness builds the app on a thread whose loop pytest-playwright keeps
    running, then serves it from a backend thread with its own loop. A lock task
    started on the building loop is never replaced, so closing the manager on
    the serving loop fails.
    """
    state_manager = StateManagerRedis(redis=mock_redis())

    async def serve() -> None:
        state_manager._ensure_lock_task()
        assert state_manager._lock_task is not None
        assert state_manager._lock_task.get_loop() is asyncio.get_running_loop()
        await state_manager.close()

    await asyncio.to_thread(asyncio.run, serve())


@pytest.mark.asyncio
async def test_oplock_immediate_cancel(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    event_log: list[dict[str, Any]],
):
    """Test that immediate cancellation of the lease releases oplock.

    The lease may be cancelled before its task ever ran, which still has to
    flush the state and release the lock.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        event_log: The redis event log.
    """
    token = str(uuid.uuid4())
    state_token = BaseStateToken(ident=token, cls=root_state)

    state_manager_redis._debug_enabled = True
    state_manager_redis._oplock_enabled = True
    # The canceller below spins until a lease exists, so fail fast if the
    # subscription a lease requires is unavailable.
    await _subscribed(state_manager_redis)

    async def canceller() -> asyncio.Task:
        while (lease_task := state_manager_redis._local_leases.get(token)) is None:  # noqa: ASYNC110
            await asyncio.sleep(0)
        lease_task.cancel()
        return lease_task

    task = asyncio.create_task(canceller())

    async with state_manager_redis.modify_state(state_token) as new_state:
        assert isinstance(new_state, root_state)
        new_state.count += 1

    lease_task = await task
    await asyncio.wait({lease_task})
    await asyncio.gather(*state_manager_redis._lease_cleanups)

    assert await state_manager_redis._get_local_lease(token) is None
    assert token not in state_manager_redis._cached_states_locks
    assert (
        await state_manager_redis.redis.get(state_manager_redis._lock_key(state_token))
        is None
    )
    final_state = await state_manager_redis.get_state(state_token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 1


@pytest.mark.asyncio
async def test_oplock_fetch_substate(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    event_log: list[dict[str, Any]],
):
    """Test fetching substate with oplock enabled and partial state is cached.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        event_log: The redis event log.
    """
    token = str(uuid.uuid4())

    state_manager_redis._debug_enabled = True
    state_manager_redis._oplock_enabled = True

    async with state_manager_redis.modify_state(
        BaseStateToken(ident=token, cls=SubState1),
    ) as new_state:
        assert SubState1.get_name() in new_state.substates
        assert SubState2.get_name() not in new_state.substates

    async with state_manager_redis.modify_state(
        BaseStateToken(ident=token, cls=SubState2),
    ) as new_state:
        # Both substates should be fetched and cached.
        assert SubState1.get_name() in new_state.substates
        assert SubState2.get_name() in new_state.substates

    async with state_manager_redis.modify_state(
        BaseStateToken(ident=token, cls=SubState1),
    ) as new_state:
        # Both substates should be fetched and cached now.
        assert SubState1.get_name() in new_state.substates
        assert SubState2.get_name() in new_state.substates

    # Should have still only been one lock acquisition.
    lock_events = len([
        ev
        for ev in event_log
        if ev["channel"].endswith(b"lock") and ev["data"] == b"set"
    ])
    assert lock_events == 1


@pytest.fixture
def short_lock_expiration(
    state_manager_redis: StateManagerRedis,
):
    """Get a StateManagerRedis with a short lock expiration for testing.

    Args:
        state_manager_redis: The base StateManagerRedis.

    Yields:
        The lock expiration time in milliseconds.
    """
    lock_expiration = 4000 if os.environ.get("CI") else 300
    original_expiration = state_manager_redis.lock_expiration
    state_manager_redis.lock_expiration = lock_expiration
    yield lock_expiration
    state_manager_redis.lock_expiration = original_expiration


@pytest.mark.asyncio
async def test_oplock_hold_oplock_after_cancel(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    event_log: list[dict[str, Any]],
    event_log_on_update: asyncio.Event,
    short_lock_expiration: int,
):
    """Test that cancelling a modify does not release the oplock prematurely.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        event_log: The redis event log.
        event_log_on_update: The event log update event.
        short_lock_expiration: The lock expiration time in milliseconds.
    """
    token = str(uuid.uuid4())

    state_manager_redis._debug_enabled = True
    state_manager_redis._oplock_enabled = True

    modify_started = asyncio.Event()
    modify_continue = asyncio.Event()
    modify_ended = asyncio.Event()

    async def modify():
        async with state_manager_redis.modify_state(
            BaseStateToken(ident=token, cls=root_state),
        ) as new_state:
            modify_started.set()
            assert isinstance(new_state, root_state)
            new_state.count += 1
            await modify_continue.wait()
            modify_ended.set()

    task = asyncio.create_task(modify())

    await modify_started.wait()
    started = time.monotonic()
    await asyncio.sleep(short_lock_expiration / 1000 * 0.5)
    state_lock = state_manager_redis._cached_states_locks.get(token)
    assert state_lock is not None
    assert state_lock.lock.locked()
    lease_task = await state_manager_redis._get_local_lease(token)
    assert lease_task is not None
    assert not lease_task.done()
    lease_task.cancel()
    # post-cancel wait should get another full lock_expiration.
    await asyncio.sleep(short_lock_expiration / 1000 * 0.8)
    assert not lease_task.done()
    modify_continue.set()
    await modify_ended.wait()
    ended = time.monotonic()

    # We should have successfully held the lock for longer than the lock expiration
    assert (ended - started) * 1000 > short_lock_expiration

    await task
    with pytest.raises(asyncio.CancelledError):
        await lease_task

    # Modify the state again, this should get a new lock and lease
    async with state_manager_redis.modify_state(
        BaseStateToken(ident=token, cls=root_state),
    ) as new_state:
        assert isinstance(new_state, root_state)
        new_state.count += 1

    # There should have been two redis lock acquisitions.
    lock_events = await _wait_for_keyspace_events(
        event_log, event_log_on_update, b"lock", b"set", 2
    )
    assert lock_events == 2

    await state_manager_redis.close()

    # Both increments should be present.
    final_state = await state_manager_redis.get_state(
        BaseStateToken(ident=token, cls=root_state)
    )
    assert isinstance(final_state, root_state)
    assert final_state.count == 2


async def test_set_state_saves_tree_in_one_round_trip(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
):
    """Saving a state tree checks the lock and writes every touched state in one command.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
    """
    state_manager_redis._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    redis = state_manager_redis.redis
    real_eval = redis.eval
    evals: list[tuple[Any, ...]] = []

    def counting_eval(script, numkeys, *keys_and_args):
        evals.append(keys_and_args)
        return real_eval(script, numkeys, *keys_and_args)

    async with state_manager_redis.modify_state(token) as state:
        assert len(state.substates) == 2
        state.count = 1
        redis.eval = counting_eval  # pyright: ignore[reportAttributeAccessIssue]
        try:
            await state_manager_redis.set_state(
                token,
                state,
                lock_id=cast(
                    "bytes | None",
                    await redis.get(state_manager_redis._lock_key(token)),
                ),
            )
        finally:
            redis.eval = real_eval  # pyright: ignore[reportAttributeAccessIssue]

    # One command for a tree of three states, all of them touched by the load.
    assert len(evals) == 1
    assert str(token) in evals[0]
    saved = await state_manager_redis.get_state(token)
    assert isinstance(saved, root_state)
    assert saved.count == 1


async def test_reset_client_storage_writes_only_the_states_it_changes(
    state_manager_redis: StateManagerRedis,
):
    """Hydrating a token writes only the states whose browser storage vars it reset.

    A state holding its defaults stays untouched, so it is neither written again
    nor created for a token that never stored it.

    Args:
        state_manager_redis: The StateManagerRedis to test.
    """
    state_manager_redis._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=StorageRoot)
    redis = state_manager_redis.redis
    keys = [
        token._state_key(state_cls)
        for state_cls in (
            StorageRoot,
            CookieStorageState,
            LocalStorageState,
            SessionStorageState,
        )
    ]
    local_key = token._state_key(LocalStorageState)

    # A value the browser cleared since, which the next hydrate has to reset.
    async with state_manager_redis.modify_state(token) as root:
        (await root.get_state(LocalStorageState)).value = "dark"
    stored = dict(zip(keys, await redis.mget(keys), strict=True))
    assert [key for key, data in stored.items() if data] == [local_key]

    async with state_manager_redis.modify_state(token) as root:
        root._reset_client_storage()

    stored = dict(zip(keys, await redis.mget(keys), strict=True))
    assert [key for key, data in stored.items() if data] == [local_key]
    local_state = await state_manager_redis.get_state(
        BaseStateToken(ident=token.ident, cls=LocalStorageState), top_level=False
    )
    assert isinstance(local_state, LocalStorageState)
    assert local_state.value == ""


async def test_set_state_discards_writes_when_lock_changes_hands(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
):
    """A save whose lock expired or was re-acquired before the write is discarded.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
    """
    from reflex_base.utils.exceptions import LockExpiredError

    state_manager_redis._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)

    with pytest.raises(LockExpiredError):
        async with state_manager_redis.modify_state(token) as state:
            state.count = 5
            # Another worker takes over the lock before this save lands.
            await state_manager_redis.redis.set(lock_key, b"someone-else")
    saved = await state_manager_redis.get_state(token)
    assert isinstance(saved, root_state)
    assert saved.count == 0


@pytest.mark.asyncio
async def test_oplock_cancel_after_lock_acquired_releases_lock(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """Cancelling a modify between taking the lock and leasing it releases the lock.

    A superseded event is cancelled at whatever await it is in, and a lock left
    behind keeps every other event of the token waiting until it expires.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    await _subscribed(state_manager_redis)

    lock_acquired = asyncio.Event()

    async def block_after_acquiring(lock_key: bytes) -> int:
        lock_acquired.set()
        await asyncio.Event().wait()
        return 0

    monkeypatch.setattr(
        state_manager_redis, "_n_lock_contenders", block_after_acquiring
    )

    async def modify():
        async with state_manager_redis.modify_state(token):
            pass

    task = asyncio.create_task(modify())
    await lock_acquired.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert (
        await state_manager_redis.redis.get(state_manager_redis._lock_key(token))
        is None
    )


@pytest.mark.asyncio
async def test_cancel_while_acquiring_lock_releases_it(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A lock set in redis whose reply never reached the cancelled caller is released.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_set = asyncio.Event()
    redis_eval = cast("Callable[..., Awaitable[Any]]", state_manager_redis.redis.eval)

    async def acquire_then_hang(script: str, *args: Any) -> Any:
        result = await redis_eval(script, *args)
        if script == _ACQUIRE_LOCK_SCRIPT:
            lock_set.set()
            await asyncio.Event().wait()
        return result

    monkeypatch.setattr(state_manager_redis.redis, "eval", acquire_then_hang)

    async def modify():
        async with state_manager_redis.modify_state(token):
            pass

    task = asyncio.create_task(modify())
    await lock_set.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert (
        await state_manager_redis.redis.get(state_manager_redis._lock_key(token))
        is None
    )


_UNREACHABLE_ERRORS = [RedisConnectionError, RedisTimeoutError, ReadOnlyError]


def _count_srem(
    state_manager: StateManagerRedis, monkeypatch: pytest.MonkeyPatch
) -> list[Any]:
    """Record the SREM calls a manager makes.

    Args:
        state_manager: The StateManagerRedis to watch.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The list the arguments of each SREM call are appended to.
    """
    calls: list[Any] = []
    redis_srem = state_manager.redis.srem

    async def srem(*args: Any) -> Any:
        calls.append(args)
        return await redis_srem(*args)

    monkeypatch.setattr(state_manager.redis, "srem", srem)
    return calls


@pytest.mark.asyncio
@pytest.mark.parametrize("oplock_enabled", [False, True])
@pytest.mark.parametrize("error", _UNREACHABLE_ERRORS)
async def test_unreachable_redis_while_acquiring_lock_skips_release(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
    error: type[Exception],
    oplock_enabled: bool,
):
    """A lock acquire that fails to reach redis raises without a release.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
        error: The redis error the acquire fails with.
        oplock_enabled: Whether oplock is enabled.
    """
    state_manager_redis._oplock_enabled = oplock_enabled
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    redis_eval = state_manager_redis.redis.eval

    async def unreachable_eval(script: str, *args: Any) -> Any:
        if script == _ACQUIRE_LOCK_SCRIPT:
            msg = "redis is down"
            raise error(msg)
        if script == _RELEASE_LOCK_SCRIPT:
            msg = "release could not reach redis"
            raise error(msg)
        return await redis_eval(script, *args)

    monkeypatch.setattr(state_manager_redis.redis, "eval", unreachable_eval)
    release_lock = AsyncMock(wraps=state_manager_redis._release_lock)
    monkeypatch.setattr(state_manager_redis, "_release_lock", release_lock)
    notify_next_waiter = Mock(wraps=state_manager_redis._notify_next_waiter)
    monkeypatch.setattr(state_manager_redis, "_notify_next_waiter", notify_next_waiter)
    lock_key = state_manager_redis._lock_key(token)

    with pytest.raises(error, match="redis is down") as exc_info:
        async with state_manager_redis.modify_state(token):
            pass

    notify_next_waiter.assert_called_with(lock_key)
    release_lock.assert_not_called()
    assert exc_info.value.__context__ is None
    assert not state_manager_redis._unreachable_lock_ids


@pytest.mark.asyncio
@pytest.mark.parametrize("error", _UNREACHABLE_ERRORS)
async def test_unreachable_redis_while_waiting_for_lock_skips_cleanup(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
    error: type[Exception],
):
    """A contended waiter whose retried acquire fails skips the release and SREM.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
        error: The redis error the acquire fails with.
    """
    state_manager_redis._oplock_enabled = True
    await _subscribed(state_manager_redis)
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    await state_manager_redis.redis.set(lock_key, b"other-holder")
    redis_eval = state_manager_redis.redis.eval
    redis_down = False

    async def unreachable_acquire(script: str, *args: Any) -> Any:
        if redis_down and script == _ACQUIRE_LOCK_SCRIPT:
            msg = "redis is down"
            raise error(msg)
        return await redis_eval(script, *args)

    monkeypatch.setattr(state_manager_redis.redis, "eval", unreachable_acquire)
    release_lock = AsyncMock(wraps=state_manager_redis._release_lock)
    monkeypatch.setattr(state_manager_redis, "_release_lock", release_lock)
    srem_calls = _count_srem(state_manager_redis, monkeypatch)

    async def take_lock():
        async with state_manager_redis._lock(token):
            pass

    task = asyncio.create_task(take_lock())
    while not state_manager_redis._n_lock_waiters(lock_key):  # noqa: ASYNC110
        await asyncio.sleep(0)
    redis_down = True
    await state_manager_redis.redis.delete(lock_key)

    with pytest.raises(error, match="redis is down") as exc_info:
        await task

    release_lock.assert_not_called()
    assert srem_calls == []
    assert exc_info.value.__context__ is None
    assert not state_manager_redis._unreachable_lock_ids


@pytest.mark.asyncio
@pytest.mark.parametrize("failing_registration", [1, 2])
@pytest.mark.parametrize("error", _UNREACHABLE_ERRORS)
async def test_unreachable_redis_while_registering_waiter_skips_cleanup(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
    error: type[Exception],
    failing_registration: int,
):
    """A queued waiter whose contender registration fails skips the release and SREM.

    The second registration is the one a waiter makes when its wait times out.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
        error: The redis error the registration fails with.
        failing_registration: Which registration of the waiter fails.
    """
    state_manager_redis._oplock_enabled = True
    state_manager_redis.lock_expiration = 1000
    await _subscribed(state_manager_redis)
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    await state_manager_redis.redis.set(lock_key, b"other-holder")
    register_lock_contender = state_manager_redis._register_lock_contender
    registrations = 0

    async def unreachable_registration(key: bytes) -> None:
        nonlocal registrations
        registrations += 1
        if registrations == failing_registration:
            msg = "redis is down"
            raise error(msg)
        await register_lock_contender(key)

    monkeypatch.setattr(
        state_manager_redis, "_register_lock_contender", unreachable_registration
    )
    release_lock = AsyncMock(wraps=state_manager_redis._release_lock)
    monkeypatch.setattr(state_manager_redis, "_release_lock", release_lock)
    srem_calls = _count_srem(state_manager_redis, monkeypatch)

    with pytest.raises(error, match="redis is down"):
        async with state_manager_redis._lock(token):
            pass

    release_lock.assert_not_called()
    assert srem_calls == []
    assert not state_manager_redis._unreachable_lock_ids
    assert await state_manager_redis.redis.get(lock_key) == b"other-holder"


@pytest.mark.asyncio
async def test_unreachable_redis_after_acquiring_lock_releases_it(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A lock set before the waiter cleanup fails to reach redis is released.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    state_manager_redis._oplock_enabled = True
    await _subscribed(state_manager_redis)
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    await state_manager_redis.redis.set(lock_key, b"other-holder")

    async def unreachable_srem(*args: Any) -> Any:  # noqa: RUF029
        msg = "No connection available."
        raise RedisConnectionError(msg)

    monkeypatch.setattr(state_manager_redis.redis, "srem", unreachable_srem)

    async def take_lock():
        async with state_manager_redis._lock(token):
            pass

    task = asyncio.create_task(take_lock())
    while not state_manager_redis._n_lock_waiters(lock_key):  # noqa: ASYNC110
        await asyncio.sleep(0)
    await state_manager_redis.redis.delete(lock_key)

    with pytest.raises(RedisConnectionError, match="No connection available"):
        await task

    assert await state_manager_redis.redis.get(lock_key) is None


@pytest.mark.asyncio
async def test_lock_conflict_uses_one_redis_command(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A competing owner must be rejected in a single round trip.

    Args:
        state_manager_redis: The state manager under test.
        root_state: The root state class.
        monkeypatch: Fixture for counting calls to the Redis client.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    key = state_manager_redis._lock_key(token)
    redis = state_manager_redis.redis
    await redis.set(key, b"owner", px=state_manager_redis.lock_expiration)
    client = Mock(wraps=redis)
    monkeypatch.setattr(state_manager_redis, "redis", client)

    assert not await state_manager_redis._try_get_lock(key, b"contender")
    assert len(client.method_calls) == 1
    assert await redis.get(key) == b"owner"


@pytest.mark.asyncio
async def test_lock_set_with_lost_reply_is_acquired(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A lock whose acquisition reply got lost is acquired by the retry, not waited out.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    redis_eval = cast("Callable[..., Awaitable[Any]]", state_manager_redis.redis.eval)

    async def retried_acquire(script: str, *args: Any) -> Any:
        if script == _ACQUIRE_LOCK_SCRIPT:
            # This one reaches redis, but redis-py only sees the retry's reply.
            await redis_eval(script, *args)
        return await redis_eval(script, *args)

    monkeypatch.setattr(state_manager_redis.redis, "eval", retried_acquire)

    async def modify() -> bytes | str | None:
        async with state_manager_redis.modify_state(token):
            return await state_manager_redis.redis.get(
                state_manager_redis._lock_key(token)
            )

    assert await asyncio.wait_for(modify(), timeout=1) is not None


@pytest.mark.asyncio
async def test_cancel_while_releasing_lock_releases_it(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A release cut short by a cancellation still deletes the lock.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    releasing = asyncio.Event()
    # redis-py types EVAL replies as str; the lock release replies with bytes.
    redis_eval = cast("Callable[..., Awaitable[Any]]", state_manager_redis.redis.eval)

    async def first_release_hangs(script: str, *args: Any) -> Any:
        if script == _RELEASE_LOCK_SCRIPT and not releasing.is_set():
            releasing.set()
            await asyncio.Event().wait()
        return await redis_eval(script, *args)

    monkeypatch.setattr(state_manager_redis.redis, "eval", first_release_hangs)

    async def hold_lock():
        async with state_manager_redis._lock(token):
            pass

    task = asyncio.create_task(hold_lock())
    await releasing.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert (
        await state_manager_redis.redis.get(state_manager_redis._lock_key(token))
        is None
    )


@pytest.mark.asyncio
async def test_lock_release_after_expiration_keeps_the_next_owner(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
):
    """Releasing a lock that already expired must not delete its next owner's lock.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)

    async with state_manager_redis._lock(token):
        # The lock expires and another holder takes it.
        await state_manager_redis.redis.delete(lock_key)
        await state_manager_redis.redis.set(
            lock_key, b"next-owner", px=state_manager_redis.lock_expiration
        )

    assert await state_manager_redis.redis.get(lock_key) == b"next-owner"


@pytest.mark.asyncio
async def test_oplock_lease_keeps_its_lock_for_queued_uses(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
):
    """A lease keeps its lock while the uses queued ahead of its flush run.

    Each use stays within the lock expiration, but together they outlast it, so
    without renewal the flush would find the lock expired and drop their changes.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 2
    await _subscribed(state_manager_redis)

    async with state_manager_redis.modify_state(token):
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None

    async def use():
        async with state_manager_redis.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1
            await asyncio.sleep(short_lock_expiration * 0.6 / 1000)

    # Both queue up on the cached state before the lease breaks.
    await asyncio.gather(use(), use())
    await lease_task

    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 2


@pytest.mark.asyncio
async def test_oplock_lease_renews_its_lock_when_the_cached_state_changes_hands(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
):
    """A lease renews its lock for the next use as soon as that use starts.

    The renewal for the first use lets the lock expire with that use's
    deadline, and the next periodic renewal would only come after it.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    # The flush starts at a tenth of the expiration and renews every third,
    # so no periodic renewal falls between the handoff and the first deadline.
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    await _subscribed(state_manager_redis)

    async with state_manager_redis.modify_state(token):
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None

    async def use(seconds: float):
        async with state_manager_redis.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1
            await asyncio.sleep(seconds)

    await asyncio.gather(
        use(short_lock_expiration * 0.9 / 1000), use(short_lock_expiration * 0.6 / 1000)
    )
    await lease_task

    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 2


def _lost_change_logs(
    caplog: pytest.LogCaptureFixture,
) -> list[tuple[str, str, str, type[BaseException] | None]]:
    """Get the logs of the changes leases could not store.

    Args:
        caplog: Pytest log capture fixture.

    Returns:
        The level, loss, lock ID and traceback's exception type of each.
    """
    return [
        (
            record.levelname,
            vars(record)["loss"],
            vars(record)["lock_id"],
            record.exc_info[0] if record.exc_info else None,
        )
        for record in caplog.records
        if record.getMessage() == LEASE_CHANGES_LOST_MESSAGE
    ]


def _lost_change_timings(caplog: pytest.LogCaptureFixture) -> list[tuple[float, float]]:
    """Get the timings logged with the changes leases could not store.

    Args:
        caplog: Pytest log capture fixture.

    Returns:
        The lease's age and how far past its lock deadline the loss was found,
        in seconds, of each.
    """
    return [
        (vars(record)["lease_age"], vars(record)["deadline_overshoot"])
        for record in caplog.records
        if record.getMessage() == LEASE_CHANGES_LOST_MESSAGE
    ]


async def _lock_id(
    state_manager_redis: StateManagerRedis, token: BaseStateToken
) -> str:
    """Get the ID of the lock held for a token.

    Args:
        state_manager_redis: The StateManagerRedis holding it.
        token: The token.

    Returns:
        The lock ID.
    """
    lock_id = await state_manager_redis.redis.get(state_manager_redis._lock_key(token))
    assert isinstance(lock_id, bytes)
    return lock_id.decode()


@pytest.mark.asyncio
async def test_oplock_lease_lets_a_use_past_the_lock_expiration_expire(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    caplog: pytest.LogCaptureFixture,
):
    """A use of the cached state longer than the lock expiration loses the lock.

    Its lease ends in LockExpiredError without writing, as a handler holding
    the lock itself would, and logs the loss as an error.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        caplog: Pytest log capture fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 2
    await _subscribed(state_manager_redis)

    async with state_manager_redis.modify_state(token) as state:
        assert isinstance(state, root_state)
        state.count += 1
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None
        lock_id = await _lock_id(state_manager_redis, token)
        await asyncio.sleep(short_lock_expiration * 1.25 / 1000)

    with pytest.raises(LockExpiredError):
        await lease_task
    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 0
    assert _lost_change_logs(caplog) == [("ERROR", "use_overran", lock_id, None)]


@pytest.mark.asyncio
async def test_oplock_lease_renewal_leaves_another_holders_lock_alone(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
):
    """A lease whose lock another holder took never extends that holder's lock.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 2
    await _subscribed(state_manager_redis)

    async with state_manager_redis.modify_state(token):
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None

    async with state_manager_redis.modify_state(token):
        # The lease's lock expires and another holder takes it, for less time
        # than this use keeps the cached state past the lease break.
        await state_manager_redis.redis.delete(lock_key)
        await state_manager_redis.redis.set(
            lock_key, b"other", px=short_lock_expiration * 6 // 10
        )
        await asyncio.sleep(short_lock_expiration * 0.9 / 1000)
        assert await state_manager_redis.redis.get(lock_key) is None

    with pytest.raises(LockExpiredError):
        await lease_task


@pytest.mark.asyncio
async def test_oplock_lease_reports_a_failed_renewal(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
):
    """A lock renewal that fails on anything but a redis error ends the lease with it.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 2
    await _subscribed(state_manager_redis)

    async with state_manager_redis.modify_state(token):
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None

    class RenewalError(Exception):
        """Raised by the failing renewal."""

    async def failing_renewal(lock_key: bytes, lock_id: bytes, px: int) -> bool:  # noqa: RUF029
        raise RenewalError

    monkeypatch.setattr(state_manager_redis, "_extend_lock", failing_renewal)
    # In use past the lease break, so the flush renews the lock while it waits.
    async with state_manager_redis.modify_state(token):
        await asyncio.sleep(short_lock_expiration * 0.75 / 1000)
    with pytest.raises(RenewalError):
        await lease_task


@pytest.mark.parametrize(
    ("failing", "lost"),
    [
        pytest.param("set_state", True, id="set_state"),
        pytest.param("_release_lock", False, id="release_lock"),
    ],
)
@pytest.mark.asyncio
async def test_oplock_lease_reports_its_failure_once(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failing: str,
    lost: bool,
):
    """A failed lease is reported once, not again when its unawaited task is collected.

    The flush logs the loss of its changes; a failure after it, releasing the
    lock, must still be reported to the event loop.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
        failing: The state manager method that fails.
        lost: Whether the failure loses the changes of the lease.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    await _subscribed(state_manager_redis)

    class LeaseError(Exception):
        """Raised by the failing method."""

    async def fail(*args: Any, **kwargs: Any) -> None:  # noqa: RUF029
        raise LeaseError

    monkeypatch.setattr(state_manager_redis, failing, fail)
    loop = asyncio.get_running_loop()
    # Only the types: holding a reported error would keep its task alive.
    reported: list[type[BaseException] | None] = []

    def record(_loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        reported.append(type(error) if (error := context.get("exception")) else None)

    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(record)
    try:
        async with state_manager_redis.modify_state(token):
            lease_task = await state_manager_redis._get_local_lease(token.lock_key)
            assert lease_task is not None
        await asyncio.wait({lease_task})
        del lease_task
        gc.collect()
    finally:
        loop.set_exception_handler(previous_handler)

    assert reported == ([] if lost else [LeaseError])
    errors = [
        (
            record.getMessage(),
            vars(record).get("loss"),
            record.exc_info and record.exc_info[0],
        )
        for record in caplog.records
        if record.levelno >= logging.ERROR
    ]
    assert errors == (
        [(LEASE_CHANGES_LOST_MESSAGE, "unexpected", LeaseError)] if lost else []
    )
    assert token.lock_key not in state_manager_redis._cached_states_locks


@pytest.mark.parametrize("failing", ["set_state", "_extend_lock"])
@pytest.mark.asyncio
async def test_oplock_lease_retries_its_write_back_after_a_redis_error(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failing: str,
):
    """A write-back or lock renewal failing on a redis error is retried.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
        failing: The state manager method that fails once.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    await _subscribed(state_manager_redis)
    monkeypatch.setattr(redis_manager, "_LEASE_RETRY_BACKOFF", ConstantBackoff(0.01))
    method = getattr(state_manager_redis, failing)
    calls = 0

    async def fail_once(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            msg = "failover"
            raise RedisConnectionError(msg)
        return await method(*args, **kwargs)

    async with state_manager_redis.modify_state(token):
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None
    monkeypatch.setattr(state_manager_redis, failing, fail_once)
    # In use past the lease break, so the flush renews the lock while it waits.
    async with state_manager_redis.modify_state(token) as state:
        assert isinstance(state, root_state)
        state.count += 1
        await asyncio.sleep(short_lock_expiration * 0.3 / 1000)
    await lease_task

    assert calls >= 2
    monkeypatch.undo()
    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 1
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
    assert not await _resync_pending(state_manager_redis, token)


@pytest.mark.parametrize(
    ("error", "reply", "level", "loss", "traceback"),
    [
        pytest.param(
            RedisConnectionError,
            "failing",
            "WARNING",
            "redis_unreachable",
            None,
            id="outage",
        ),
        pytest.param(
            ResponseError,
            "BUSY Redis is busy running a script. You can only call SCRIPT KILL "
            "or SHUTDOWN NOSCRIPT.",
            "WARNING",
            "redis_unreachable",
            None,
            id="busy",
        ),
        pytest.param(
            ClusterDownError,
            "The cluster is down",
            "WARNING",
            "redis_unreachable",
            None,
            id="clusterdown",
        ),
        pytest.param(
            AuthenticationError,
            "failing",
            "ERROR",
            "unexpected",
            AuthenticationError,
            id="auth",
        ),
        pytest.param(
            ResponseError,
            "WRONGTYPE Operation against a key holding the wrong kind of value",
            "ERROR",
            "unexpected",
            ResponseError,
            id="wrongtype",
        ),
        pytest.param(
            ResponseError,
            "BUSYKEY Target key name already exists.",
            "ERROR",
            "unexpected",
            ResponseError,
            id="busykey",
        ),
    ],
)
@pytest.mark.asyncio
async def test_oplock_lease_gives_up_its_write_back_after_one_lock_expiration(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: type[RedisError],
    reply: str,
    level: str,
    loss: str,
    traceback: type[RedisError] | None,
):
    """A write-back failing for one lock expiration logs the loss once.

    The log message stays the same for every token and cause, so that error
    trackers group the losses. An outage, or a reply of a redis that cannot
    serve for a while, is a warning without a traceback, as the client resyncs;
    any other redis error is an error with its traceback.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
        error: The redis error every write and renewal fails with.
        reply: The error's message.
        level: The level of the log.
        loss: The loss logged.
        traceback: The exception type of the logged traceback, if any.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    await _subscribed(state_manager_redis)
    monkeypatch.setattr(
        redis_manager,
        "_LEASE_RETRY_BACKOFF",
        ConstantBackoff(short_lock_expiration / 10_000),
    )
    writes = 0

    async def failing(*args: Any, **kwargs: Any) -> None:  # noqa: RUF029
        raise error(reply)

    async def failing_write(*args: Any, **kwargs: Any) -> None:
        nonlocal writes
        writes += 1
        await failing()

    loop = asyncio.get_running_loop()
    reported: list[str] = []

    def record(_loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        reported.append(context["message"])

    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(record)
    try:
        async with state_manager_redis.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1
            lease_task = await state_manager_redis._get_local_lease(token.lock_key)
            assert lease_task is not None
            leased_at = time.monotonic()
            lock_id = await _lock_id(state_manager_redis, token)
            monkeypatch.setattr(state_manager_redis, "set_state", failing_write)
            monkeypatch.setattr(state_manager_redis, "_extend_lock", failing)
        with pytest.raises(error):
            await lease_task
        given_up_after = time.monotonic() - leased_at
    finally:
        loop.set_exception_handler(previous_handler)

    assert writes > 1
    # The write-back starts when the hold time ends.
    assert (
        given_up_after
        < (state_manager_redis.oplock_hold_time_ms + short_lock_expiration) / 1000
    )
    assert reported == []
    logs = [
        (
            record.getMessage(),
            vars(record).get("token"),
            vars(record).get("cause"),
        )
        for record in caplog.records
        if record.levelno >= logging.WARNING
    ]
    assert logs == [
        (LEASE_CHANGES_LOST_MESSAGE, str(token), f"{error.__name__}: {reply}")
    ]
    assert _lost_change_logs(caplog) == [(level, loss, lock_id, traceback)]
    assert await _resync_pending(state_manager_redis, token)
    monkeypatch.undo()
    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 0


def _stall_event_loop(seconds: float) -> None:
    """Block the event loop, as a garbage collection or interpreter pause would.

    Args:
        seconds: How long to block it.
    """
    time.sleep(seconds)


async def _stored_count(
    state_manager_redis: StateManagerRedis, token: BaseStateToken
) -> int:
    """Get the count stored for a token, without a lease.

    Args:
        state_manager_redis: The StateManagerRedis to read with.
        token: The token.

    Returns:
        The stored count.
    """
    state = await state_manager_redis.get_state(token)
    assert isinstance(state, RedisTestState)
    return state.count


async def _increment_in_a_lease(
    state_manager_redis: StateManagerRedis, token: BaseStateToken
) -> asyncio.Task:
    """Increment a token's count in a lease.

    Args:
        state_manager_redis: The StateManagerRedis to modify the state with.
        token: The token.

    Returns:
        The task of the lease.
    """
    async with state_manager_redis.modify_state(token) as state:
        assert isinstance(state, RedisTestState)
        state.count += 1
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
    assert lease_task is not None
    return lease_task


@pytest.mark.parametrize(
    "reader", [pytest.param(False, id="alone"), pytest.param(True, id="reader")]
)
@pytest.mark.asyncio
async def test_oplock_lease_keeps_its_change_when_a_stall_lapses_its_lock(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    reader: bool,
):
    """A lease whose lock lapsed in a stall of the process takes it again to write back.

    Nobody wrote the state since the lease read it, so its change is kept. An
    instance that took the lapsed lock meanwhile and released it without
    writing does not count as a writer.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Factory for managers of other app instances.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
        reader: Whether another instance reads the state while the lock lapsed.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    other = await other_state_manager()
    other._oplock_enabled = False
    await _subscribed(state_manager_redis)

    # The first lease stores the state, which the second reads with its writer.
    await (await _increment_in_a_lease(state_manager_redis, token))
    lease_task = await _increment_in_a_lease(state_manager_redis, token)
    _stall_event_loop(short_lock_expiration * 1.5 / 1000)

    if reader:
        set_state = state_manager_redis.set_state

        async def set_state_after_a_read(*args: Any, **kwargs: Any) -> None:
            async with other.modify_state(token) as other_state:
                assert isinstance(other_state, root_state)
                assert other_state.count == 1
            await set_state(*args, **kwargs)

        monkeypatch.setattr(state_manager_redis, "set_state", set_state_after_a_read)
    await lease_task
    monkeypatch.undo()

    assert await _stored_count(state_manager_redis, token) == 2
    assert _lost_change_logs(caplog) == []
    assert not await _resync_pending(state_manager_redis, token)


@pytest.mark.asyncio
async def test_oplock_lease_keeps_its_change_when_its_write_back_lands_after_its_lock_lapsed(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """A write-back sent before its lock's deadline takes the lock again if it lands after it.

    The attempt cannot take the lock again, as the deadline had not passed
    when it was sent, but a stall of the connection or the process holds it
    up until the lock lapsed. Nobody wrote the state since the lease read it,
    so the lease sends it again, taking the lock.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    await _subscribed(state_manager_redis)
    set_state = state_manager_redis.set_state
    held_up: list[bytes | None] = []

    async def held_up_until_the_lock_lapsed(*args: Any, **kwargs: Any) -> None:
        if not held_up:
            held_up.append(kwargs["last_writer"])
            _stall_event_loop(short_lock_expiration * 1.5 / 1000)
        await set_state(*args, **kwargs)

    # The first lease stores the state, which the second reads with its writer.
    await (await _increment_in_a_lease(state_manager_redis, token))
    lease_task = await _increment_in_a_lease(state_manager_redis, token)
    monkeypatch.setattr(state_manager_redis, "set_state", held_up_until_the_lock_lapsed)
    await lease_task
    monkeypatch.undo()

    assert held_up == [None]
    assert await _stored_count(state_manager_redis, token) == 2
    assert _lost_change_logs(caplog) == []
    assert not await _resync_pending(state_manager_redis, token)


@pytest.mark.parametrize(
    "writer",
    [
        pytest.param("locked", id="locked write"),
        pytest.param("leased", id="lease holding the lock"),
        pytest.param("unlocked", id="unlocked write"),
    ],
)
@pytest.mark.asyncio
async def test_oplock_lease_loses_its_change_when_another_wrote_after_its_lock_lapsed(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    writer: str,
):
    """A lease does not take its lapsed lock again over another instance's write.

    The other instance wrote the state since the lease read it, or holds the
    lock, so the lease's change is lost and its client resyncs.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Factory for managers of other app instances.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
        writer: How the other instance writes.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    other = await other_state_manager()
    other._oplock_enabled = writer == "leased"
    other.lock_expiration = short_lock_expiration
    other.oplock_hold_time_ms = short_lock_expiration // 2
    await _subscribed(state_manager_redis)

    lease_task = await _increment_in_a_lease(state_manager_redis, token)
    lock_id = await _lock_id(state_manager_redis, token)
    stall = short_lock_expiration * 1.5 / 1000
    _stall_event_loop(stall)

    set_state = state_manager_redis.set_state

    async def set_state_after_another_write(*args: Any, **kwargs: Any) -> None:
        if writer == "unlocked":
            other_state = await other.get_state(token)
            assert isinstance(other_state, root_state)
            other_state.count = 10
            await other.set_state(token, other_state)
        else:
            async with other.modify_state(token) as other_state:
                assert isinstance(other_state, root_state)
                other_state.count = 10
        await set_state(*args, **kwargs)

    monkeypatch.setattr(state_manager_redis, "set_state", set_state_after_another_write)
    with pytest.raises(LockExpiredError):
        await lease_task
    monkeypatch.undo()
    if (other_lease := await other._get_local_lease(token.lock_key)) is not None:
        await other_lease

    assert await _stored_count(state_manager_redis, token) == 10
    # The stall lapsed the lock: expected, as the client resyncs.
    assert _lost_change_logs(caplog) == [("WARNING", "lock_lapsed", lock_id, None)]
    # The lease started before the stall, and its lock was found lost after it.
    [(lease_age, overshoot)] = _lost_change_timings(caplog)
    assert stall - short_lock_expiration / 1000 <= overshoot < stall <= lease_age
    assert await _resync_pending(state_manager_redis, token)


@pytest.mark.parametrize(
    "gone", [pytest.param("deleted", id="deleted"), pytest.param("taken", id="taken")]
)
@pytest.mark.asyncio
async def test_oplock_lease_loses_its_change_when_its_lock_is_gone_before_its_deadline(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    caplog: pytest.LogCaptureFixture,
    gone: str,
):
    """A lease does not take back a lock that was gone before it could expire.

    Redis lost it or another holder took it, though nobody wrote the state.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        caplog: Pytest log capture fixture.
        gone: How the lock is gone.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    await _subscribed(state_manager_redis)

    async with state_manager_redis.modify_state(token) as state:
        assert isinstance(state, root_state)
        state.count += 1
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None
        lock_id = await _lock_id(state_manager_redis, token)
        if gone == "deleted":
            await state_manager_redis.redis.delete(lock_key)
        else:
            await state_manager_redis.redis.set(
                lock_key, b"other", px=short_lock_expiration
            )
    with pytest.raises(LockExpiredError):
        await lease_task
    await state_manager_redis.redis.delete(lock_key)

    assert await _stored_count(state_manager_redis, token) == 0
    assert _lost_change_logs(caplog) == [("ERROR", "lock_lost_early", lock_id, None)]
    [(lease_age, overshoot)] = _lost_change_timings(caplog)
    assert overshoot < 0 < lease_age < short_lock_expiration / 1000
    assert await _resync_pending(state_manager_redis, token)


@pytest.mark.asyncio
async def test_oplock_lease_takes_its_lock_again_after_an_outage_outlasting_it(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """A write-back keeps retrying past its lock's expiration, then takes the lock again.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 2
    await _subscribed(state_manager_redis)
    monkeypatch.setattr(
        redis_manager,
        "_LEASE_RETRY_BACKOFF",
        ConstantBackoff(short_lock_expiration / 10_000),
    )

    lease_task = await _increment_in_a_lease(state_manager_redis, token)
    # Past the lock's expiration, and well before the write-back gives up.
    recovered_at = time.monotonic() + short_lock_expiration * 1.2 / 1000

    def through_outage(method: Callable[..., Awaitable[Any]]) -> Callable[..., Any]:
        async def call(*args: Any, **kwargs: Any) -> Any:
            if time.monotonic() < recovered_at:
                msg = "unreachable"
                raise RedisConnectionError(msg)
            return await method(*args, **kwargs)

        return call

    for name in ("set_state", "_extend_lock"):
        monkeypatch.setattr(
            state_manager_redis,
            name,
            through_outage(getattr(state_manager_redis, name)),
        )
    await lease_task
    monkeypatch.undo()

    assert await _stored_count(state_manager_redis, token) == 1
    assert _lost_change_logs(caplog) == []
    assert not await _resync_pending(state_manager_redis, token)


async def _resync_pending(
    state_manager_redis: StateManagerRedis, token: BaseStateToken
) -> bool:
    """Whether the next delta of a token sends its client the whole stored tree.

    Args:
        state_manager_redis: The StateManagerRedis that recorded the losses.
        token: The token.

    Returns:
        Whether the instance or redis records a lost change of the token.
    """
    await asyncio.gather(*state_manager_redis._loss_record_updates)
    return (
        token.lock_key in state_manager_redis._resync_after_loss
        or await state_manager_redis.redis.get(state_manager_redis._resync_key(token))
        is not None
    )


async def _run_resync_event(
    state_manager_redis: StateManagerRedis,
    token: BaseStateToken,
    deltas: list[dict[str, Any]],
    count: int | None = None,
    send: bool = True,
) -> None:
    """Run an event that may set the counts of the root and the child state of a resync tree.

    Args:
        state_manager_redis: The StateManagerRedis to run it on.
        token: The token of the tree.
        deltas: The deltas the client receives, in order.
        count: The count to set.
        send: Whether to send the client a delta.
    """
    async with state_manager_redis.modify_state(token) as root:
        assert isinstance(root, ResyncRoot)
        if count is not None:
            root.count = count
            child = await root.get_state(ResyncChild)
            child.child_count = count
        if send:
            deltas.append(await root._get_resolved_delta())
            root._clean()
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
    if lease_task is not None:
        await lease_task


async def _lose_a_change(
    state_manager_redis: StateManagerRedis,
    token: BaseStateToken,
    deltas: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Run an event that sets the counts of a resync tree to 1 and cannot store them.

    Args:
        state_manager_redis: The StateManagerRedis to run it on.
        token: The token of the tree.
        deltas: The deltas the client receives, in order.
        monkeypatch: Pytest monkeypatch fixture.
    """

    async def lock_expired(*args: Any, **kwargs: Any) -> None:  # noqa: RUF029
        raise LockExpiredError

    with monkeypatch.context() as patch:
        patch.setattr(state_manager_redis, "set_state", lock_expired)
        with pytest.raises(LockExpiredError):
            await _run_resync_event(state_manager_redis, token, deltas, count=1)


def _resync_deltas() -> list[dict[str, Any]]:
    """Get the deltas a client receives through a lost change and the resync after it.

    Returns:
        The deltas of the first event, the lost change, the resync and the
        event after it.
    """
    root_name = ResyncRoot.get_full_name()
    child_name = ResyncChild.get_full_name()
    return [
        {root_name: {"doubled_rx_state_": 0}},
        {
            root_name: {"count_rx_state_": 1, "doubled_rx_state_": 2},
            child_name: {"child_count_rx_state_": 1},
        },
        # The stored tree holds the defaults, which hydrating sends in full.
        ResyncRoot().dict(),
        {},
    ]


@pytest.mark.parametrize(
    "first_sends_delta",
    [pytest.param(True, id="delta"), pytest.param(False, id="background")],
)
@pytest.mark.parametrize(
    "oplock", [pytest.param(True, id="lease"), pytest.param(False, id="lock")]
)
@pytest.mark.asyncio
async def test_client_resyncs_to_the_stored_state_after_a_lost_change(
    state_manager_redis: StateManagerRedis,
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    oplock: bool,
    first_sends_delta: bool,
):
    """The first delta after a lost change sends the client the whole stored tree.

    The client was sent the lost change, so it gets every frontend var of every
    state, including an uncached computed var whose stored value is recorded as
    already sent. A modification that sends no delta, like the start of a
    background event, which releases its lock before the handler runs, leaves
    the resync to the next one.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        oplock: Whether the modifications run in leases.
        first_sends_delta: Whether the first modification after the loss sends
            a delta.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=ResyncChild)
    state_manager_redis._oplock_enabled = oplock
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    if oplock:
        await _subscribed(state_manager_redis)
    deltas: list[dict[str, Any]] = []

    await _run_resync_event(state_manager_redis, token, deltas)
    await _lose_a_change(state_manager_redis, token, deltas, monkeypatch)
    assert await _resync_pending(state_manager_redis, token)
    if not first_sends_delta:
        await _run_resync_event(state_manager_redis, token, deltas, send=False)
        assert await _resync_pending(state_manager_redis, token)
    await _run_resync_event(state_manager_redis, token, deltas)
    assert not await _resync_pending(state_manager_redis, token)
    await _run_resync_event(state_manager_redis, token, deltas)

    assert deltas == _resync_deltas()


@pytest.mark.parametrize(
    "oplock", [pytest.param(True, id="lease"), pytest.param(False, id="lock")]
)
@pytest.mark.asyncio
async def test_another_instance_resyncs_the_client_after_a_lost_change(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    oplock: bool,
):
    """The first delta after a lost change sends the whole stored tree, also from another instance.

    Another instance than the one that lost the change can run the client's
    next event: an upload, an API route, a shared state's update, or a
    background task that outlived a reconnect. Once one resynced the client,
    no instance resyncs it again.

    Args:
        state_manager_redis: The StateManagerRedis that loses the change.
        other_state_manager: Factory for the instance that resyncs the client.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        oplock: Whether the modifications run in leases.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=ResyncChild)
    other = await other_state_manager()
    for manager in (state_manager_redis, other):
        manager._oplock_enabled = oplock
        manager.lock_expiration = short_lock_expiration
        manager.oplock_hold_time_ms = short_lock_expiration // 10
    if oplock:
        await _subscribed(state_manager_redis)
    deltas: list[dict[str, Any]] = []

    await _run_resync_event(state_manager_redis, token, deltas)
    await _lose_a_change(state_manager_redis, token, deltas, monkeypatch)
    assert await _resync_pending(state_manager_redis, token)
    # Redis holds the record, so the instance does not keep one of its own.
    assert token.lock_key not in state_manager_redis._resync_after_loss
    await _run_resync_event(other, token, deltas)
    assert not await _resync_pending(other, token)
    await _run_resync_event(state_manager_redis, token, deltas)

    assert deltas == _resync_deltas()


@pytest.mark.parametrize(
    "oplock", [pytest.param(True, id="lease"), pytest.param(False, id="lock")]
)
@pytest.mark.asyncio
async def test_client_resyncs_after_a_lost_change_redis_could_not_record(
    state_manager_redis: StateManagerRedis,
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    oplock: bool,
):
    """The instance that lost a change resyncs the client when redis could not record the loss.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        oplock: Whether the modifications run in leases.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=ResyncChild)
    state_manager_redis._oplock_enabled = oplock
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    if oplock:
        await _subscribed(state_manager_redis)
    redis = state_manager_redis.redis
    resync_key = state_manager_redis._resync_key(token)
    set_key = redis.set

    async def set_unless_resync_record(name: Any, *args: Any, **kwargs: Any) -> Any:
        if name == resync_key:
            msg = "unreachable"
            raise RedisConnectionError(msg)
        return await set_key(name, *args, **kwargs)

    deltas: list[dict[str, Any]] = []
    await _run_resync_event(state_manager_redis, token, deltas)
    with monkeypatch.context() as patch:
        patch.setattr(redis, "set", set_unless_resync_record)
        await _lose_a_change(state_manager_redis, token, deltas, monkeypatch)
        await asyncio.gather(*state_manager_redis._loss_record_updates)
    assert await redis.get(resync_key) is None
    assert token.lock_key in state_manager_redis._resync_after_loss
    await _run_resync_event(state_manager_redis, token, deltas)
    assert not await _resync_pending(state_manager_redis, token)
    await _run_resync_event(state_manager_redis, token, deltas)

    assert deltas == _resync_deltas()


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param("lock", id="lock"),
        pytest.param("next_lease", id="next_lease"),
        pytest.param("same_lease", id="same_lease"),
    ],
)
@pytest.mark.asyncio
async def test_client_resyncs_after_its_resync_delta_failed(
    state_manager_redis: StateManagerRedis,
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
):
    """A resync whose delta fails to resolve stays pending, so the next delta sends the whole tree.

    The event processor cleans the tree also when its delta fails, as when a
    `get_delta` override raises for a moment, so a clean tree does not mean
    the client got it. The next delta resyncs the client, also from the same
    lease.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        mode: Whether the modifications run under their own locks, or in
            leases, the one after the failed delta in a lease of its own or in
            the lease of the failed one.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=ResyncChild)
    state_manager_redis._oplock_enabled = mode != "lock"
    # A same_lease lease lasts through the modification after the failed delta.
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // (
        2 if mode == "same_lease" else 10
    )
    if mode != "lock":
        await _subscribed(state_manager_redis)
    deltas: list[dict[str, Any]] = []
    await _run_resync_event(state_manager_redis, token, deltas)
    await _lose_a_change(state_manager_redis, token, deltas, monkeypatch)

    error = RuntimeError("get_delta failed")

    def failing_delta(state: ResyncChild) -> dict[str, Any]:
        raise error

    lease_task: asyncio.Task | None = None
    with monkeypatch.context() as patch:
        patch.setattr(ResyncChild, "get_delta", failing_delta)
        with pytest.raises(RuntimeError) as exc_info:
            async with state_manager_redis.modify_state(token) as root:
                lease_task = await state_manager_redis._get_local_lease(token.lock_key)
                try:
                    deltas.append(await root._get_resolved_delta())
                finally:
                    root._clean()
    assert exc_info.value is error
    assert (lease_task is None) == (mode == "lock")
    if mode == "same_lease":
        assert await state_manager_redis._get_local_lease(token.lock_key) is lease_task
    else:
        if lease_task is not None:
            await lease_task
        assert await _resync_pending(state_manager_redis, token)
    await _run_resync_event(state_manager_redis, token, deltas)
    assert not await _resync_pending(state_manager_redis, token)
    await _run_resync_event(state_manager_redis, token, deltas)

    assert deltas == _resync_deltas()


@pytest.mark.parametrize(
    "oplock", [pytest.param(True, id="lease"), pytest.param(False, id="lock")]
)
@pytest.mark.asyncio
async def test_resync_leaves_out_a_computed_var_that_raises(
    state_manager_redis: StateManagerRedis,
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    oplock: bool,
):
    """A computed var raising on every evaluation is left out of the resync, which then counts as sent.

    Otherwise the resync would stay pending, and every delta of the client fail
    on that var until the loss record expires. The error is logged once.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
        caplog: Pytest log capture fixture.
        oplock: Whether the modifications run in leases.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=ResyncServiceRoot)
    state_manager_redis._oplock_enabled = oplock
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    if oplock:
        await _subscribed(state_manager_redis)
    root_name = ResyncServiceRoot.get_full_name()
    resent = ResyncServiceRoot().dict()
    del resent[root_name]["status" + FIELD_MARKER]
    deltas: list[dict[str, Any]] = []

    async def run_event(count: int | None = None) -> None:
        async with state_manager_redis.modify_state(token) as root:
            assert isinstance(root, ResyncServiceRoot)
            if count is not None:
                root.count = count
            deltas.append(await root._get_resolved_delta())
            root._clean()
            lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        if lease_task is not None:
            await lease_task

    async def lock_expired(*args: Any, **kwargs: Any) -> None:  # noqa: RUF029
        raise LockExpiredError

    await run_event()
    with monkeypatch.context() as patch:
        patch.setattr(state_manager_redis, "set_state", lock_expired)
        with pytest.raises(LockExpiredError):
            await run_event(count=1)
    monkeypatch.setitem(_resync_service, "up", False)
    caplog.clear()
    await run_event()
    assert not await _resync_pending(state_manager_redis, token)
    await run_event()

    assert deltas == [
        {},
        {root_name: {"count" + FIELD_MARKER: 1, "status" + FIELD_MARKER: "up 1"}},
        resent,
        {},
    ]
    assert [
        (record.levelno, record.getMessage(), vars(record).get("errors"))
        for record in caplog.records
    ] == [
        (
            logging.ERROR,
            _RESEND_VAR_ERRORS_MESSAGE,
            ["ConnectionError: service down"],
        )
    ]


@pytest.mark.asyncio
async def test_oplock_lease_cancelled_while_flushing_keeps_its_lock_until_written(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
):
    """A lease cancelled during its flush keeps its lock until the write lands.

    Ending at the cancellation would release the lock under the write, which
    the fenced write then fails, losing the change.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 10
    await _subscribed(state_manager_redis)

    write_started = asyncio.Event()
    write_continue = asyncio.Event()
    set_state = state_manager_redis.set_state

    async def held_set_state(*args: Any, **kwargs: Any) -> None:
        write_started.set()
        await write_continue.wait()
        await set_state(*args, **kwargs)

    monkeypatch.setattr(state_manager_redis, "set_state", held_set_state)

    async with state_manager_redis.modify_state(token) as state:
        assert isinstance(state, root_state)
        state.count += 1
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None
    lock_id = await state_manager_redis.redis.get(lock_key)
    assert lock_id is not None

    await write_started.wait()
    lease_task.cancel()
    for _ in range(10):
        await asyncio.sleep(0)
    assert not lease_task.done()
    assert await state_manager_redis.redis.get(lock_key) == lock_id

    write_continue.set()
    with pytest.raises(asyncio.CancelledError):
        await lease_task
    assert await state_manager_redis.redis.get(lock_key) is None
    monkeypatch.undo()
    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 1


@pytest.mark.asyncio
async def test_oplock_remote_waiter_outlasting_a_lock_expiration_blocks_the_next_lease(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    short_lock_expiration: int,
    monkeypatch: pytest.MonkeyPatch,
):
    """A waiter on another instance stays a contender while a lease keeps the lock past one expiration.

    Otherwise its registration expires under the lease, the next local event
    leases the lock again, and the waiter sits out that lease as well.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
        short_lock_expiration: The lock expiration time in milliseconds.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = short_lock_expiration // 2
    await _subscribed(state_manager_redis)
    remote = await other_state_manager()
    remote._oplock_enabled = True
    remote.lock_expiration = short_lock_expiration

    # The remote waiter loses every race for the lock until it may take it.
    may_take_lock = asyncio.Event()
    try_get_lock = remote._try_get_lock

    async def lose_until_allowed(key: bytes, lock_id: bytes) -> bool | None:
        if not may_take_lock.is_set():
            return None
        return await try_get_lock(key, lock_id)

    monkeypatch.setattr(remote, "_try_get_lock", lose_until_allowed)

    async with state_manager_redis.modify_state(token):
        lease_task = await state_manager_redis._get_local_lease(token.lock_key)
        assert lease_task is not None

    use_started = asyncio.Event()

    async def use():
        async with state_manager_redis.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1
            use_started.set()
            await asyncio.sleep(short_lock_expiration * 0.6 / 1000)

    async def remote_modify():
        async with remote.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1

    # Both uses queue on the cached state before the remote waiter shows up,
    # so the lease keeps the lock for both, past one lock expiration.
    uses = asyncio.gather(use(), use())
    await use_started.wait()
    waiting = asyncio.create_task(remote_modify())
    while not remote._n_lock_waiters(lock_key):  # noqa: ASYNC110
        await asyncio.sleep(0)
    await uses
    await asyncio.wait({lease_task})

    async with state_manager_redis.modify_state(token) as state:
        assert isinstance(state, root_state)
        state.count += 1
    assert await state_manager_redis._get_local_lease(token.lock_key) is None

    may_take_lock.set()
    await asyncio.wait_for(waiting, timeout=short_lock_expiration / 1000)
    await remote.close()
    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 4


@pytest.mark.asyncio
async def test_oplock_contenders_are_the_other_instances_with_a_waiter(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
):
    """An instance stays a contender until its last waiter leaves, and never counts itself.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    state_manager_redis._oplock_enabled = True
    remote = await other_state_manager()
    remote._oplock_enabled = True

    async with (
        contextlib.AsyncExitStack() as first,
        contextlib.AsyncExitStack() as second,
    ):
        for waiter in (first, second):
            await waiter.enter_async_context(remote._lock_waiter(lock_key))
            await waiter.enter_async_context(
                remote._request_lock_release(lock_key, uuid.uuid4().hex.encode())
            )
        assert await state_manager_redis._n_lock_contenders(lock_key) == 1
        # Its own waiters share its lease, so they do not keep it from leasing.
        assert await remote._n_lock_contenders(lock_key) == 0

        await first.aclose()
        assert await state_manager_redis._n_lock_contenders(lock_key) == 1

    assert await state_manager_redis._n_lock_contenders(lock_key) == 0


@pytest.mark.asyncio
async def test_oplock_waiter_reregistering_while_the_other_waiter_leaves_deregisters(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A waiter that re-registered for a waiter that left meanwhile deregisters its instance.

    The waiter that left counted the re-registering one as still there, so it
    left the instance registered for that one to deregister.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    remote = await other_state_manager()
    remote._oplock_enabled = True

    async with (
        contextlib.AsyncExitStack() as first,
        contextlib.AsyncExitStack() as second,
    ):
        await first.enter_async_context(remote._lock_waiter(lock_key))
        await first.enter_async_context(
            remote._request_lock_release(lock_key, uuid.uuid4().hex.encode())
        )

        # The first waiter's registration for the second one pauses.
        register = remote._register_lock_contender
        reregistering = asyncio.Event()
        resume = asyncio.Event()

        async def pause_reregistration(key: bytes) -> None:
            monkeypatch.setattr(remote, "_register_lock_contender", register)
            await register(key)
            reregistering.set()
            await resume.wait()

        # The second waiter queues while the first one deregisters the instance.
        srem = remote.redis.srem

        async def queue_during_srem(*args: Any) -> Any:
            monkeypatch.setattr(remote.redis, "srem", srem)
            await second.enter_async_context(remote._lock_waiter(lock_key))
            await second.enter_async_context(
                remote._request_lock_release(lock_key, uuid.uuid4().hex.encode())
            )
            monkeypatch.setattr(
                remote, "_register_lock_contender", pause_reregistration
            )
            return await srem(*args)

        monkeypatch.setattr(remote.redis, "srem", queue_during_srem)

        leaving = asyncio.create_task(first.aclose())
        try:
            await asyncio.wait_for(reregistering.wait(), timeout=5)
            await second.aclose()
        finally:
            resume.set()
            await asyncio.wait_for(leaving, timeout=5)

    assert remote._n_lock_waiters(lock_key) == 0
    assert await state_manager_redis._n_lock_contenders(lock_key) == 0


@pytest.mark.asyncio
async def test_oplock_waiter_cancelled_while_registering_deregisters(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A waiter cancelled during its registration deregisters its instance as the last waiter.

    The registered waiter that left before counted the registering one as still
    there, so it left the instance registered for that one to deregister.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    remote = await other_state_manager()
    remote._oplock_enabled = True

    async with contextlib.AsyncExitStack() as first:
        await first.enter_async_context(remote._lock_waiter(lock_key))
        await first.enter_async_context(
            remote._request_lock_release(lock_key, uuid.uuid4().hex.encode())
        )

        # The second waiter's registration reaches redis, but never returns.
        register = remote._register_lock_contender
        registering = asyncio.Event()

        async def hang_registration(key: bytes) -> None:
            monkeypatch.setattr(remote, "_register_lock_contender", register)
            await register(key)
            registering.set()
            await asyncio.Event().wait()

        monkeypatch.setattr(remote, "_register_lock_contender", hang_registration)

        async def second_waiter():
            async with (
                remote._lock_waiter(lock_key),
                remote._request_lock_release(lock_key, uuid.uuid4().hex.encode()),
            ):
                pytest.fail("The registration was meant to hang.")

        second = asyncio.create_task(second_waiter())
        try:
            await asyncio.wait_for(registering.wait(), timeout=5)
            await first.aclose()
        finally:
            second.cancel()
            with pytest.raises(asyncio.CancelledError):
                await second

    assert remote._n_lock_waiters(lock_key) == 0
    assert await state_manager_redis._n_lock_contenders(lock_key) == 0


@pytest.mark.asyncio
async def test_oplock_waiter_leaving_keeps_the_next_lease_from_passing_over_its_instance(
    state_manager_redis: StateManagerRedis,
    other_state_manager: Callable[[], Awaitable[StateManagerRedis]],
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A cancelled waiter leaves the other waiters of its instance registered as contenders.

    Otherwise the next holder on another instance leases the lock ahead of the
    remaining waiter, which only shows up again at its next re-check of the lock.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        other_state_manager: Creates the managers of other app instances.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    remote = await other_state_manager()
    # Long enough that a lease or a re-check of the lock is unmistakable.
    for manager in (state_manager_redis, remote):
        manager._oplock_enabled = True
        manager.lock_expiration = 20_000
        manager.oplock_hold_time_ms = 15_000
    await _subscribed(state_manager_redis)
    recheck_interval = remote.lock_expiration / 10_000

    # The remote waiters lose every race for the lock until the local instance took it back.
    may_take_lock = asyncio.Event()
    try_get_lock = remote._try_get_lock

    async def lose_until_allowed(key: bytes, lock_id: bytes) -> bool | None:
        if not may_take_lock.is_set():
            return None
        return await try_get_lock(key, lock_id)

    monkeypatch.setattr(remote, "_try_get_lock", lose_until_allowed)

    holder_started = asyncio.Event()
    release_holder = asyncio.Event()

    async def holder():
        async with state_manager_redis.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1
            holder_started.set()
            await release_holder.wait()

    async def next_local_modify():
        async with state_manager_redis.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1
            may_take_lock.set()

    async def remote_modify():
        async with remote.modify_state(token) as state:
            assert isinstance(state, root_state)
            state.count += 1

    holding = asyncio.create_task(holder())
    await holder_started.wait()
    leaving = asyncio.create_task(remote_modify())
    staying = asyncio.create_task(remote_modify())
    while remote._n_lock_waiters(lock_key) < 2:  # noqa: ASYNC110
        await asyncio.sleep(0)
    # Both waiters have registered and broken the holder's lease.
    await asyncio.sleep(0.1)
    leaving.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leaving

    next_local = asyncio.create_task(next_local_modify())
    release_holder.set()
    await holding
    await next_local
    # Without the remaining remote waiter as a contender, the local instance
    # leases the lock again and the waiter sits it out until its re-check.
    await asyncio.wait_for(staying, timeout=recheck_interval / 2)

    await remote.close()
    final_state = await state_manager_redis.get_state(token)
    assert isinstance(final_state, root_state)
    assert final_state.count == 3


@pytest.mark.asyncio
async def test_oplock_waiter_woken_when_the_cached_holder_raises(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A local waiter joins the lease when the event ahead of it raises.

    The waiter queued on the redis lock before the lease existed, so only the
    holder can tell it about the lease; otherwise it sits out the whole lease.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    state_manager_redis._oplock_enabled = True
    state_manager_redis.oplock_hold_time_ms = 2000
    await _subscribed(state_manager_redis)

    holder_locked = asyncio.Event()
    waiter_queued = asyncio.Event()

    async def lease_despite_the_waiter(lock_key: bytes) -> int:
        # Waiters of the holder's own instance are no contenders, so the
        # holder leases although this one is still queued.
        if not holder_locked.is_set():
            holder_locked.set()
            await waiter_queued.wait()
        return 0

    monkeypatch.setattr(
        state_manager_redis, "_n_lock_contenders", lease_despite_the_waiter
    )

    class HandlerError(Exception):
        """Raised by the event holding the cached state."""

    async def failing_holder():
        async with state_manager_redis.modify_state(token):
            raise HandlerError

    async def waiter() -> float:
        started = time.monotonic()
        async with state_manager_redis.modify_state(token):
            return time.monotonic() - started

    holder = asyncio.create_task(failing_holder())
    await holder_locked.wait()
    waiting = asyncio.create_task(waiter())
    lock_key = state_manager_redis._lock_key(token)
    while not state_manager_redis._n_lock_waiters(lock_key):  # noqa: ASYNC110
        await asyncio.sleep(0)
    # Its contention notice arrives before the lease exists, so it breaks nothing.
    await asyncio.sleep(0.1)
    waiter_queued.set()

    with pytest.raises(HandlerError):
        await holder
    # Woken well before its next re-check of the lock.
    assert await waiting < state_manager_redis.lock_expiration / 10_000 / 2


@pytest.mark.asyncio
async def test_cancelled_waiter_passes_its_wakeup_on(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A waiter cancelled after its wakeup hands the wakeup to the next waiter.

    Otherwise the next waiter, queued after the release was announced, waits
    until its wait times out.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    state_manager_redis._oplock_enabled = False
    await _subscribed(state_manager_redis)

    first_retry = asyncio.Event()
    try_get_lock = state_manager_redis._try_get_lock

    async def first_waiter_stalls_on_retry(key: bytes, lock_id: bytes) -> bool | None:
        if lock_id.startswith(b"first:") and state_manager_redis._n_lock_waiters(key):
            first_retry.set()
            await asyncio.Event().wait()
        return await try_get_lock(key, lock_id)

    monkeypatch.setattr(
        state_manager_redis, "_try_get_lock", first_waiter_stalls_on_retry
    )

    async def take_lock(event_name: str) -> float:
        started = time.monotonic()
        async with state_manager_redis._lock(token, event_name=event_name):
            return time.monotonic() - started

    release_holder = asyncio.Event()

    async def holder():
        async with state_manager_redis._lock(token, event_name="holder"):
            await release_holder.wait()

    holding = asyncio.create_task(holder())
    while await state_manager_redis.redis.get(lock_key) is None:  # noqa: ASYNC110
        await asyncio.sleep(0)
    first = asyncio.create_task(take_lock("first"))
    while not state_manager_redis._n_lock_waiters(lock_key):  # noqa: ASYNC110
        await asyncio.sleep(0)

    release_holder.set()
    await holding
    await first_retry.wait()
    # The release is announced before the second waiter queues.
    await asyncio.sleep(0.1)
    second = asyncio.create_task(take_lock("second"))
    while state_manager_redis._n_lock_waiters(lock_key) < 2:  # noqa: ASYNC110
        await asyncio.sleep(0)

    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    # Woken well before its next re-check of the lock.
    assert await second < state_manager_redis.lock_expiration / 10_000 / 2


@pytest.mark.asyncio
async def test_waiter_rechecks_a_lock_released_without_notice(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
    monkeypatch: pytest.MonkeyPatch,
):
    """A waiter whose release notification got lost still takes the free lock.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
        monkeypatch: Pytest monkeypatch fixture.
    """
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    state_manager_redis.lock_expiration = 2000
    await _subscribed(state_manager_redis)
    # Neither the release's own notice nor its keyspace event reach the waiter.
    monkeypatch.setattr(state_manager_redis, "_notify_next_waiter", lambda key: None)

    release_holder = asyncio.Event()

    async def holder():
        async with state_manager_redis._lock(token):
            await release_holder.wait()

    async def waiter() -> float:
        started = time.monotonic()
        async with state_manager_redis._lock(token):
            return time.monotonic() - started

    holding = asyncio.create_task(holder())
    while await state_manager_redis.redis.get(lock_key) is None:  # noqa: ASYNC110
        await asyncio.sleep(0)
    waiting = asyncio.create_task(waiter())
    while not state_manager_redis._n_lock_waiters(lock_key):  # noqa: ASYNC110
        await asyncio.sleep(0)
    release_holder.set()
    await holding

    assert await waiting < state_manager_redis.lock_expiration / 1000 / 2


@pytest.mark.asyncio
async def test_waiter_woken_when_the_holder_lock_expired(
    state_manager_redis: StateManagerRedis,
    root_state: type[RedisTestState],
):
    """A holder whose lock expired under it still wakes the next waiter.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        root_state: The root state class.
    """
    internals = getattr(state_manager_redis.redis, "_internals", {})
    if "keys" not in internals:
        pytest.skip("Expiring a lock without its keyspace event needs the mock redis.")
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=root_state)
    lock_key = state_manager_redis._lock_key(token)
    await _subscribed(state_manager_redis)

    waiter_queued = asyncio.Event()

    async def holder():
        async with state_manager_redis._lock(token):
            await waiter_queued.wait()
            # The lock expires, and its expired event was already handled.
            internals["keys"].pop(lock_key)
            internals["expire_times"].pop(lock_key, None)
            msg = "the lock expired"
            raise LockExpiredError(msg)

    async def waiter() -> float:
        started = time.monotonic()
        async with state_manager_redis._lock(token):
            return time.monotonic() - started

    holding = asyncio.create_task(holder())
    while await state_manager_redis.redis.get(lock_key) is None:  # noqa: ASYNC110
        await asyncio.sleep(0)
    waiting = asyncio.create_task(waiter())
    while not state_manager_redis._n_lock_waiters(lock_key):  # noqa: ASYNC110
        await asyncio.sleep(0)
    waiter_queued.set()
    with pytest.raises(LockExpiredError):
        await holding

    # Woken well before its next re-check of the lock.
    assert await waiting < state_manager_redis.lock_expiration / 10_000 / 2


def test_oplock_hold_time_below_one_millisecond(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A sub-millisecond hold time must not read as the unset default.

    Zero means "use half the lock expiration", so a duration that floors to
    zero milliseconds has to round up instead of falling into that branch.
    """
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME", "500us")
    assert _default_oplock_hold_time_ms() == 1


def test_oplock_hold_time_unset_halves_the_lock_expiration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unset hold time keeps deriving from the lock expiration."""
    monkeypatch.delenv("REFLEX_OPLOCK_HOLD_TIME", raising=False)
    monkeypatch.delenv("REFLEX_OPLOCK_HOLD_TIME_MS", raising=False)
    assert _default_oplock_hold_time_ms() == _default_lock_expiration() // 2


def test_oplock_hold_time_rejects_a_negative_duration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A negative hold time is a configuration error, not one millisecond."""
    monkeypatch.setenv("REFLEX_OPLOCK_HOLD_TIME", "-5s")
    with pytest.raises(EnvironmentVarValueError, match="must not be negative"):
        _default_oplock_hold_time_ms()


def _count_redis_calls(redis: Any, *names: str) -> Counter[str]:
    """Count the calls to some methods of a redis client.

    Args:
        redis: The redis client to instrument.
        *names: The names of the methods to count.

    Returns:
        The counter of calls per method name, updated as the client is used.
    """
    calls: Counter[str] = Counter()
    for name in names:
        method = getattr(redis, name)

        def counted(
            *args: Any, _name: str = name, _method: Any = method, **kwargs: Any
        ):
            calls[_name] += 1
            return _method(*args, **kwargs)

        setattr(redis, name, counted)
    return calls


async def _stored_tree_states(
    state_manager_redis: StateManagerRedis, token: BaseStateToken
) -> set[type[BaseState]]:
    """Get the states of a TreeRoot tree that have a payload stored in redis.

    Args:
        state_manager_redis: The StateManagerRedis to read from.
        token: The token of the tree.

    Returns:
        The classes of the stored states.
    """
    return {
        state_cls
        for state_cls in (TreeRoot, TreeFirst, TreeSecond)
        if await state_manager_redis.redis.get(token._state_key(state_cls)) is not None
    }


async def test_set_state_persists_the_touched_states_in_one_round_trip(
    state_manager_redis: StateManagerRedis,
):
    """Every touched state of a tree is written in a single pipeline.

    Args:
        state_manager_redis: The StateManagerRedis to test.
    """
    state_manager_redis._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=TreeRoot)
    state = await state_manager_redis.get_state(token)
    assert isinstance(state, TreeRoot)
    state.root_value = 4
    first = state.substates[TreeFirst.get_name()]
    assert isinstance(first, TreeFirst)
    first.first_value = 5

    calls = _count_redis_calls(state_manager_redis.redis, "pipeline")
    await state_manager_redis.set_state(token, state)

    assert calls == {"pipeline": 1}
    # The untouched TreeSecond is not written.
    assert await _stored_tree_states(state_manager_redis, token) == {
        TreeRoot,
        TreeFirst,
    }
    persisted = await state_manager_redis.get_state(token)
    assert isinstance(persisted, TreeRoot)
    assert persisted.root_value == 4
    persisted_first = persisted.substates[TreeFirst.get_name()]
    persisted_second = persisted.substates[TreeSecond.get_name()]
    assert isinstance(persisted_first, TreeFirst)
    assert isinstance(persisted_second, TreeSecond)
    assert persisted_first.first_value == 5
    assert persisted_second.second_value == 0


async def test_set_state_writes_nothing_when_no_state_was_touched(
    state_manager_redis: StateManagerRedis,
):
    """A tree without touched states costs no write at all.

    Args:
        state_manager_redis: The StateManagerRedis to test.
    """
    state_manager_redis._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=TreeRoot)
    state = await state_manager_redis.get_state(token)

    calls = _count_redis_calls(state_manager_redis.redis, "pipeline", "set")
    await state_manager_redis.set_state(token, state)

    assert not calls
    assert not await _stored_tree_states(state_manager_redis, token)


async def test_set_state_writes_the_touched_states_in_one_fenced_save(
    state_manager_redis: StateManagerRedis,
    monkeypatch: pytest.MonkeyPatch,
):
    """With the lock held, only the touched states are written, by one lock-checked command.

    Args:
        state_manager_redis: The StateManagerRedis to test.
        monkeypatch: The pytest monkeypatch fixture.
    """
    state_manager_redis._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=TreeRoot)
    redis = state_manager_redis.redis
    lock_key = state_manager_redis._lock_key(token)
    state = await state_manager_redis.get_state(token)
    first = state.substates[TreeFirst.get_name()]
    assert isinstance(first, TreeFirst)
    first.first_value = 5

    lock_id = b"test-lock-id"
    await redis.set(lock_key, lock_id, px=state_manager_redis.lock_expiration)
    real_eval = redis.eval
    saved_keys: list[tuple[Any, ...]] = []

    def recording_eval(script: str, numkeys: int, *keys_and_args: Any) -> Any:
        saved_keys.append(keys_and_args[:numkeys])
        return real_eval(script, numkeys, *keys_and_args)

    monkeypatch.setattr(redis, "eval", recording_eval)
    calls = _count_redis_calls(redis, "pipeline")
    await state_manager_redis.set_state(token, state, lock_id=lock_id)

    writer_key = state_manager_redis._writer_key(token)
    assert not calls
    assert saved_keys == [(lock_key, writer_key, token._state_key(TreeFirst))]
    assert await _stored_tree_states(state_manager_redis, token) == {TreeFirst}
    assert await redis.get(writer_key) == lock_id
    await redis.delete(lock_key)


async def test_mock_redis_eval_only_emulates_the_fenced_save_script():
    """The mock refuses any script it does not emulate, instead of mis-running it."""
    # redis-py types eval as possibly synchronous; the mock is always async.
    eval_script: Any = mock_redis().eval
    with pytest.raises(NotImplementedError):
        await eval_script("return 1", 0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("env_mode", "hot_reload", "after_reload"),
    [
        (Env.DEV, True, ["a"]),
        (Env.DEV, False, ["a", "b"]),
        (Env.PREVIEW, True, ["a", "b"]),
        (Env.PROD, False, ["a", "b"]),
    ],
)
async def test_first_read_in_dev_recomputes_cached_vars(
    monkeypatch: pytest.MonkeyPatch,
    env_mode: Env,
    hot_reload: bool,
    after_reload: list[str],
):
    """Under the dev hot reloader, the first read of a state recomputes cached vars.

    A new process, as after a hot reload, may have changed what the computed
    vars return. Later reads, and all reads outside a dev hot reloader (preview,
    prod, or a backend started without it), keep the cache.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        env_mode: The mode the app runs in.
        hot_reload: Whether the backend runs under the dev hot reloader.
        after_reload: The cached var value expected after the reload.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", env_mode.value)
    monkeypatch.setenv(
        environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name, str(hot_reload)
    )
    rows = ["a", "b"]

    class RedisCachedState(BaseState):
        count: int = 0

        @computed_var(cache=True)
        def data(self) -> list[str]:
            """The rows, which a reload can change.

            Returns:
                A copy of the rows.
            """
            return list(rows)

    class RedisCachedChild(RedisCachedState):
        label: str = ""

        @computed_var(cache=True)
        def child_data(self) -> list[str]:
            """The rows, cached on the substate.

            Returns:
                A copy of the rows.
            """
            return list(rows)

    async def read(state_manager: StateManagerRedis, count: int) -> tuple:
        """Touch the root and child states and read their cached vars.

        Args:
            state_manager: The StateManagerRedis to read from.
            count: The new count to set.

        Returns:
            The old count and the cached var values.
        """
        async with state_manager.modify_state(token) as state:
            assert isinstance(state, RedisCachedState)
            child = await state.get_state(RedisCachedChild)
            old_count, state.count, child.label = state.count, count, str(count)
            return old_count, state.data, child.child_data

    redis = mock_redis()
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=RedisCachedState)
    state_manager = StateManagerRedis(redis=redis)
    state_manager._oplock_enabled = False
    assert await read(state_manager, 99) == (0, ["a", "b"], ["a", "b"])
    await state_manager.close()
    rows[:] = ["a"]

    reloaded_state_manager = StateManagerRedis(redis=redis)
    reloaded_state_manager._oplock_enabled = False
    assert await read(reloaded_state_manager, 100) == (99, after_reload, after_reload)
    rows[:] = ["x"]
    assert await read(reloaded_state_manager, 101) == (100, after_reload, after_reload)
    await reloaded_state_manager.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("first_read", ["untouched event", "get_state"])
async def test_dev_unwritten_state_keeps_recomputing_cached_vars(
    monkeypatch: pytest.MonkeyPatch, first_read: str
):
    """In dev mode, cached vars are recomputed until this process writes the state.

    A first read after a hot reload that writes nothing back leaves the old
    cached values in redis, so the next read must drop them as well.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        first_read: How the reloaded process first reads the state.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", Env.DEV.value)
    monkeypatch.setenv(environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name, "true")
    rows = ["a", "b"]

    class UnwrittenCachedState(BaseState):
        count: int = 0

        @computed_var(cache=True)
        def data(self) -> list[str]:
            """The rows, which a reload can change.

            Returns:
                A copy of the rows.
            """
            return list(rows)

    redis = mock_redis()
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=UnwrittenCachedState)
    state_manager = StateManagerRedis(redis=redis)
    state_manager._oplock_enabled = False
    async with state_manager.modify_state(token) as state:
        assert isinstance(state, UnwrittenCachedState)
        state.count = 99
        assert state.data == ["a", "b"]
    await state_manager.close()
    rows[:] = ["a"]

    reloaded_state_manager = StateManagerRedis(redis=redis)
    reloaded_state_manager._oplock_enabled = False
    if first_read == "get_state":
        await reloaded_state_manager.get_state(token)
    else:
        async with reloaded_state_manager.modify_state(token):
            pass
    async with reloaded_state_manager.modify_state(token) as state:
        assert isinstance(state, UnwrittenCachedState)
        assert (state.count, state.data) == (99, ["a"])
    await reloaded_state_manager.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target_ident", "unrelated_ident"),
    [
        ("room:1", "1"),
        ("a:b:c", "c"),
        ("user:abc:session", "session"),
    ],
)
async def test_oplock_contention_breaks_lease_when_ident_contains_colon(
    target_ident: str,
    unrelated_ident: str,
) -> None:
    """Contention notifications must parse token idents containing ':' without truncation."""
    manager = StateManagerRedis(redis=mock_redis())
    manager._oplock_enabled = True

    target_token = BaseStateToken(ident=target_ident, cls=RedisTestState)
    unrelated_token = BaseStateToken(ident=unrelated_ident, cls=RedisTestState)

    target_lease = asyncio.create_task(asyncio.sleep(60))
    unrelated_lease = asyncio.create_task(asyncio.sleep(60))
    try:
        for token, lease in (
            (target_token, target_lease),
            (unrelated_token, unrelated_lease),
        ):
            manager._cached_states_locks[token.lock_key] = _CachedStateLock(
                manager=manager,
                lock_key=token.lock_key,
            )
            manager._local_leases[token.lock_key] = lease
        # Another instance waits for the target's lock.
        await manager.redis.sadd(
            f"{target_token.lock_key}_lock_waiters".encode(), "other-instance"
        )

        await manager._handle_lock_contention({
            "type": "pmessage",
            "pattern": b"__keyspace@0__:*_lock_waiters",
            "channel": f"__keyspace@0__:{target_token.lock_key}_lock_waiters".encode(),
            "data": b"sadd",
        })
        await asyncio.sleep(0)

        assert target_lease.cancelled()
        assert not unrelated_lease.cancelled()
    finally:
        for lease in (target_lease, unrelated_lease):
            if not lease.done():
                lease.cancel()
        await asyncio.gather(target_lease, unrelated_lease, return_exceptions=True)
        await manager.close()


@pytest.mark.asyncio
async def test_hydrate_renews_existing_cart_without_creating_unused_cart(
    state_manager_redis: StateManagerRedis,
):
    """An unchanged preference must not let an active cart expire.

    Args:
        state_manager_redis: Redis manager with per-substate expiration.
    """
    manager = state_manager_redis
    manager._oplock_enabled = False
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=StorageRoot)
    key = token._state_key(CartStorageState)
    async with manager.modify_state(token) as root:
        root._reset_client_storage()
    assert await manager.redis.get(key) is None
    async with manager.modify_state(token) as root:
        (await root.get_state(CartStorageState)).items = 3
    async with manager.modify_state(token) as root:
        root._reset_client_storage()
        cart = await root.get_state(CartStorageState)
        assert cart.items == 3
        assert not cart.dirty_vars
        assert [name for name, _ in manager._collect_state_writes(token, root)] == [key]


@pytest.mark.parametrize(
    ("other_instances", "broken"), [((), False), (("other-instance",), True)]
)
async def test_lock_contention_from_other_instances_breaks_the_lease(
    other_instances: tuple[str, ...], broken: bool
):
    """A contender breaks the lease only if it is another instance.

    This instance's own waiter can register after the lease began, when it
    looked for the lease before; the lease serves it.

    Args:
        other_instances: The other instances waiting for the lock.
        broken: Whether the lease is broken.
    """
    manager = StateManagerRedis(redis=mock_redis())
    manager._oplock_enabled = True
    lease = asyncio.create_task(asyncio.Event().wait())
    manager._local_leases["token"] = lease
    manager._cached_states_locks["token"] = _CachedStateLock(manager, "token")
    for instance_id in (manager._instance_id, *other_instances):
        await manager.redis.sadd(b"token_lock_waiters", instance_id)
    try:
        await manager._handle_lock_contention({
            "type": "pmessage",
            "pattern": b"__keyspace@0__:*_lock_waiters",
            "channel": b"__keyspace@0__:token_lock_waiters",
            "data": b"sadd",
        })

        assert bool(lease.cancelling()) is broken
    finally:
        manager._local_leases.clear()
        lease.cancel()
        await manager.close()


async def test_lock_contention_does_not_block_cached_edits_or_break_a_new_lease(
    monkeypatch: pytest.MonkeyPatch,
):
    """Redis can reply after another lease has taken over the same token.

    Args:
        monkeypatch: Simulates a lease change during the Redis round trip.
    """
    manager = StateManagerRedis(redis=mock_redis())
    manager._oplock_enabled = True
    original = asyncio.create_task(asyncio.Event().wait())
    replacement = asyncio.create_task(asyncio.Event().wait())
    manager._local_leases["token"] = original
    lock = manager._cached_states_locks["token"] = _CachedStateLock(manager, "token")

    async def count_contenders(lock_key: bytes) -> int:
        assert lock_key == b"token_lock"
        assert not lock.lock.locked()
        async with lock:
            manager._local_leases["token"] = replacement
        return 1

    monkeypatch.setattr(manager, "_n_lock_contenders", count_contenders)
    try:
        await manager._handle_lock_contention({
            "type": "pmessage",
            "pattern": b"__keyspace@0__:*_lock_waiters",
            "channel": b"__keyspace@0__:token_lock_waiters",
            "data": b"sadd",
        })
        assert manager._local_leases["token"] is replacement
        assert not replacement.cancelling()
    finally:
        original.cancel()
        replacement.cancel()
        await asyncio.gather(original, replacement, return_exceptions=True)
        await manager.close()


@pytest.mark.parametrize("remote", [True, False])
async def test_contention_during_lease_creation(remote: bool):
    """A waiter can arrive after the contender count but before lease registration.

    Args:
        remote: Whether the waiter belongs to another instance.
    """
    manager = StateManagerRedis(redis=mock_redis())
    manager._oplock_enabled = True
    lock = manager._cached_states_locks["token"] = _CachedStateLock(manager, "token")
    await manager.redis.sadd(
        b"token_lock_waiters", "other" if remote else manager._instance_id
    )
    lease = asyncio.create_task(asyncio.Event().wait())
    try:
        async with lock:
            notice = asyncio.create_task(
                manager._handle_lock_contention({
                    "type": "pmessage",
                    "pattern": b"__keyspace@0__:*_lock_waiters",
                    "channel": b"__keyspace@0__:token_lock_waiters",
                    "data": b"sadd",
                })
            )
            await asyncio.sleep(0)
            manager._local_leases["token"] = lease
        await notice
        assert bool(lease.cancelling()) is remote
    finally:
        lease.cancel()
        await asyncio.gather(lease, return_exceptions=True)
        await manager.close()


@pytest.mark.asyncio
async def test_repeated_hydration_does_not_persist_unused_cart(
    state_manager_redis: StateManagerRedis,
):
    """Reading defaults into a snapshot must not create a cart on reconnect.

    Args:
        state_manager_redis: Manager reusing the same tree during a lease.
    """
    manager = state_manager_redis
    manager._oplock_enabled = True
    manager.oplock_hold_time_ms = 100
    await _subscribed(manager)
    token = BaseStateToken(ident=str(uuid.uuid4()), cls=StorageRoot)
    async with manager.modify_state(token) as root:
        root._reset_client_storage()
        root._clean()
        root.dict()
        lease = manager._local_leases[token.lock_key]

    async with manager.modify_state(token) as reused:
        assert reused is root
        reused._reset_client_storage()
        reused._clean()
        reused.dict()

    await lease
    assert await manager.redis.get(token._state_key(CartStorageState)) is None
