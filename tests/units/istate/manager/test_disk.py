"""Tests for the disk state manager."""

import asyncio
import contextlib
import io
import math
import os
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from reflex_base.constants import Env
from reflex_base.environment import environment
from reflex_base.state.token import BaseStateToken, StateToken
from reflex_base.vars.base import computed_var

from reflex.istate.manager import disk
from reflex.istate.manager.disk import StateManagerDisk
from reflex.state import BaseState
from reflex.utils import prerequisites


class DiskPersistState(BaseState):
    """A state for testing disk persistence."""

    num: float = 3.15


class DiskFailureRoot(BaseState):
    """A state whose handler fails, written as a tree.

    A substate rides along so the failure path covers the whole tree, not just
    the state the token names.
    """

    num: float = 0.0


class DiskFailureChild(DiskFailureRoot):
    """A substate written alongside its failed handler's root state."""

    child_value: str = ""


class DiskFailureSibling(DiskFailureRoot):
    """An independently persisted sibling."""

    sibling_value: str = ""


@pytest.mark.parametrize(
    ("debounce", "activity", "purge"),
    [(0, 1096, 1101), (10, 1096, 1101), (200, 1190, 1196)],
)
async def test_active_disk_session_keeps_untouched_substates(
    disk_clock, debounce, activity, purge
):
    """Activity on one branch preserves a saved sibling beyond its old deadline.

    Args:
        disk_clock: A controllable wall and monotonic clock.
        debounce: The debounce used to write the active session's change.
        activity: Time of the next queued update.
        purge: Time of the purge triggered before the write runs.
    """
    manager = StateManagerDisk(token_expiration=100, _write_debounce_seconds=0)
    sibling_token = BaseStateToken(ident="active", cls=DiskFailureSibling)
    child_token = sibling_token.with_cls(DiskFailureChild)
    idle_token = BaseStateToken(ident="idle", cls=DiskFailureSibling)
    for token in (sibling_token, idle_token):
        async with manager.modify_state(token) as root:
            sibling = await root.get_state(DiskFailureSibling)
            sibling.sibling_value = "saved"
        os.utime(manager.token_path(token), (1000, 1000))

    sibling_path = manager.token_path(sibling_token)
    child_path = manager.token_path(child_token)
    saved_sibling = sibling_path.read_bytes()
    manager._write_debounce_seconds = debounce
    disk_clock[0] = 1095
    async with manager.modify_state(child_token) as root:
        child = await root.get_state(DiskFailureChild)
        child.child_value = "recent"

    if debounce:
        disk_clock[0] = activity
        await manager.set_state(child_token, root)
        assert sibling_path.stat().st_mtime == 1095
    disk_clock[0] = purge
    await manager._maybe_purge_expired_states()
    await manager.close()
    assert not manager.token_path(idle_token).exists()
    assert sibling_path.read_bytes() == saved_sibling
    assert sibling_path.stat().st_mtime == child_path.stat().st_mtime

    fresh = StateManagerDisk(token_expiration=100)
    try:
        root = await fresh.get_state(child_token)
        assert (await root.get_state(DiskFailureChild)).child_value == "recent"
        assert (await root.get_state(DiskFailureSibling)).sibling_value == "saved"
        disk_clock[0] += 101
        await fresh._maybe_purge_expired_states()
        assert not sibling_path.exists()
        assert not child_path.exists()
    finally:
        await fresh.close()


