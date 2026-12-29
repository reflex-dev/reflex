"""Tests for the disk state manager."""

import asyncio
import builtins
import contextlib
import contextvars
import io
import logging
import math
import os
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from reflex_base.constants import Env
from reflex_base.environment import environment
from reflex_base.state.token import BaseStateToken, StateToken
from reflex_base.utils.exceptions import StateSchemaMismatchError
from reflex_base.vars.base import computed_var

from reflex.istate.manager import disk
from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.storage import LocalStorage
from reflex.state import BaseState
from reflex.utils import prerequisites

_reader = contextvars.ContextVar("_reader", default="nobody")


class DiskPersistState(BaseState):
    """A state for testing disk persistence."""

    num: float = 3.15


class RestoreNeedsMissingFile:
    """A stored value whose restore fails on a file that is gone."""

    def __init__(self):
        """Hold some state, so that unpickling restores it."""
        self.value = 1

    def __setstate__(self, state: dict):
        """Fail as a restore that opens a removed file does.

        Args:
            state: The pickled attributes.

        Raises:
            FileNotFoundError: Always.
        """
        msg = "gone"
        raise FileNotFoundError(msg)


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
    """A second substate with an independent disk file."""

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
    sibling_mtime = sibling_path.stat().st_mtime
    os.utime(child_path, (sibling_mtime, sibling_mtime))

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


async def test_disk_session_renewal_is_throttled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, disk_clock: list[float]
):
    """Renew the persisted tree at intervals instead of on each state save."""
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(token_expiration=100, _write_debounce_seconds=0)
    token = BaseStateToken(ident="renewal-throttle", cls=DiskFailureRoot)
    state = await manager.get_state(token)
    session_files = manager._session_files
    renewals: list[StateToken] = []

    def record_renewal(candidate: StateToken) -> list[Path]:
        renewals.append(candidate)
        return session_files(candidate)

    monkeypatch.setattr(manager, "_session_files", record_renewal)

    state.num = 1
    await manager.set_state(token, state)
    assert renewals == [token]

    disk_clock[0] += 1
    state.num = 2
    await manager.set_state(token, state)
    assert renewals == [token]

    disk_clock[0] += 9
    state.num = 3
    await manager.set_state(token, state)
    assert renewals == [token, token]

    await manager.close()


async def test_disk_debounced_write_renews_before_session_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, disk_clock: list[float]
):
    """Renew siblings before a queued write can outlive their shared deadline."""
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(token_expiration=100, _write_debounce_seconds=0)
    token = BaseStateToken(ident="renewal-debounce", cls=DiskFailureRoot)
    state = await manager.get_state(token)
    state.num = 1
    sibling = await state.get_state(DiskFailureSibling)
    sibling.sibling_value = "saved"
    await manager.set_state(token, state)

    sibling_token = token.with_cls(DiskFailureSibling)
    sibling_path = manager.token_path(sibling_token)
    os.utime(sibling_path, (1000, 1000))
    manager._write_debounce_seconds = 20
    disk_clock[0] = 1080

    state.num = 2
    await manager.set_state(token, state)
    assert sibling_path.stat().st_mtime == 1080

    await manager.close()
    assert sibling_path.stat().st_mtime == 1080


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


def _pause_disk_write(
    monkeypatch: pytest.MonkeyPatch, target: Path
) -> tuple[asyncio.Event, Event]:
    """Hold a real disk write until the test releases the worker thread.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        target: The state file to pause before writing.

    Returns:
        Events that signal the start of the write and release the worker.
    """
    started = asyncio.Event()
    release = Event()
    loop = asyncio.get_running_loop()
    atomic_write = disk._atomic_write_bytes

    def write(path: Path, data: bytes) -> None:
        """Pause the target write and pass all writes through to disk.

        Args:
            path: Destination path.
            data: Serialized state.
        """
        if path == target:
            loop.call_soon_threadsafe(started.set)
            assert release.wait(timeout=15)
        atomic_write(path, data)

    monkeypatch.setattr(disk, "_atomic_write_bytes", write)
    return started, release


