"""A state manager that stores states on disk."""

import asyncio
import contextlib
import dataclasses
import functools
import logging
import os
import threading
import time
from _thread import LockType
from collections.abc import AsyncIterator, Iterable, Iterator
from hashlib import md5
from pathlib import Path
from typing import Any, Generic, cast
from uuid import uuid4

from reflex_base.environment import state_manager_disk_debounce
from reflex_base.state.token import TOKEN_TYPE, BaseStateToken, StateToken
from typing_extensions import Unpack, override

from reflex.istate.manager import (
    StateManager,
    StateModificationContext,
    _default_token_expiration,
    _dev_hot_reload_active,
    _drop_cached_var_values,
    _release_state_tree,
    _save_after_failure,
    _session_state_keys,
    _SessionRenewals,
)
from reflex.state import BaseState
from reflex.utils import path_ops, prerequisites
from reflex.utils.misc import run_in_thread

logger = logging.getLogger(__name__)


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    """Atomically write bytes to ``target`` via a sibling temp file and ``os.replace``.

    Writing in place with ``Path.write_bytes()`` truncates the existing file
    first, which can wipe committed state if the process crashes mid-write.
    There is no fsync: ``reflex run`` clears the states directory on start, so
    a file only has to survive a crash of the process, not of the machine.

    Args:
        target: Destination file path.
        data: Serialized bytes to persist.
    """
    tmp_path = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        with tmp_path.open("xb") as tmp_file:
            tmp_file.write(data)
        tmp_path.replace(target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


@dataclasses.dataclass
class QueueItem(Generic[TOKEN_TYPE]):
    """An item in the write queue."""

    token: StateToken[TOKEN_TYPE]
    state: TOKEN_TYPE
    timestamp: float


def _mark_state_tree_touched(state: BaseState) -> None:
    """Mark a state and all of its substates as touched.

    Args:
        state: The root of the state tree to mark.
    """
    state._was_touched = True
    for substate in state.substates.values():
        _mark_state_tree_touched(substate)


def _mark_replacement_state_touched(cached_state: object, state: object) -> None:
    """Mark a state tree as touched when it replaces the cached instance.

    A state instance not obtained from get_state carries no touched tracking,
    so mark the whole tree touched to ensure it gets persisted.

    Args:
        cached_state: The instance currently cached for the token, if any.
        state: The instance supplied to set_state.
    """
    if state is not cached_state and isinstance(state, BaseState):
        _mark_state_tree_touched(state)


@dataclasses.dataclass
class StateManagerDisk(StateManager):
    """A state manager that stores states on disk."""

    # The mapping of client ids to states.
    states: dict[str, Any] = dataclasses.field(default_factory=dict)

    # The mutex ensures the dict of mutexes is updated exclusively
    _state_manager_lock: asyncio.Lock = dataclasses.field(default_factory=asyncio.Lock)

    # The dict of mutexes for each client
    _states_locks: dict[str, asyncio.Lock] = dataclasses.field(
        default_factory=dict,
        init=False,
    )

    # The token expiration time (s).
    token_expiration: int = dataclasses.field(default_factory=_default_token_expiration)

    # Last time and token for each touched cache key.
    _token_last_touched: dict[str, tuple[float, StateToken]] = dataclasses.field(
        default_factory=dict,
        init=False,
    )

    # Pending writes
    _write_queue: dict[StateToken, QueueItem] = dataclasses.field(
        default_factory=dict,
        init=False,
    )
    _write_queue_task: asyncio.Task | None = None
    _write_debounce_seconds: float = dataclasses.field(
        default_factory=lambda: state_manager_disk_debounce().total_seconds()
    )
    # Whether states read from disk drop their cached var values.
    _drop_stale_cached_vars: bool = dataclasses.field(
        default_factory=_dev_hot_reload_active, init=False
    )

    # Earliest time.monotonic() at which a state file on disk can expire.
    _next_disk_purge: float = dataclasses.field(default=0.0, init=False)
    # Token expiration used to compute _next_disk_purge.
    _disk_purge_token_expiration: int = dataclasses.field(default=0, init=False)
    # Serialize file updates with deletion of files that are still expired.
    _state_files_lock: LockType = dataclasses.field(
        default_factory=threading.Lock, init=False
    )
    # When the files of each session last got a new deadline (wall clock).
    _session_renewals: _SessionRenewals = dataclasses.field(
        default_factory=_SessionRenewals, init=False
    )

    def __post_init__(self):
        """Create a new state manager."""
        path_ops.mkdir(self.states_directory)

        self._disk_purge_token_expiration, self._next_disk_purge = (
            self._purge_expired_states()
        )

    @functools.cached_property
    def states_directory(self) -> Path:
        """The states directory.

        Resolved once so later cwd changes do not move where states are
        written or purged.

        Returns:
            The absolute states directory.
        """
        return prerequisites.get_states_dir().absolute()

    def _purge_expired_states(
        self, pending_tokens: tuple[StateToken, ...] = ()
    ) -> tuple[int, float]:
        """Purge expired files and find the next possible disk expiration.

        Args:
            pending_tokens: Sessions that still have a queued write.

        Returns:
            The lifetime used and the monotonic time of the next possible
            expiration, capped at one token lifetime from the scan's start so
            newly created files are covered too.
        """
        token_expiration = self.token_expiration
        scan_started = time.monotonic()
        now = time.time()
        next_expiration = now + token_expiration
        pending_files: set[Path] | None = None
        for path in path_ops.ls(self.states_directory):
            if path.suffix not in {".pkl", ".tmp"}:
                continue
            with contextlib.suppress(FileNotFoundError):
                expires_at = path.stat().st_mtime + token_expiration
                if expires_at < now:
                    if pending_files is None:
                        pending_files = {
                            file
                            for token in pending_tokens
                            for file in self._session_files(token)
                        }
                    if path in pending_files:
                        continue
                    with self._state_files_lock:
                        # A save might have renewed the file since the scan saw it.
                        expires_at = path.stat().st_mtime + token_expiration
                        if expires_at < now:
                            path.unlink(missing_ok=True)
                            continue
                next_expiration = min(next_expiration, expires_at)
        return token_expiration, scan_started + next_expiration - now

    async def _maybe_purge_expired_states(self):
        """Scan disk only when a file may expire or the token expiration changed.

        Writes do not invalidate the deadline: a file written after a scan
        started expires after the scan's cap of one token lifetime. The
        deadline is monotonic, so moving the wall clock back cannot defer it.
        """
        if (
            time.monotonic() < self._next_disk_purge
            and self.token_expiration == self._disk_purge_token_expiration
        ):
            return
        (
            self._disk_purge_token_expiration,
            self._next_disk_purge,
        ) = await run_in_thread(
            functools.partial(self._purge_expired_states, tuple(self._write_queue))
        )

    def token_path(self, token: StateToken | str) -> Path:
        """Get the path for a token.

        Args:
            token: The token to get the path for.

        Returns:
            The path for the token.
        """
        return (
            self.states_directory / f"{md5(str(token).encode()).hexdigest()}.pkl"
        ).absolute()

    async def load_state(self, token: StateToken[TOKEN_TYPE]) -> TOKEN_TYPE | None:
        """Load a state object based on the provided token.

        Args:
            token: The token used to identify the state object.

        Returns:
            The loaded state object or None.
        """
        token_path = self.token_path(token)

        if token_path.exists():
            try:
                with token_path.open(mode="rb") as file:
                    return token.deserialize(fp=file)
            except Exception:
                pass
        return None

    async def populate_substates(
        self, token: BaseStateToken, state: BaseState, root_state: BaseState
    ):
        """Populate the substates of a state object.

        Args:
            token: The token used to identify the state object.
            state: The state object to populate.
            root_state: The root state object.
        """
        for substate in state.get_substates():
            substate_token = token.with_cls(substate)

            fresh_instance = await root_state.get_state(substate)
            instance = await self.load_state(substate_token)
            if instance is not None:
                # Ensure all substates exist, even if they weren't serialized previously.
                instance.substates = fresh_instance.substates
                if self._drop_stale_cached_vars:
                    _drop_cached_var_values(instance)
            else:
                instance = fresh_instance
            state.substates[substate.get_name()] = instance
            instance.parent_state = state

            await self.populate_substates(token, instance, root_state)

    @override
    async def get_state(
        self,
        token: StateToken[TOKEN_TYPE],
    ) -> TOKEN_TYPE:
        """Get the state for a token.

        Args:
            token: The token to get the state for.

        Returns:
            The state for the token.
        """
        token = self._coerce_token(token)
        root_state = self.states.get(token.cache_key)
        self._token_last_touched[token.cache_key] = (time.time(), token)
        if root_state is not None:
            # Retrieved state from memory.
            return root_state

        # Deserialize root state from disk.
        if isinstance(token, BaseStateToken):
            # Find the root state
            root_state_cls = token.cls.get_root_state()
            root_state = await self.load_state(token.with_cls(root_state_cls))
            # Create a new root state tree with all substates instantiated.
            fresh_root_state = root_state_cls(_reflex_internal_init=True)
            if root_state is None:
                root_state = fresh_root_state
            elif not isinstance(root_state, BaseState):
                msg = "Deserialized state is not an instance of BaseState, cannot populate substates."
                raise TypeError(msg)
            else:
                # Ensure all substates exist, even if they were not serialized previously.
                root_state.substates = fresh_root_state.substates
                if self._drop_stale_cached_vars:
                    _drop_cached_var_values(root_state)
            await self.populate_substates(token, root_state, root_state)
            self.states[token.cache_key] = root_state
            return cast(TOKEN_TYPE, root_state)
        # For non-BaseState tokens, if the deserialized state is None, we create a new instance using the token's cls.
        state = await self.load_state(token)
        if state is None:
            state = token.cls()
        self.states[token.cache_key] = state
        return cast(TOKEN_TYPE, state)

    async def set_state_for_substate(
        self, token: StateToken[TOKEN_TYPE], substate: TOKEN_TYPE
    ):
        """Set the state for a substate.

        Args:
            token: The token used to identify the state object.
            substate: The substate to set.
        """
        writes: list[tuple[Path, bytes]] = []
        dirty: list[BaseState] = []
        try:
            try:
                for state in _iter_saved_states(token, substate):
                    if token.get_and_reset_touched_state(state):
                        if isinstance(state, BaseState):
                            dirty.append(state)
                        if pickle_state := token.serialize(state):
                            writes.append((
                                self.token_path(token.with_cls(type(state))),
                                pickle_state,
                            ))
            finally:
                # Keep the successfully serialized prefix if a later state fails.
                await self._save_session_files(token, writes)
        except BaseException:
            # A later save must retry any state whose write may not have landed.
            for state in dirty:
                state._was_touched = True
            raise

    def _session_files(self, token: StateToken) -> list[Path]:
        """Find the file paths that share a session deadline.

        Args:
            token: A token identifying the session.

        Returns:
            The paths of all state classes in its tree, if it has one.
        """
        return [self.token_path(key) for key in _session_state_keys(token)]

    async def _save_session_files(
        self, token: StateToken, writes: list[tuple[Path, bytes]]
    ) -> None:
        """Write changed files and keep the session's files on a common deadline.

        A session due a new deadline gets one for all of its files. Until the
        next is due, a written file takes the deadline of the others.

        Args:
            token: A token identifying the session.
            writes: The file paths and serialized states to write.
        """
        now = time.time()
        renewed_at = self._session_renewals.last(token, now, self.token_expiration)
        if renewed_at is None:
            touched, mtime = self._session_files(token), now
        else:
            touched, mtime = [path for path, _ in writes], renewed_at
        if writes or touched:
            await run_in_thread(
                functools.partial(self._save_state_files, writes, touched, mtime)
            )
        if renewed_at is None:
            self._session_renewals.record(token, now, self.token_expiration)

    def _save_state_files(
        self, writes: list[tuple[Path, bytes]], touched: list[Path], mtime: float
    ) -> None:
        """Write changed files, then date files that exist to a common deadline.

        Args:
            writes: The file paths and serialized states to write.
            touched: The paths whose modification time to set, if they exist.
            mtime: The modification time the deadline of those files counts from.
        """
        with self._state_files_lock:
            if writes:
                self.states_directory.mkdir(parents=True, exist_ok=True)
                for path, payload in writes:
                    _atomic_write_bytes(path, payload)
            for path in touched:
                with contextlib.suppress(FileNotFoundError):
                    os.utime(path, (mtime, mtime))

    def _is_locked(self, token: StateToken) -> bool:
        """Check whether a token's lock is currently held.

        Args:
            token: The token to check.

        Returns:
            Whether the token's lock is held.
        """
        state_lock = self._states_locks.get(token.lock_key)
        return state_lock is not None and state_lock.locked()

    def _purge_token(self, token: StateToken):
        """Remove a token from in-memory state bookkeeping.

        Args:
            token: The token to purge.
        """
        self._token_last_touched.pop(token.cache_key, None)
        self._states_locks.pop(token.lock_key, None)
        state = self.states.pop(token.cache_key, None)
        if state is not None and isinstance(token, BaseStateToken):
            _release_state_tree(state)

    async def _process_write_queue_delay(self):
        """Wait for the debounce period before processing the write queue again."""
        now = time.time()
        if self._write_queue:
            # There are still items in the queue, schedule another run.
            next_write_in = max(
                0,
                min(
                    self._write_debounce_seconds - (now - item.timestamp)
                    for item in self._write_queue.values()
                ),
            )
            await asyncio.sleep(next_write_in)
        elif self._write_debounce_seconds > 0:
            # No items left, wait a bit before checking again.
            await asyncio.sleep(self._write_debounce_seconds)
        else:
            # Debounce is disabled, so sleep until the next unlocked token expiration.
            oldest_token_last_touch = min(
                (
                    last_touched
                    for last_touched, token in self._token_last_touched.values()
                    if not self._is_locked(token)
                ),
                default=now,
            )
            next_expiration_in = self.token_expiration - (now - oldest_token_last_touch)
            await asyncio.sleep(next_expiration_in)

    async def _process_write_queue(self):
        """Long running task that checks for states to write to disk.

        Raises:
            asyncio.CancelledError: When the task is cancelled.
        """
        while True:
            try:
                now = time.time()
                # sort the _write_queue by oldest timestamp and exclude items younger than debounce time
                items_to_write = sorted(
                    (
                        item
                        for item in self._write_queue.values()
                        if now - item.timestamp >= self._write_debounce_seconds
                    ),
                    key=lambda item: item.timestamp,
                )
                for item in items_to_write:
                    token = item.token
                    await self.set_state_for_substate(
                        token, self._write_queue.pop(token).state
                    )
                # Purge expired states that are neither locked nor pending a write.
                pending_keys = {token.cache_key for token in self._write_queue}
                for cache_key, (last_touched, token) in list(
                    self._token_last_touched.items()
                ):
                    if (
                        now - last_touched > self.token_expiration
                        and cache_key not in pending_keys
                        and not self._is_locked(token)
                    ):
                        self._purge_token(token)
                await self._maybe_purge_expired_states()
                await self._process_write_queue_delay()
            except asyncio.CancelledError:
                await self._flush_write_queue()
                raise
            except Exception as e:
                logger.error(f"Error processing write queue: {e!r}")
                if e.args == ("cannot schedule new futures after shutdown",):
                    # Event loop is shutdown, nothing else we can really do...
                    return
                await self._process_write_queue_delay()

    async def _flush_write_queue(self):
        """Flush any remaining items in the write queue to disk."""
        outstanding_items = list(self._write_queue.values())
        n_outstanding_items = len(outstanding_items)
        self._write_queue.clear()
        # When the task is cancelled, write all remaining items to disk.
        logger.debug(
            f"StateManagerDisk._flush_write_queue: writing {n_outstanding_items} remaining items to disk"
        )
        for item in outstanding_items:
            await self.set_state_for_substate(
                item.token,
                item.state,
            )
        logger.debug(
            f"StateManagerDisk._flush_write_queue: Finished writing {n_outstanding_items} items"
        )

    async def _schedule_process_write_queue(self):
        """Schedule the write queue processing task if not already running."""
        if self._write_queue_task is None or self._write_queue_task.done():
            async with self._state_manager_lock:
                if self._write_queue_task is None or self._write_queue_task.done():
                    self._write_queue_task = asyncio.create_task(
                        self._process_write_queue(),
                        name="StateManagerDisk|WriteQueueProcessor",
                    )
                    await asyncio.sleep(0)  # Yield to allow the task to start.

    @override
    async def set_state(
        self,
        token: StateToken[TOKEN_TYPE],
        state: TOKEN_TYPE,
        **context: Unpack[StateModificationContext],
    ):
        """Set the state for a token.

        Args:
            token: The token to set the state for.
            state: The state to set.
            context: The state modification context.
        """
        token = self._coerce_token(token)
        _mark_replacement_state_touched(self.states.get(token.cache_key), state)
        self._token_last_touched[token.cache_key] = (time.time(), token)
        if self._write_debounce_seconds > 0:
            # Deferred write to reduce disk IO overhead.
            self.states[token.cache_key] = state
            queued_item = self._write_queue.get(token)
            if queued_item is None:
                self._write_queue[token] = QueueItem(
                    token=token,
                    state=state,
                    timestamp=time.time(),
                )
            else:
                queued_item.state = state
            try:
                if queued_item is None:
                    # Keep persisted siblings alive before the queued write runs.
                    await self._save_session_files(token, [])
            finally:
                await self._schedule_process_write_queue()
            return

        await self.set_state_for_substate(token, state)
        self.states[token.cache_key] = state
        # Ensure the processing task is scheduled to handle expirations and any deferred writes.
        await self._schedule_process_write_queue()

    @override
    @contextlib.asynccontextmanager
    async def modify_state(
        self, token: StateToken[TOKEN_TYPE], **context: Unpack[StateModificationContext]
    ) -> AsyncIterator[TOKEN_TYPE]:
        """Modify the state for a token while holding exclusive lock.

        Saves the state also when the handler raises or is cancelled.

        Args:
            token: The token to modify the state for.
            context: The state modification context.

        Yields:
            The state for the token.
        """
        token = self._coerce_token(token)
        # Disk state manager ignores the substate suffix and always returns the top-level state.
        lock_key = token.lock_key
        if lock_key not in self._states_locks:
            async with self._state_manager_lock:
                if lock_key not in self._states_locks:
                    self._states_locks[lock_key] = asyncio.Lock()

        async with self._states_locks[lock_key]:
            state = await self.get_state(token)
            try:
                yield state
            except (Exception, asyncio.CancelledError):
                # A handler may already have yielded these writes to the client.
                await _save_after_failure(self.set_state(token, state, **context))
                raise
            await self.set_state(token, state, **context)

    async def close(self):
        """Close the state manager, flushing any pending writes to disk."""
        async with self._state_manager_lock:
            if self._write_queue_task:
                self._write_queue_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._write_queue_task
                self._write_queue_task = None
            # Dump unlocked locks.
            for token, lock in tuple(self._states_locks.items()):
                if not lock.locked():
                    self._states_locks.pop(token)


def _iter_saved_states(
    token: StateToken[TOKEN_TYPE], substate: TOKEN_TYPE
) -> Iterator[TOKEN_TYPE]:
    """Visit loaded states in save order.

    Args:
        token: The token deciding whether this is a tree.
        substate: The root of the subtree being saved.

    Yields:
        The supplied state followed by its loaded descendants.
    """
    remaining = [substate]
    while remaining:
        state = remaining.pop()
        yield state
        if isinstance(token, BaseStateToken) and isinstance(state, BaseState):
            remaining.extend(
                cast("Iterable[TOKEN_TYPE]", reversed(state.substates.values()))
            )