@pytest.mark.parametrize("debounce", [0, 5])
async def test_disk_session_keeps_one_deadline_between_renewals(
    disk_clock: list[float], monkeypatch: pytest.MonkeyPatch, debounce: float
):
    """Saves between two renewals leave the siblings alone and take their deadline.

    Args:
        disk_clock: A controllable wall and monotonic clock.
        monkeypatch: The pytest monkeypatch fixture.
        debounce: The debounce used to write the session's changes.
    """
    manager = StateManagerDisk(token_expiration=100, _write_debounce_seconds=0)
    sibling_token = BaseStateToken(ident="active", cls=DiskFailureSibling)
    child_token = sibling_token.with_cls(DiskFailureChild)
    sibling_path = manager.token_path(sibling_token)
    child_path = manager.token_path(child_token)
    root_path = manager.token_path(sibling_token.with_cls(DiskFailureRoot))
    async with manager.modify_state(sibling_token) as root:
        (await root.get_state(DiskFailureSibling)).sibling_value = "saved"
    assert sibling_path.stat().st_mtime == 1000
    manager._write_debounce_seconds = debounce
    touched = Mock(wraps=os.utime)
    monkeypatch.setattr(disk.os, "utime", touched)

    async def save_child(value: str) -> None:
        async with manager.modify_state(child_token) as root:
            (await root.get_state(DiskFailureChild)).child_value = value
        if debounce:
            # Write the queued change without moving the clock.
            await manager._flush_write_queue()

    # Less than a tenth of the lifetime after the renewal, only the written
    # file is dated, to the deadline its sibling already has.
    disk_clock[0] = 1009
    await save_child("first")
    assert [call.args for call in touched.call_args_list] == [
        (child_path, (1000, 1000))
    ]
    assert sibling_path.stat().st_mtime == 1000

    # A save that changes nothing touches no file.
    touched.reset_mock()
    async with manager.modify_state(child_token):
        pass
    if debounce:
        await manager._flush_write_queue()
    touched.assert_not_called()

    # A tenth of the lifetime after the renewal, every file of the session
    # gets a new deadline, whether it was written or not.
    disk_clock[0] = 1010
    await save_child("second")
    # A queued write renews the session when it is queued, so the write itself
    # only dates the written file.
    assert Counter(call.args for call in touched.call_args_list) == Counter({
        (root_path, (1010, 1010)): 1,
        (sibling_path, (1010, 1010)): 1,
        (child_path, (1010, 1010)): 2 if debounce else 1,
    })
    assert sibling_path.stat().st_mtime == 1010
    assert child_path.stat().st_mtime == 1010
    assert not root_path.exists()
    await manager.close()

    # The session expires as a whole.
    fresh = StateManagerDisk(token_expiration=100)
    try:
        root = await fresh.get_state(child_token)
        assert (await root.get_state(DiskFailureChild)).child_value == "second"
        assert (await root.get_state(DiskFailureSibling)).sibling_value == "saved"
        disk_clock[0] = 1110
        await fresh._maybe_purge_expired_states()
        assert sibling_path.exists()
        assert child_path.exists()
        disk_clock[0] = 1111
        await fresh._maybe_purge_expired_states()
        assert not sibling_path.exists()
        assert not child_path.exists()
    finally:
        await fresh.close()