@pytest.mark.parametrize("enqueue_update", [False, True])
async def test_close_waits_for_an_in_flight_disk_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    enqueue_update: bool,
):
    """Reload all writes after shutdown starts during a real disk write.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        enqueue_update: Whether to queue another update during the write.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(_write_debounce_seconds=0.001)
    token = BaseStateToken(ident="client", cls=DiskFailureRoot)
    pending_token = StateToken(ident="queued", cls=int)
    started, release_write = _pause_disk_write(monkeypatch, manager.token_path(token))
    async with manager.modify_state(token) as state:
        assert isinstance(state, DiskFailureRoot)
        state.num = 42.0
        child = state.substates[DiskFailureChild.get_name()]
        assert isinstance(child, DiskFailureChild)
        child.child_value = "persisted with the root"

    await asyncio.wait_for(started.wait(), timeout=5)
    if enqueue_update:
        await manager.set_state(pending_token, 7)
    close = asyncio.create_task(manager.close())
    try:
        await asyncio.sleep(0)
        assert not close.done()
    finally:
        release_write.set()
        await asyncio.wait_for(close, timeout=5)

    reader = StateManagerDisk()
    restored = await reader.get_state(token)
    assert isinstance(restored, DiskFailureRoot)
    assert math.isclose(restored.num, 42.0, rel_tol=0.0)
    child = restored.substates[DiskFailureChild.get_name()]
    assert isinstance(child, DiskFailureChild)
    assert child.child_value == "persisted with the root"
    if enqueue_update:
        assert await reader.get_state(pending_token) == 7
    await reader.close()


def test_close_drains_slow_writes_before_loop_teardown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Even a flush longer than five seconds must survive loop teardown.

    Args:
        tmp_path: Isolated state directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(_write_debounce_seconds=60)
    tokens = [StateToken(ident=f"client{i}", cls=int) for i in range(8)]

    async def save_and_close():
        """Keep the first write blocked past the former shutdown deadline."""
        started, release = _pause_disk_write(monkeypatch, manager.token_path(tokens[0]))
        for i, token in enumerate(tokens):
            await manager.set_state(token, i)
        close = asyncio.create_task(manager.close())
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            # Jump the loop clock an hour ahead, so any deadline in close() is due.
            loop = asyncio.get_running_loop()
            now = loop.time
            monkeypatch.setattr(loop, "time", lambda: now() + 3600)
            for _ in range(10):
                await asyncio.sleep(0)
            assert not close.done()
        finally:
            release.set()
            await asyncio.wait_for(close, timeout=5)

    asyncio.run(save_and_close())
    for i, token in enumerate(tokens):
        assert manager.token_path(token).read_bytes() == token.serialize(i)


async def test_cancelled_close_keeps_disk_writes_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Cancelling shutdown must not let a newer write overtake an older one.

    Args:
        tmp_path: Isolated state directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    started = asyncio.Event()
    release = Event()
    loop = asyncio.get_running_loop()
    atomic_write = disk._atomic_write_bytes
    token = StateToken(ident="client", cls=int)

    def pause_first_write(path: Path, data: bytes) -> None:
        """Pause the first save while allowing any later save to reach disk.

        Args:
            path: Destination path.
            data: Serialized state.
        """
        if data == token.serialize(1):
            loop.call_soon_threadsafe(started.set)
            assert release.wait(timeout=10)
        atomic_write(path, data)

    monkeypatch.setattr(disk, "_atomic_write_bytes", pause_first_write)
    manager = StateManagerDisk(_write_debounce_seconds=0.001)
    await manager.set_state(token, 1)
    writer = manager._write_queue_task
    assert writer is not None
    await asyncio.wait_for(started.wait(), timeout=5)
    close = asyncio.create_task(manager.close())
    try:
        await asyncio.wait_for(manager._write_queue_stop.wait(), timeout=1)
        assert not manager._state_manager_lock.locked()
        close.cancel()
        done, _ = await asyncio.wait({close}, timeout=1)
        assert done == {close}
        assert close.cancelled()
        await manager.set_state(token, 2)
        assert manager._write_queue_task is writer
    finally:
        release.set()
        await asyncio.gather(close, writer, return_exceptions=True)
        await manager.close()
    assert await StateManagerDisk().get_state(token) == 2


async def test_close_flushes_other_tokens_after_a_write_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A failed write must not discard another client's pending state.

    Args:
        tmp_path: Isolated state directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(_write_debounce_seconds=60)
    tokens = [StateToken(ident=f"client{i}", cls=int) for i in range(6)]
    paths = [manager.token_path(token) for token in tokens]
    errors = {
        paths[0]: TimeoutError("first write timed out"),
        paths[3]: OSError("disk full"),
    }
    attempts = []
    atomic_write = disk._atomic_write_bytes

    def write(path: Path, data: bytes) -> None:
        """Fail two writes and persist the rest.

        Args:
            path: Destination path.
            data: Serialized state.

        Raises:
            OSError: For either of the two failing tokens.
        """
        attempts.append(path)
        if path in errors:
            raise errors[path]
        atomic_write(path, data)

    monkeypatch.setattr(disk, "_atomic_write_bytes", write)
    for i, token in enumerate(tokens):
        await manager.set_state(token, i)

    with pytest.raises(TimeoutError, match=r"^first write timed out$"):
        await manager.close()
    assert attempts == paths
    for i, path in enumerate(paths):
        if path not in errors:
            assert path.read_bytes() == tokens[i].serialize(i)


@pytest.mark.parametrize("fail_root", [True, False], ids=["root", "sibling"])
async def test_close_flushes_substates_after_a_write_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail_root: bool
):
    """A failed root or sibling write must not discard a healthy substate.

    Args:
        tmp_path: Isolated state directory.
        monkeypatch: The pytest monkeypatch fixture.
        fail_root: Whether to block the root file or the first child's file.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(_write_debounce_seconds=60)
    token = BaseStateToken(ident="client", cls=DiskFailureRoot)
    async with manager.modify_state(token) as state:
        assert isinstance(state, DiskFailureRoot)
        state.num = 42.0
        child = state.substates[DiskFailureChild.get_name()]
        sibling = state.substates[DiskFailureSibling.get_name()]
        assert isinstance(child, DiskFailureChild)
        assert isinstance(sibling, DiskFailureSibling)
        child.child_value = "first"
        sibling.sibling_value = "second"
        # Substate discovery order is unspecified. Write the healthy file last.
        state.substates[sibling.get_name()] = state.substates.pop(sibling.get_name())

    broken = token if fail_root else token.with_cls(DiskFailureChild)
    manager.token_path(broken).mkdir(parents=True)
    write = Mock(wraps=disk._atomic_write_bytes)
    monkeypatch.setattr(disk, "_atomic_write_bytes", write)
    with pytest.raises(OSError):
        await manager.close()
    assert [call.args[0] for call in write.call_args_list] == [
        manager.token_path(token.with_cls(cls))
        for cls in (DiskFailureRoot, DiskFailureChild, DiskFailureSibling)
    ]
    saved = await StateManagerDisk().load_state(token.with_cls(DiskFailureSibling))
    assert isinstance(saved, DiskFailureSibling)
    assert saved.sibling_value == "second"