def test_states_directory_survives_chdir(tmp_path: Path, monkeypatch):
    """The states directory must not move when the process cwd changes.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    monkeypatch.chdir(app_dir)
    manager = StateManagerDisk()
    states_dir = manager.states_directory
    assert states_dir.is_absolute()
    assert states_dir.is_dir()

    os.chdir(tmp_path)
    assert manager.states_directory == states_dir
    # Purge resolves against the original directory, not the new cwd.
    manager._purge_expired_states()


async def test_idle_write_queue_scans_only_when_files_can_expire(
    tmp_path, monkeypatch, disk_clock
):
    """Idle queue ticks skip unexpired files but still purge at their deadline."""
    now = disk_clock
    state_file = tmp_path / "session.pkl"
    state_file.touch()
    os.utime(state_file, (950, 950))
    manager = StateManagerDisk(token_expiration=100)
    listing = Mock(wraps=disk.path_ops.ls)
    monkeypatch.setattr(disk.path_ops, "ls", listing)
    ticks = iter([1002, 1049, 1051])

    async def advance():
        await asyncio.sleep(0)
        assert state_file.exists() == (now[0] <= 1050)
        if (next_tick := next(ticks, None)) is None:
            raise asyncio.CancelledError
        now[0] = next_tick

    monkeypatch.setattr(manager, "_process_write_queue_delay", advance)
    with pytest.raises(asyncio.CancelledError):
        await manager._process_write_queue()
    assert listing.call_count == 1


@pytest.fixture
def disk_clock(tmp_path, monkeypatch):
    """Control disk deadlines without changing the process-wide clock.

    Returns:
        A list containing the current wall-clock and monotonic timestamp.
    """
    now = [1000.0]
    clock = SimpleNamespace(time=lambda: now[0], monotonic=lambda: now[0])
    monkeypatch.setattr(disk, "time", clock)
    monkeypatch.setattr(disk.prerequisites, "get_states_dir", lambda: tmp_path)
    return now


async def test_new_files_after_empty_scan_expire(tmp_path, monkeypatch, disk_clock):
    """An empty scan cannot postpone discovery beyond one token lifetime."""
    manager = StateManagerDisk(token_expiration=100)
    state_file = tmp_path / "later.pkl"
    state_file.touch()
    os.utime(state_file, (1001, 1001))
    listing = Mock(wraps=disk.path_ops.ls)
    monkeypatch.setattr(disk.path_ops, "ls", listing)

    disk_clock[0] = 1002
    await manager._maybe_purge_expired_states()
    listing.assert_not_called()
    disk_clock[0] = 1100
    await manager._maybe_purge_expired_states()
    assert state_file.exists()
    disk_clock[0] = 1102
    await manager._maybe_purge_expired_states()
    assert not state_file.exists()
    assert listing.call_count == 2


def test_disk_purge_preserves_a_file_renewed_during_the_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, disk_clock: list[float]
):
    """Recheck the deadline under the deletion lock after a concurrent renewal.

    Args:
        tmp_path: The directory containing the state files.
        monkeypatch: The fixture for substituting the scan and lock.
        disk_clock: A controllable wall and monotonic clock.
    """
    state_file = tmp_path / "session.pkl"
    state_file.write_bytes(b"saved")
    os.utime(state_file, (950, 950))
    manager = StateManagerDisk(token_expiration=100)
    disk_clock[0] = 1051
    lock = manager._state_files_lock

    def list_files(path: Path) -> list[Path]:
        assert not lock.locked()
        return [state_file]

    @contextlib.contextmanager
    def renew_before_deletion():
        # Simulate a writer that got the lock after stat but before deletion.
        with lock:
            os.utime(state_file, (1051, 1051))
            yield

    monkeypatch.setattr(disk.path_ops, "ls", list_files)
    monkeypatch.setattr(manager, "_state_files_lock", renew_before_deletion())
    assert manager._purge_expired_states() == (100, 1151)
    assert state_file.read_bytes() == b"saved"


@pytest.mark.parametrize("lifetime", [5, 200])
async def test_disk_expiration_lifetime_changes(tmp_path, disk_clock, lifetime):
    """Changing the lifetime invalidates deadlines from the previous setting."""
    state_file = tmp_path / "existing.pkl"
    state_file.touch()
    os.utime(state_file, (990, 990))
    manager = StateManagerDisk(token_expiration=100)
    manager.token_expiration = lifetime

    await manager._maybe_purge_expired_states()
    assert state_file.exists() == (lifetime == 200)
    disk_clock[0] = 1191
    await manager._maybe_purge_expired_states()
    assert not state_file.exists()


async def test_disk_write_keeps_expiration_deadline(monkeypatch, disk_clock):
    """A write skips rescanning, and the written file still expires on schedule."""
    manager = StateManagerDisk(token_expiration=100)
    listing = Mock(wraps=disk.path_ops.ls)
    monkeypatch.setattr(disk.path_ops, "ls", listing)
    token = StateToken(ident="written", cls=dict)
    disk_clock[0] = 1050
    await manager.set_state_for_substate(token, {"count": 1})
    state_file = manager.token_path(token)
    os.utime(state_file, (1050, 1050))

    disk_clock[0] = 1060
    await manager._maybe_purge_expired_states()
    listing.assert_not_called()
    disk_clock[0] = 1100
    await manager._maybe_purge_expired_states()
    assert state_file.exists()
    disk_clock[0] = 1151
    await manager._maybe_purge_expired_states()
    assert not state_file.exists()
    assert listing.call_count == 2


async def test_wall_clock_rollback_keeps_expiration_deadline(monkeypatch, disk_clock):
    """Moving the wall clock back does not defer the next disk scan."""
    disk_clock[0] = 20_000
    manager = StateManagerDisk(token_expiration=100)
    monkeypatch.setattr(disk.time, "time", lambda: disk_clock[0] - 18_000)
    token = StateToken(ident="after-rollback", cls=dict)
    await manager.set_state_for_substate(token, {"count": 1})
    state_file = manager.token_path(token)
    os.utime(state_file, (2000, 2000))

    disk_clock[0] = 20_100
    await manager._maybe_purge_expired_states()
    assert state_file.exists()
    disk_clock[0] = 20_101
    await manager._maybe_purge_expired_states()
    assert not state_file.exists()


async def test_disk_expiration_lifetime_changes_while_scan_dispatched(
    tmp_path, monkeypatch, disk_clock
):
    """A deadline is associated with the lifetime actually used by the worker."""
    state_file = tmp_path / "changed-lifetime.pkl"
    state_file.touch()
    os.utime(state_file, (990, 990))
    manager = StateManagerDisk(token_expiration=100)
    manager._next_disk_purge = 0

    async def scan_with_temporary_lifetime(fn):
        await asyncio.sleep(0)
        manager.token_expiration = 200
        result = fn()
        manager.token_expiration = 100
        return result

    with monkeypatch.context() as patch:
        patch.setattr(disk, "run_in_thread", scan_with_temporary_lifetime)
        await manager._maybe_purge_expired_states()

    disk_clock[0] = 1091
    await manager._maybe_purge_expired_states()
    assert not state_file.exists()


async def test_disk_serialization_failure_preserves_valid_changes(
    disk_clock, monkeypatch
):
    """A failing child leaves earlier writes on disk and remains dirty for retry.

    Args:
        disk_clock: The fake clock and isolated states directory fixture.
        monkeypatch: The fixture for simulating a serialization error.
    """
    manager = StateManagerDisk(_write_debounce_seconds=0)
    token = BaseStateToken(ident="serialization-failure", cls=DiskFailureRoot)
    child_token = token.with_cls(DiskFailureChild)
    serialize = BaseStateToken.serialize

    def fail_for_child(state: BaseState) -> bytes:
        if isinstance(state, DiskFailureChild):
            msg = "Cannot serialize child"
            raise ValueError(msg)
        return serialize(state)

    try:
        with monkeypatch.context() as patch, pytest.raises(ValueError) as error:
            patch.setattr(BaseStateToken, "serialize", staticmethod(fail_for_child))
            async with manager.modify_state(token) as state:
                assert isinstance(state, DiskFailureRoot)
                state.num = 8.0
                (await state.get_state(DiskFailureChild)).child_value = "retry"
        assert error.value.args == ("Cannot serialize child",)
        saved = await manager.load_state(token)
        assert isinstance(saved, DiskFailureRoot)
        assert math.isclose(saved.num, 8.0)
        assert await manager.load_state(child_token) is None

        async with manager.modify_state(token):
            pass
        child = await manager.load_state(child_token)
        assert isinstance(child, DiskFailureChild)
        assert child.child_value == "retry"
    finally:
        await manager.close()


async def test_cancelled_disk_renewal_still_flushes_queued_write(
    disk_clock, monkeypatch
):
    """A cancelled renewal leaves the change queued for the manager to flush.

    Args:
        disk_clock: The fake clock and isolated states directory fixture.
        monkeypatch: The fixture for pausing the renewal.
    """
    manager = StateManagerDisk(_write_debounce_seconds=60)
    token = BaseStateToken(ident="cancelled-renewal", cls=DiskPersistState)
    started = asyncio.Event()
    run_in_thread = disk.run_in_thread

    async def pause_renewal(fn):
        if not started.is_set():
            started.set()
            await asyncio.Event().wait()
        return await run_in_thread(fn)

    async def change():
        async with manager.modify_state(token) as state:
            assert isinstance(state, DiskPersistState)
            state.num = 9.0

    monkeypatch.setattr(disk, "run_in_thread", pause_renewal)
    task = asyncio.create_task(change())
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await manager.close()

    saved = await manager.load_state(token)
    assert isinstance(saved, DiskPersistState)
    assert math.isclose(saved.num, 9.0)


@pytest.mark.asyncio
async def test_debounced_set_state_flushes_latest_value(tmp_path, monkeypatch):
    """Test that debounced writes flush the latest queued value.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=60)
    token = StateToken(ident="client", cls=int)

    await state_manager.set_state(token, 1)
    first_item = state_manager._write_queue[token]
    await state_manager.set_state(token, 2)

    assert state_manager._write_queue[token] is first_item
    assert first_item.state == 2

    await state_manager.close()

    fresh_state_manager = StateManagerDisk(_write_debounce_seconds=0)
    assert await fresh_state_manager.get_state(token) == 2

    await fresh_state_manager.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("write_debounce_seconds", [0, 60])
async def test_set_state_updates_cache_for_arbitrary_instance(
    tmp_path, monkeypatch, write_debounce_seconds
):
    """Test that set_state replaces a cached state with the supplied instance.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        write_debounce_seconds: The debounce interval under test.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=write_debounce_seconds)
    token = StateToken(ident="client", cls=dict)
    cached_state = await state_manager.get_state(token)
    state = {"value": 2}

    assert state is not cached_state

    await state_manager.set_state(token, state)

    assert state_manager.states[token.cache_key] is state
    assert token.cache_key in state_manager._token_last_touched
    if write_debounce_seconds > 0:
        assert state_manager._write_queue[token].state is state

    await state_manager.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("write_debounce_seconds", [0, 60])
async def test_set_state_persists_untouched_base_state(
    tmp_path, monkeypatch, write_debounce_seconds
):
    """Test that explicitly supplied untouched BaseState values are persisted.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        write_debounce_seconds: The debounce interval under test.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=write_debounce_seconds)
    token = BaseStateToken(ident="client", cls=DiskPersistState)
    state = DiskPersistState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    object.__setattr__(state, "num", 9.5)
    state.dirty_vars.clear()
    state._was_touched = False

    await state_manager.set_state(token, state)
    await state_manager.close()

    fresh_state_manager = StateManagerDisk(_write_debounce_seconds=0)
    persisted_state = await fresh_state_manager.get_state(token)
    assert isinstance(persisted_state, DiskPersistState)
    assert math.isclose(persisted_state.num, 9.5)
    await fresh_state_manager.close()