async def test_close_flushes_updates_queued_during_final_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A second save during the shutdown flush is persisted before close returns.

    Args:
        tmp_path: The state directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(_write_debounce_seconds=60)
    token = StateToken(ident="client", cls=int)
    write = manager.set_state_for_substate

    async def write_and_update(self, current, state):
        """Queue a newer state while close flushes the first write.

        Args:
            self: Disk manager receiving the queued update.
            current: Token identifying the state being written.
            state: Value to persist.
        """
        await write(current, state)
        if state == 1:
            await self.set_state(current, 2)

    monkeypatch.setattr(StateManagerDisk, "set_state_for_substate", write_and_update)
    await manager.set_state(token, 1)
    await manager.close()
    assert manager._write_queue == {}
    assert await StateManagerDisk().get_state(token) == 2


@pytest.mark.parametrize("cancel_close", [False, True])
async def test_close_and_writer_cancelled_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel_close: bool
):
    """Only cancellation of the caller propagates through shutdown.

    Args:
        tmp_path: Isolated state directory.
        monkeypatch: The pytest monkeypatch fixture.
        cancel_close: Whether shutdown is cancelled along with the writer.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(_write_debounce_seconds=60)
    token = StateToken(ident="client", cls=int)
    await manager.set_state(token, 42)
    writer = manager._write_queue_task
    assert writer is not None
    close = asyncio.create_task(manager.close())
    # Cancel the real writer while it is still waiting on the debounce timer.
    await asyncio.sleep(0)
    assert manager._write_queue_stop.is_set()
    writer.cancel()
    if cancel_close:
        close.cancel()
    _, pending = await asyncio.wait({close, writer}, timeout=5)
    assert not pending
    assert writer.cancelled()
    assert close.cancelled() is cancel_close
    if not cancel_close:
        close.result()
    await manager.close()
    assert manager._write_queue_task is None
    assert await StateManagerDisk().get_state(token) == 42


def test_disk_manager_can_restart_its_writer_in_another_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A reopened manager can flush writes from a new event loop.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(_write_debounce_seconds=60)
    token = StateToken(ident="client", cls=int)

    async def save_and_close(value: int):
        """Queue a value and flush it when the manager closes.

        Args:
            value: The value to persist.
        """
        await manager.set_state(token, value)
        await manager.close()

    asyncio.run(save_and_close(1))
    asyncio.run(save_and_close(2))
    assert asyncio.run(StateManagerDisk().get_state(token)) == 2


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
async def test_state_files_are_not_touched_on_the_event_loop(
    tmp_path: Path, monkeypatch, token: str
):
    """Reading and writing state files must happen in a worker thread.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        token: A token.
    """
    monkeypatch.chdir(tmp_path)
    loop_thread = threading.get_ident()
    on_loop: list[tuple[str, str]] = []

    def _watch(module, name: str):
        original = getattr(module, name)

        def wrapper(path, *args, **kwargs):
            if threading.get_ident() == loop_thread and str(path).startswith(
                str(tmp_path)
            ):
                on_loop.append((name, str(path)))
            return original(path, *args, **kwargs)

        monkeypatch.setattr(module, name, wrapper)

    class Root(BaseState):
        pass

    class Child(Root):
        num: int = 0

    # Construction creates the directory synchronously; that is startup work.
    writer, reader = StateManagerDisk(), StateManagerDisk()
    for module, name in ((io, "open"), (builtins, "open"), (os, "stat"), (os, "mkdir")):
        _watch(module, name)

    bs_token = BaseStateToken(ident=token, cls=Root)
    async with writer.modify_state(bs_token) as root:
        (await root.get_state(Child)).num = 1
    await writer.close()

    root = await reader.get_state(bs_token)
    assert (await root.get_state(Child)).num == 1
    await reader.close()

    assert on_loop == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "state_token",
    [
        BaseStateToken(ident="client", cls=DiskPersistState),
        StateToken(ident="client", cls=dict),
    ],
    ids=["base_state", "plain"],
)
async def test_get_state_keeps_state_cached_during_its_disk_read(
    tmp_path: Path, monkeypatch, state_token: StateToken
):
    """A get_state that missed the cache must not replace a state cached meanwhile.

    The disk read yields to the event loop, so an unlocked reader can finish
    after a locked modify_state has cached and changed the same state.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        state_token: The token under test.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=60)
    reader_parked = asyncio.Event()
    release_reader = asyncio.Event()

    def gate(load):
        async def gated_load(*args):
            loaded = await load(*args)
            if asyncio.current_task() is reader:
                # Hold the reader inside its disk read while the locked modify runs.
                reader_parked.set()
                await release_reader.wait()
            return loaded

        return gated_load

    for name in ("load_state", "_load_states"):
        monkeypatch.setattr(state_manager, name, gate(getattr(state_manager, name)))
    reader = asyncio.create_task(state_manager.get_state(state_token))
    # Only bounds a hang if get_state stops reading through these methods.
    await asyncio.wait_for(reader_parked.wait(), timeout=30)

    async with state_manager.modify_state(state_token) as state:
        pass
    release_reader.set()

    # The reader drops its stale copy, so the modified instance stays cached.
    assert await reader is state
    assert state_manager.states[state_token.cache_key] is state
    await state_manager.close()