@pytest.mark.asyncio
async def test_set_state_for_substate_serializes_only_written_states(
    tmp_path, monkeypatch
):
    """Renewal skips serializing unchanged states and leaves absent files absent.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)

    class DiskTreeParent(BaseState):
        value: int = 0

    class DiskTreeFirst(DiskTreeParent):
        value_first: int = 0

    class DiskTreeSecond(DiskTreeParent):
        value_second: int = 0

    state_manager = StateManagerDisk(_write_debounce_seconds=0)
    token = BaseStateToken(ident="client", cls=DiskTreeParent)
    state = await state_manager.get_state(token)
    assert isinstance(state, DiskTreeParent)
    assert len(state.substates) == 2
    state.substates[DiskTreeFirst.get_name()].value_first = 1  # pyright: ignore [reportAttributeAccessIssue]

    written: list[type[BaseState]] = []
    serialize = BaseStateToken.serialize

    def recording_serialize(substate: BaseState) -> bytes:
        written.append(type(substate))
        return serialize(substate)

    with monkeypatch.context() as patch:
        patch.setattr(BaseStateToken, "serialize", staticmethod(recording_serialize))
        await state_manager.set_state_for_substate(token, state)

    assert written == [DiskTreeFirst]
    assert list(tmp_path.iterdir()) == [
        state_manager.token_path(token.with_cls(DiskTreeFirst))
    ]
    await state_manager.close()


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
async def test_states_from_disk_recompute_cached_vars(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    env_mode: Env,
    hot_reload: bool,
    after_reload: list[str],
):
    """Under the dev hot reloader, states read back from disk recompute cached vars.

    A state is only read from disk when it is not in memory, as after a hot
    reload, which may have changed what the computed vars return. The fields
    keep their values. Outside a dev hot reloader the cache is kept.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        env_mode: The mode the app runs in.
        hot_reload: Whether the backend runs under the dev hot reloader.
        after_reload: The cached var value expected after the reload.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    monkeypatch.setenv("REFLEX_ENV_MODE", env_mode.value)
    monkeypatch.setenv(
        environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name, str(hot_reload)
    )
    rows = ["a", "b"]

    class DiskCachedState(BaseState):
        count: int = 0

        @computed_var(cache=True)
        def data(self) -> list[str]:
            """The rows, which a reload can change.

            Returns:
                A copy of the rows.
            """
            return list(rows)

    class DiskCachedChild(DiskCachedState):
        @computed_var(cache=True)
        def child_data(self) -> list[str]:
            """The rows, cached on the substate.

            Returns:
                A copy of the rows.
            """
            return list(rows)

    token = BaseStateToken(ident="client", cls=DiskCachedState)
    state_manager = StateManagerDisk(_write_debounce_seconds=0)
    async with state_manager.modify_state(token) as state:
        assert isinstance(state, DiskCachedState)
        state.count = 99
        child = await state.get_state(DiskCachedChild)
        assert (state.data, child.child_data) == (["a", "b"], ["a", "b"])
    rows[:] = ["a"]
    # A state still in memory keeps its cached values.
    assert await state_manager.get_state(token) is state
    assert state.data == ["a", "b"]
    await state_manager.close()

    reloaded_state_manager = StateManagerDisk(_write_debounce_seconds=0)
    state = await reloaded_state_manager.get_state(token)
    assert isinstance(state, DiskCachedState)
    child = await state.get_state(DiskCachedChild)
    assert (state.count, state.data, child.child_data) == (
        99,
        after_reload,
        after_reload,
    )
    await reloaded_state_manager.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("write_debounce_seconds", [0, 60])
async def test_modify_exception_persists_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write_debounce_seconds: int
):
    """Keep the writes of a handler that raises, like the other state managers.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        write_debounce_seconds: The debounce interval under test.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=write_debounce_seconds)
    token = BaseStateToken(ident="client", cls=DiskPersistState)

    with pytest.raises(RuntimeError, match=r"^handler failed$"):
        async with state_manager.modify_state(token) as state:
            assert isinstance(state, DiskPersistState)
            state.num = 1.5
            msg = "handler failed"
            raise RuntimeError(msg)

    await state_manager.close()

    # A manager that starts from the directory alone must see the write.
    fresh_state_manager = StateManagerDisk(_write_debounce_seconds=0)
    persisted_state = await fresh_state_manager.get_state(token)
    assert isinstance(persisted_state, DiskPersistState)
    assert math.isclose(persisted_state.num, 1.5)
    await fresh_state_manager.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("write_debounce_seconds", [0, 60])
async def test_modify_cancelled_persists_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write_debounce_seconds: int
):
    """Keep mutations and cancellation cleanup visible to the next read from disk.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        write_debounce_seconds: The debounce interval under test.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=write_debounce_seconds)
    token = BaseStateToken(ident="client", cls=DiskFailureRoot)
    started = asyncio.Event()

    async def modify():
        """Mutate state before cancellation and again during handler cleanup."""
        async with state_manager.modify_state(token) as state:
            assert isinstance(state, DiskFailureRoot)
            state.num = 1.0
            child = state.substates[DiskFailureChild.get_name()]
            assert isinstance(child, DiskFailureChild)
            child.child_value = "cancelled"
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                state.num = 2.0

    task = asyncio.create_task(modify())
    await asyncio.wait_for(started.wait(), timeout=5)
    task.cancel("superseded")
    with pytest.raises(asyncio.CancelledError, match=r"^superseded$"):
        await task

    await state_manager.close()

    # A manager that starts from the directory alone must see the whole tree.
    fresh_state_manager = StateManagerDisk(_write_debounce_seconds=0)
    persisted_state = await fresh_state_manager.get_state(token)
    assert isinstance(persisted_state, DiskFailureRoot)
    assert math.isclose(persisted_state.num, 2.0)
    persisted_child = persisted_state.substates[DiskFailureChild.get_name()]
    assert isinstance(persisted_child, DiskFailureChild)
    assert persisted_child.child_value == "cancelled"
    await fresh_state_manager.close()