@pytest.mark.asyncio
async def test_get_state_reads_a_state_tree_in_one_worker_call(
    tmp_path: Path, monkeypatch, token: str
):
    """An uncached get_state hands every file of the state tree to one worker call.

    A thread pool hop costs more than reading a small state, so a hop per state
    would multiply the cost of a cache miss by the size of the tree.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        token: A token.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)

    class TreeRoot(BaseState):
        pass

    class TreeChild(TreeRoot):
        num: int = 0

    class TreeGrandChild(TreeChild):
        pass

    bs_token = BaseStateToken(ident=token, cls=TreeRoot)
    writer = StateManagerDisk(_write_debounce_seconds=0)
    async with writer.modify_state(bs_token) as root:
        (await root.get_state(TreeChild)).num = 1
    await writer.close()

    reader = StateManagerDisk(_write_debounce_seconds=0)
    run_read = reader._run_read
    worker_calls = []

    async def counting_run_read(read):
        worker_calls.append(read)
        return await run_read(read)

    monkeypatch.setattr(reader, "_run_read", counting_run_read)
    root = await reader.get_state(bs_token)

    assert len(worker_calls) == 1
    child = await root.get_state(TreeChild)
    grandchild = await root.get_state(TreeGrandChild)
    assert child.num == 1
    assert child.parent_state is root
    assert grandchild.parent_state is child
    await reader.close()


@pytest.mark.asyncio
async def test_populate_substates_loads_stored_substates(
    tmp_path: Path, monkeypatch, token: str
):
    """populate_substates fills a fresh tree's substates from disk in one worker call.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        token: A token.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)

    class PopulateRoot(BaseState):
        pass

    class PopulateChild(PopulateRoot):
        num: int = 0

    class PopulateGrandChild(PopulateChild):
        label: str = ""

    bs_token = BaseStateToken(ident=token, cls=PopulateRoot)
    writer = StateManagerDisk(_write_debounce_seconds=0)
    async with writer.modify_state(bs_token) as root:
        (await root.get_state(PopulateChild)).num = 1
        (await root.get_state(PopulateGrandChild)).label = "stored"
    await writer.close()

    reader = StateManagerDisk(_write_debounce_seconds=0)
    run_read = reader._run_read
    worker_calls = []

    async def counting_run_read(read):
        worker_calls.append(read)
        return await run_read(read)

    monkeypatch.setattr(reader, "_run_read", counting_run_read)
    root = PopulateRoot(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    await reader.populate_substates(bs_token, root, root)

    assert len(worker_calls) == 1
    child = await root.get_state(PopulateChild)
    grandchild = await root.get_state(PopulateGrandChild)
    assert child.num == 1
    assert grandchild.label == "stored"
    assert child.parent_state is root
    assert grandchild.parent_state is child
    await reader.close()


@pytest.mark.asyncio
async def test_get_state_reads_while_the_default_executor_is_busy(
    tmp_path: Path, monkeypatch, token: str
):
    """A cache miss is read while app code keeps the default executor busy.

    rx.run_in_thread and asyncio.to_thread share the loop's default executor,
    so reading state there would hold the first event of a client behind the
    app's own blocking calls.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        token: A token.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    loop = asyncio.get_running_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=1))

    class BusyRoot(BaseState):
        pass

    class BusyChild(BusyRoot):
        num: int = 0

    bs_token = BaseStateToken(ident=token, cls=BusyRoot)
    writer = StateManagerDisk(_write_debounce_seconds=0)
    async with writer.modify_state(bs_token) as root:
        (await root.get_state(BusyChild)).num = 1
    await writer.close()

    reader = StateManagerDisk(_write_debounce_seconds=0)
    release = threading.Event()
    app_call = loop.run_in_executor(None, release.wait)
    try:
        root = await asyncio.wait_for(reader.get_state(bs_token), timeout=5)
    finally:
        release.set()
        await app_call
        await reader.close()

    assert (await root.get_state(BusyChild)).num == 1


@pytest.mark.asyncio
async def test_reads_run_in_the_callers_context(tmp_path: Path, monkeypatch):
    """A read runs off the loop thread with the context variables of its caller.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    state_manager = StateManagerDisk(_write_debounce_seconds=0)
    loop_thread = threading.get_ident()
    _reader.set("caller")

    seen = await state_manager._run_read(
        lambda: (_reader.get(), threading.get_ident() == loop_thread)
    )
    await state_manager.close()

    assert seen == ("caller", False)


@pytest.mark.asyncio
async def test_close_stops_the_reader_threads(tmp_path: Path, monkeypatch, token: str):
    """close() ends the threads that read state files, and a later read still works.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        token: A token.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)

    class ClosedReaderState(BaseState):
        num: int = 0

    def reader_threads() -> set[threading.Thread]:
        return {
            thread
            for thread in threading.enumerate()
            if thread.name.startswith("reflex-disk-state")
        }

    bs_token = BaseStateToken(ident=token, cls=ClosedReaderState)
    before = reader_threads()
    state_manager = StateManagerDisk(_write_debounce_seconds=0)
    async with state_manager.modify_state(bs_token) as state:
        state.num = 1
    started = reader_threads() - before
    assert len(started) == 1

    await state_manager.close()
    for thread in started:
        await asyncio.to_thread(thread.join, 5)
    assert [thread.is_alive() for thread in started] == [False]

    state_manager.states.clear()
    stored = await state_manager.get_state(bs_token)
    assert isinstance(stored, ClosedReaderState)
    assert stored.num == 1
    await state_manager.close()


@pytest.mark.asyncio
async def test_set_state_recreates_a_removed_states_directory(
    tmp_path: Path, monkeypatch, token: str
):
    """A write after the states directory was removed recreates it.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        token: A token.
    """
    states_dir = tmp_path / "states"
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: states_dir)

    class RemovedDirState(BaseState):
        num: int = 0

    bs_token = BaseStateToken(ident=token, cls=RemovedDirState)
    state_manager = StateManagerDisk(_write_debounce_seconds=0)
    async with state_manager.modify_state(bs_token) as state:
        state.num = 1
    shutil.rmtree(states_dir)

    async with state_manager.modify_state(bs_token) as state:
        state.num = 2
    await state_manager.close()

    assert [path.name for path in states_dir.iterdir()] == [
        state_manager.token_path(bs_token).name
    ]
    reader = StateManagerDisk(_write_debounce_seconds=0)
    stored = await reader.get_state(bs_token)
    assert isinstance(stored, RemovedDirState)
    assert stored.num == 2
    await reader.close()


@pytest.mark.asyncio
async def test_get_state_logs_a_stored_state_it_cannot_read(
    tmp_path: Path, monkeypatch, caplog: pytest.LogCaptureFixture, token: str
):
    """A state file that fails to load is logged and replaced by a fresh state.

    A token with nothing stored is the normal case for a new client and logs
    nothing.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
        token: A token.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)

    class UnreadableState(BaseState):
        num: int = 0

    bs_token = BaseStateToken(ident=token, cls=UnreadableState)
    writer = StateManagerDisk(_write_debounce_seconds=0)
    async with writer.modify_state(bs_token) as state:
        state.num = 1
    await writer.close()
    state_file = writer.token_path(bs_token)
    state_file.write_bytes(b"not a pickle")
    with pytest.raises(StateSchemaMismatchError) as unreadable:
        bs_token.deserialize(data=b"not a pickle")

    reader = StateManagerDisk(_write_debounce_seconds=0)
    with caplog.at_level(logging.DEBUG, logger=disk.__name__):
        stored = await reader.get_state(bs_token)
        new_client = await reader.get_state(
            BaseStateToken(ident=f"{token}-new", cls=UnreadableState)
        )
    await reader.close()

    assert isinstance(stored, UnreadableState)
    assert stored.num == 0
    assert isinstance(new_client, UnreadableState)
    assert [
        (record.levelno, record.getMessage())
        for record in caplog.records
        if record.name == disk.__name__
    ] == [
        (
            logging.DEBUG,
            f"Could not load the state stored in {state_file}: {unreadable.value!r}",
        )
    ]