@pytest.mark.asyncio
async def test_repeated_cancellation_waits_for_state_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Keep the state lock until a repeatedly cancelled handler finishes saving.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=0)
    token = BaseStateToken(ident="client", cls=DiskPersistState)
    started = asyncio.Event()
    saving = asyncio.Event()
    release_save = asyncio.Event()
    original_set_state = state_manager.set_state

    async def save(*args, **kwargs):
        """Pause the state write while the handler is cancelled again.

        Args:
            args: The positional arguments for the real set_state.
            kwargs: The keyword arguments for the real set_state.
        """
        saving.set()
        await release_save.wait()
        await original_set_state(*args, **kwargs)

    monkeypatch.setattr(state_manager, "set_state", save)

    async def modify():
        """Mutate state and suspend until superseded."""
        async with state_manager.modify_state(token) as state:
            assert isinstance(state, DiskPersistState)
            state.num = 1.5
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
        # Neither the save nor the lock may be abandoned to the new cancellation.
        assert not task.done()
        assert state_manager._is_locked(token)
        release_save.set()
        with pytest.raises(asyncio.CancelledError, match=r"^superseded$"):
            await task
        assert not state_manager._is_locked(token)
    finally:
        release_save.set()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    await state_manager.close()


class _FailingWriter:
    """A file whose writes fail, as when the disk fills or the process dies mid-write."""

    def __init__(self, file):
        """Wrap an open file.

        Args:
            file: The file to wrap.
        """
        self._file = file

    def __getattr__(self, name: str):
        """Delegate everything but write to the wrapped file.

        Args:
            name: The attribute name.

        Returns:
            The wrapped file's attribute.
        """
        return getattr(self._file, name)

    def __enter__(self):
        """Enter the context.

        Returns:
            This wrapper.
        """
        return self

    def __exit__(self, *exc):
        """Close the wrapped file.

        Args:
            exc: The exception info, if any.
        """
        self._file.close()

    def write(self, data: bytes):
        """Fail the write after the file was opened.

        Args:
            data: The bytes that would have been written.

        Raises:
            OSError: Always.
        """
        msg = "disk full"
        raise OSError(msg)


@pytest.mark.asyncio
async def test_failed_write_keeps_committed_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A write that fails after opening its file leaves the committed state intact.

    Writing the file in place truncated it on open, so a failed write left it empty.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=0)
    token = BaseStateToken(ident="client", cls=DiskPersistState)

    async with state_manager.modify_state(token) as state:
        assert isinstance(state, DiskPersistState)
        state.num = 3.5

    target = state_manager.token_path(token)
    committed = await asyncio.to_thread(target.read_bytes)

    real_open = io.open

    def failing_open(file, mode="r", *args, **kwargs):
        """Open a file whose writes fail.

        Args:
            file: The file to open.
            mode: The open mode.
            *args: Other positional arguments for open.
            **kwargs: Other keyword arguments for open.

        Returns:
            The opened file, wrapped to fail writes when opened for writing.
        """
        opened = real_open(file, mode, *args, **kwargs)
        return _FailingWriter(opened) if set(mode) & set("wxa+") else opened

    monkeypatch.setattr(io, "open", failing_open)
    with pytest.raises(OSError, match=r"^disk full$"):
        async with state_manager.modify_state(token) as state:
            assert isinstance(state, DiskPersistState)
            state.num = 9.0
    monkeypatch.undo()

    assert await asyncio.to_thread(target.read_bytes) == committed
    assert sorted(p.name for p in tmp_path.iterdir()) == [target.name]  # noqa: ASYNC240
    await state_manager.close()


@pytest.mark.asyncio
async def test_purge_expired_states_cleans_abandoned_tmp_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Expired abandoned .tmp files are purged while fresh ones are kept.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    stale_tmp = tmp_path / ".stale.pkl.tmp"
    fresh_tmp = tmp_path / ".fresh.pkl.tmp"
    await asyncio.to_thread(stale_tmp.write_bytes, b"stale")
    await asyncio.to_thread(fresh_tmp.write_bytes, b"fresh")

    old_time = time.time() - 120
    await asyncio.to_thread(os.utime, stale_tmp, (old_time, old_time))

    state_manager = StateManagerDisk(_write_debounce_seconds=0, token_expiration=60)
    await state_manager.close()

    assert not await asyncio.to_thread(stale_tmp.exists)
    assert await asyncio.to_thread(fresh_tmp.exists)