@pytest.mark.asyncio
async def test_get_state_logs_a_restore_that_misses_a_file(
    tmp_path: Path, monkeypatch, caplog: pytest.LogCaptureFixture, token: str
):
    """A FileNotFoundError from unpickling is logged, unlike a missing state file.

    Args:
        tmp_path: A temporary directory.
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
        token: A token.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    plain_token = StateToken(ident=token, cls=RestoreNeedsMissingFile)
    writer = StateManagerDisk(_write_debounce_seconds=0)
    await writer.set_state(plain_token, RestoreNeedsMissingFile())
    await writer.close()

    reader = StateManagerDisk(_write_debounce_seconds=0)
    with caplog.at_level(logging.DEBUG, logger=disk.__name__):
        restored = await reader.get_state(plain_token)
    await reader.close()

    state_file = reader.token_path(plain_token)
    assert isinstance(restored, RestoreNeedsMissingFile)
    assert [
        (record.levelno, record.getMessage())
        for record in caplog.records
        if record.name == disk.__name__
    ] == [
        (
            logging.DEBUG,
            f"Could not load the state stored in {state_file}: {FileNotFoundError('gone')!r}",
        )
    ]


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


class DiskCartState(BaseState):
    """A cart with a client-side preference and server-side data."""

    sort: str = LocalStorage("")
    items: int = 0


@pytest.mark.asyncio
async def test_hydration_only_renews_a_saved_cart(tmp_path, monkeypatch):
    """Snapshot reads leave an unused cart absent, but writes enable renewal.

    Args:
        tmp_path: Isolated state directory.
        monkeypatch: Redirect disk writes to the test directory.
    """
    monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
    manager = StateManagerDisk(_write_debounce_seconds=0)
    token = BaseStateToken(ident="cart", cls=DiskCartState)
    path = manager.token_path(token)
    try:
        for _ in range(2):
            async with manager.modify_state(token) as cart:
                cart._reset_client_storage()
                cart._clean()
                cart.dict()
        assert not path.exists()

        async with manager.modify_state(token) as cart:
            assert isinstance(cart, DiskCartState)
            cart.items = 3
        os.utime(path, (1, 1))
        async with manager.modify_state(token) as cart:
            cart._reset_client_storage()
            assert isinstance(cart, DiskCartState)
            assert cart.items == 3
        assert path.stat().st_mtime > 1
    finally:
        await manager.close()
