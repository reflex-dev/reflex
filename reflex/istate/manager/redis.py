"""A state manager that stores states in redis."""

import asyncio
import contextlib
import dataclasses
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from datetime import timedelta
from typing import Any, TypedDict, cast

from redis import ResponseError
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ReadOnlyError
from redis.exceptions import TimeoutError as RedisTimeoutError
from reflex_base.config import get_config
from reflex_base.environment import environment, oplock_hold_time
from reflex_base.state.token import TOKEN_TYPE, BaseStateToken, StateToken
from reflex_base.utils.exceptions import (
    EnvironmentVarValueError,
    InvalidLockWarningThresholdError,
    LockExpiredError,
    StateSchemaMismatchError,
)
from typing_extensions import Unpack, override

from reflex.istate.manager import (
    StateManager,
    StateModificationContext,
    _default_token_expiration,
    _dev_hot_reload_active,
    _drop_cached_var_values,
    _save_after_failure,
)
from reflex.state import BaseState
from reflex.utils.tasks import ensure_task

logger = logging.getLogger(__name__)

NOTIFY_KEYSPACE_EVENTS = (
    "K"  # Enable keyspace notifications (target a particular key)
    "$"  # For String commands (like setting keys)
    "s"  # For Set commands (SADD, SREM, etc)
    "g"  # For generic commands (DEL, EXPIRE, etc)
    "x"  # For expired events
    "e"  # For evicted events (i.e. maxmemory exceeded)
)

# Deletes a lock only while it holds the releasing ID, so a release that comes
# after the lock expired leaves the next holder's lock alone. Replies with the
# ID that held the lock before.
_RELEASE_LOCK_SCRIPT = """
local owner = redis.call("get", KEYS[1])
if owner == ARGV[1] then
    redis.call("del", KEYS[1])
end
return owner
"""

# Sets a lock's expiration only while it holds the given ID (ARGV[1]) to ARGV[2]
# milliseconds, so a renewal never keeps another holder's lock alive. Replies
# with 1 when it did, 0 otherwise.
_EXTEND_LOCK_SCRIPT = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("pexpire", KEYS[1], ARGV[2])
end
return 0
"""

# Sets the lock (KEYS[1]) to the acquiring ID (ARGV[1]) for ARGV[2] milliseconds
# if it is free and no instance queues for it. A waiter also passes its instance
# (ARGV[3]), which joins the end of the queue (KEYS[2], a sorted set) and only
# takes a free lock, leaving the queue, when it is first in line. Replies with 1
# when the lock was set, 0 when it is held or, without an instance, queued for,
# and otherwise with the instance whose turn it is. A waiter that saw that
# instance leave the free lock unused passes it as ARGV[4] to drop it.
#
# A retry after a lost reply already owns the lock. Refresh its full TTL
# without a second round trip or changing another owner's expiration.
_ACQUIRE_LOCK_SCRIPT = """
local owner = redis.call("get", KEYS[1])
if owner ~= ARGV[1] then
    local instance = ARGV[3]
    if not instance then
        if owner or redis.call("exists", KEYS[2]) == 1 then
            return 0
        end
    else
        if not redis.call("zscore", KEYS[2], instance) then
            local last = redis.call("zrange", KEYS[2], -1, -1, "withscores")[2]
            redis.call("zadd", KEYS[2], (last or 0) + 1, instance)
        end
        redis.call("pexpire", KEYS[2], ARGV[2])
        if owner then
            return 0
        end
        local first = redis.call("zrange", KEYS[2], 0, 0)[1]
        if first ~= instance and first == ARGV[4] then
            redis.call("zrem", KEYS[2], first)
            first = redis.call("zrange", KEYS[2], 0, 0)[1]
        end
        if first ~= instance then
            return first
        end
        redis.call("zrem", KEYS[2], instance)
    end
end
redis.call("set", KEYS[1], ARGV[1], "PX", ARGV[2])
return 1
"""

# Counts the instances in a lock's contender set (KEYS[1]) other than ARGV[1].
_COUNT_OTHER_CONTENDERS_SCRIPT = """
return redis.call("scard", KEYS[1]) - redis.call("sismember", KEYS[1], ARGV[1])
"""


async def enable_keyspace_notifications(
    redis: Redis, events: str = NOTIFY_KEYSPACE_EVENTS
) -> None:
    """Enable keyspace notifications for the redis server.

    Args:
        redis: The redis client to configure.
        events: The keyspace notification flags to set.

    Raises:
        ResponseError: when the keyspace config cannot be set.
    """
    try:
        await redis.config_set("notify-keyspace-events", events)
    except ResponseError:
        # Some redis servers only allow out-of-band configuration, so ignore errors here.
        if not environment.REFLEX_IGNORE_REDIS_CONFIG_ERROR.get():
            raise


async def _wait_unless_cancelled(
    task: asyncio.Task,
) -> asyncio.CancelledError | None:
    """Wait for a task to finish, unless the waiting task is cancelled first.

    Unlike awaiting the task, this neither cancels it nor raises its error.

    Args:
        task: The task to wait for.

    Returns:
        The cancellation that interrupted the wait, if any.
    """
    try:
        await asyncio.wait({task})
    except asyncio.CancelledError as err:
        return err
    return None


def _default_lock_expiration() -> int:
    """Get the default lock expiration time.

    Returns:
        The default lock expiration time.
    """
    return get_config().redis_lock_expiration


def _default_lock_warning_threshold() -> int:
    """Get the default lock warning threshold.

    Returns:
        The default lock warning threshold.
    """
    return get_config().redis_lock_warning_threshold


def _default_oplock_hold_time_ms() -> int:
    """Get the default opportunistic lock hold time.

    Returns:
        The default opportunistic lock hold time.

    Raises:
        EnvironmentVarValueError: If the configured hold time is negative.
    """
    hold_time = oplock_hold_time()
    if hold_time < timedelta(0):
        msg = (
            "The opportunistic lock hold time must not be negative, got "
            f"{hold_time.total_seconds()} seconds."
        )
        raise EnvironmentVarValueError(msg)
    if not hold_time:
        return _default_lock_expiration() // 2
    # A configured hold time is worth at least one millisecond, so that a
    # sub-millisecond duration is not mistaken for the unset default above.
    return max(hold_time // timedelta(milliseconds=1), 1)


# The lock waiter task should subscribe to lock channel updates within this period.
LOCK_SUBSCRIBE_TASK_TIMEOUT = 2  # seconds


SMR = f"[SMR:{os.getpid()}]"
start = time.monotonic()


class RedisPubSubMessage(TypedDict):
    """A Redis Pub/Sub message."""

    type: str
    pattern: bytes | None
    channel: bytes
    data: bytes | int


class OplockFound(Exception):  # noqa: N818
    """Indicates that an opportunistic lock was found."""


# KEYS: the lock key, then the state keys. ARGV: the lock id, the state
# expiration in seconds, then the serialized states in KEYS order. Writes only
# while the lock is held by ARGV[1], and returns the lock's remaining PTTL, or
# nil when the lock changed hands or expired and nothing was written.
_FENCED_SAVE_SCRIPT = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then
    return nil
end
for i = 2, #KEYS do
    redis.call('SET', KEYS[i], ARGV[i + 1], 'EX', ARGV[2])
end
return redis.call('PTTL', KEYS[1])
"""


@dataclasses.dataclass(eq=False, slots=True)
class _CachedStateLock:
    """A local oplock mutex that unregisters itself once its lease and users are gone.

    Waiters count as users, since a release can wake a waiter before it takes
    the lock. Entering counts the user before its first await, so a lock taken
    from the registry stays registered.
    """

    manager: "StateManagerRedis"
    lock_key: str
    lock: asyncio.Lock = dataclasses.field(default_factory=asyncio.Lock)
    users: int = 0

    async def __aenter__(self) -> None:
        """Wait for and take the lock."""
        self.users += 1
        try:
            await self.lock.acquire()
        except BaseException:
            self._leave()
            raise

    async def __aexit__(self, *exc_info: object) -> None:
        """Release the lock.

        Args:
            exc_info: The exception raised in the block, if any.
        """
        self.lock.release()
        self._leave()

    def _leave(self) -> None:
        """Drop one user, and unregister the lock once no user or lease is left."""
        self.users -= 1
        if self.users == 0 and self.lock_key not in self.manager._local_leases:
            del self.manager._cached_states_locks[self.lock_key]


@dataclasses.dataclass
class StateManagerRedis(StateManager):
    """A state manager that stores states in redis."""

    # The redis client to use.
    redis: Redis

    # The token expiration time (s).
    token_expiration: int = dataclasses.field(default_factory=_default_token_expiration)

    # The maximum time to hold a lock (ms).
    lock_expiration: int = dataclasses.field(default_factory=_default_lock_expiration)

    # The maximum time to hold a lock (ms) before warning.
    lock_warning_threshold: int = dataclasses.field(
        default_factory=_default_lock_warning_threshold
    )

    # How long to opportunistically hold the redis lock in milliseconds (must be less than the token expiration).
    oplock_hold_time_ms: int = dataclasses.field(
        default_factory=_default_oplock_hold_time_ms
    )

    # The keyspace subscription string when redis is waiting for lock to be released.
    _redis_notify_keyspace_events: str = dataclasses.field(
        default=NOTIFY_KEYSPACE_EVENTS
    )

    # These events indicate that a lock is no longer held.
    _redis_keyspace_lock_release_events: set[bytes] = dataclasses.field(
        default_factory=lambda: {
            b"del",
            b"expired",
            b"evicted",
        }
    )

    # Whether keyspace notifications have been enabled.
    _redis_notify_keyspace_events_enabled: bool = dataclasses.field(default=False)

    # Protects updates to the Redis lock waiter registry.
    _state_manager_lock: asyncio.Lock = dataclasses.field(
        default_factory=asyncio.Lock, init=False
    )

    # Whether to opportunistically hold locks for fast in-memory access.
    _oplock_enabled: bool = dataclasses.field(
        default_factory=environment.REFLEX_OPLOCK_ENABLED.get, init=False
    )

    # Cached states
    _cached_states: dict[str, Any] = dataclasses.field(default_factory=dict, init=False)
    # A registered lease keeps the lock of its token registered.
    _cached_states_locks: dict[str, _CachedStateLock] = dataclasses.field(
        default_factory=dict, init=False
    )

    # Local Leases (token -> flush task)
    _local_leases: dict[str, asyncio.Task] = dataclasses.field(
        default_factory=dict, init=False
    )
    # Flushes of leases cancelled before they started.
    _lease_cleanups: set[asyncio.Task] = dataclasses.field(
        default_factory=set, init=False
    )
    # When the current user of a token's cached state got it (token -> monotonic time).
    _cached_state_users_since: dict[str, float] = dataclasses.field(
        default_factory=dict, init=False
    )
    # Wakes a flushing lease's lock renewal when its cached state changes hands.
    _cached_state_handoffs: dict[str, asyncio.Event] = dataclasses.field(
        default_factory=dict, init=False
    )
    # Lock IDs whose acquisition failed because redis could not be reached or
    # written. Their release and deregistration are skipped: they would most
    # likely fail the same way, often after another round of retries.
    _unreachable_lock_ids: set[bytes] = dataclasses.field(
        default_factory=set, init=False
    )
    # This instance's member in the lock waiter sets. It registers the
    # instance as a contender for a lock while it has waiters.
    _instance_id: str = dataclasses.field(default_factory=lambda: str(uuid.uuid4()))

    # Under the dev hot reloader, the keys of the states this process has
    # written. None otherwise, as no reload can bring in new code.
    _dev_written_keys: set[str] | None = dataclasses.field(
        default_factory=lambda: set() if _dev_hot_reload_active() else None,
        init=False,
    )

    # Lock waiters for redis per-token lock.
    _lock_waiters: dict[bytes, list[asyncio.Event]] = dataclasses.field(
        default_factory=dict,
        init=False,
    )
    _lock_updates_subscribed: asyncio.Event = dataclasses.field(
        default_factory=asyncio.Event,
        init=False,
    )
    _lock_task: asyncio.Task | None = dataclasses.field(default=None, init=False)

    # Whether debug prints are enabled.
    _debug_enabled: bool = dataclasses.field(
        default=environment.REFLEX_STATE_MANAGER_REDIS_DEBUG.get(),
        init=False,
    )

    def __post_init__(self):
        """Validate the lock warning threshold.

        Raises:
            InvalidLockWarningThresholdError: If the lock warning threshold is invalid.
        """
        if self.lock_warning_threshold >= (lock_expiration := self.lock_expiration):
            msg = f"The lock warning threshold({self.lock_warning_threshold}) must be less than the lock expiration time({lock_expiration})."
            raise InvalidLockWarningThresholdError(msg)
        if self._oplock_enabled and self.oplock_hold_time_ms >= lock_expiration:
            msg = f"The opportunistic lock hold time({self.oplock_hold_time_ms}) must be less than the lock expiration time({lock_expiration})."
            raise InvalidLockWarningThresholdError(msg)

    @override
    def _reset_instance_id(self) -> None:
        """Assign a fresh instance ID when a server worker starts.

        Workers forked after the app was imported inherit the manager, and
        would otherwise register as one contender for every lock.
        """
        self._instance_id = str(uuid.uuid4())

    def _get_required_state_classes(
        self,
        target_state_cls: type[BaseState],
        subclasses: bool = False,
        required_state_classes: set[type[BaseState]] | None = None,
    ) -> set[type[BaseState]]:
        """Recursively determine which states are required to fetch the target state.

        This will always include potentially dirty substates that depend on vars
        in the target_state_cls.

        Args:
            target_state_cls: The target state class being fetched.
            subclasses: Whether to include subclasses of the target state.
            required_state_classes: Recursive argument tracking state classes that have already been seen.

        Returns:
            The set of state classes required to fetch the target state.
        """
        if required_state_classes is None:
            required_state_classes = set()
        # Get the substates if requested.
        if subclasses:
            for substate in target_state_cls.get_substates():
                self._get_required_state_classes(
                    substate,
                    subclasses=True,
                    required_state_classes=required_state_classes,
                )
        if target_state_cls in required_state_classes:
            return required_state_classes
        required_state_classes.add(target_state_cls)

        # Get dependent substates.
        for pd_substates in target_state_cls._get_potentially_dirty_states():
            self._get_required_state_classes(
                pd_substates,
                subclasses=False,
                required_state_classes=required_state_classes,
            )

        # Get the parent state if it exists.
        if parent_state := target_state_cls.get_parent_state():
            self._get_required_state_classes(
                parent_state,
                subclasses=False,
                required_state_classes=required_state_classes,
            )
        return required_state_classes

    def _get_populated_states(
        self,
        target_state: BaseState,
        populated_states: dict[str, BaseState] | None = None,
    ) -> dict[str, BaseState]:
        """Recursively determine which states from target_state are already fetched.

        Args:
            target_state: The state to check for populated states.
            populated_states: Recursive argument tracking states seen in previous calls.

        Returns:
            A dictionary of state full name to state instance.
        """
        if populated_states is None:
            populated_states = {}
        if target_state.get_full_name() in populated_states:
            return populated_states
        populated_states[target_state.get_full_name()] = target_state
        for substate in target_state.substates.values():
            self._get_populated_states(substate, populated_states=populated_states)
        if target_state.parent_state is not None:
            self._get_populated_states(
                target_state.parent_state, populated_states=populated_states
            )
        return populated_states

    def _drop_stale_cached_vars(self, token: BaseStateToken, state: BaseState) -> None:
        """Drop the cached var values of a state this process has not written, in dev mode.

        A hot reload starts a new process, so a state saved before it may hold
        values cached by the old code. Once this process writes the state, its
        cached values come from the code running now.

        Args:
            token: The token of the state tree.
            state: The state read from redis.
        """
        if (
            self._dev_written_keys is not None
            and token._state_key(type(state)) not in self._dev_written_keys
        ):
            _drop_cached_var_values(state)

    def _record_dev_writes(self, writes: list[tuple[str, bytes]]) -> None:
        """Remember the states this process wrote, in dev mode.

        Args:
            writes: The redis keys and payloads that were written.
        """
        if self._dev_written_keys is not None:
            self._dev_written_keys.update(key for key, _ in writes)

    @override
    async def get_state(
        self,
        token: StateToken[TOKEN_TYPE],
        top_level: bool = True,
        for_state_instance: BaseState | None = None,
    ) -> TOKEN_TYPE:
        """Get the state for a token.

        Args:
            token: The token to get the state for.
            top_level: If true, return the top-level root state.
            for_state_instance: If provided, attach the requested states to this existing state tree.

        Returns:
            The state for the token.

        Raises:
            RuntimeError: when the parent state for a requested state was not fetched.
        """
        token = self._coerce_token(token)
        if not isinstance(token, BaseStateToken):
            # Non-BaseState token: simple single-key fetch.
            redis_data = cast("bytes | None", await self.redis.get(str(token)))
            if redis_data is not None:
                return token.deserialize(data=redis_data)
            return token.cls()

        requested_state_cls = token.cls

        # Determine which states we already have.
        flat_state_tree: dict[str, BaseState] = (
            self._get_populated_states(for_state_instance) if for_state_instance else {}
        )

        # Determine which states from the tree need to be fetched.
        required_state_classes = sorted(
            self._get_required_state_classes(requested_state_cls, subclasses=True)
            - {type(s) for s in flat_state_tree.values()},
            key=lambda x: x.get_full_name(),
        )

        # Read the tree atomically with one command instead of a transaction
        # containing a GET for each state. An already populated tree needs no IO.
        redis_states = (
            cast(
                "list[bytes | None]",
                await self.redis.mget([
                    token._state_key(state_cls) for state_cls in required_state_classes
                ]),
            )
            if required_state_classes
            else []
        )

        for state_cls, redis_state in zip(
            required_state_classes,
            redis_states,
            strict=True,
        ):
            parent_name, _dot, name = state_cls.get_full_name().rpartition(".")
            if (parent := flat_state_tree.get(parent_name)) is not None and (
                attached := parent.substates.get(name)
            ) is not None:
                # Another task attached the state while this one was reading:
                # a background task may fetch a state of a tree it shares
                # without the lock. The attached one may hold writes that are
                # not saved yet, so it stays.
                flat_state_tree[state_cls.get_full_name()] = attached
                continue
            state = None

            if redis_state is not None:
                # Deserialize the substate.
                with contextlib.suppress(StateSchemaMismatchError):
                    state = BaseState._deserialize(data=redis_state)
                    self._drop_stale_cached_vars(token, state)
            if state is None:
                # Key didn't exist or schema mismatch so create a new instance for this token.
                state = state_cls(
                    init_substates=False,
                    _reflex_internal_init=True,
                )
            state_full_name = state.get_full_name()
            flat_state_tree[state_full_name] = state
            if state.get_parent_state() is not None:
                parent_state_name, _dot, state_name = state_full_name.rpartition(".")
                parent_state = flat_state_tree.get(parent_state_name)
                if parent_state is None:
                    msg = (
                        f"Parent state for {state_full_name} was not found "
                        "in the state tree, but should have already been fetched. "
                        "This is a bug"
                    )
                    raise RuntimeError(msg)
                parent_state.substates[state_name] = state
                state.parent_state = parent_state

        # To retain compatibility with previous implementation, by default, we return
        # the top-level state which should always be fetched or already cached.
        if top_level:
            return cast(
                TOKEN_TYPE,
                flat_state_tree[requested_state_cls.get_root_state().get_full_name()],
            )
        return cast(TOKEN_TYPE, flat_state_tree[requested_state_cls.get_full_name()])

    @override
    async def set_state(
        self,
        token: StateToken[TOKEN_TYPE],
        state: TOKEN_TYPE,
        *,
        lock_id: bytes | None = None,
        **context: Unpack[StateModificationContext],
    ):
        """Set the state for a token.

        Args:
            token: The token to set the state for.
            state: The state to set.
            lock_id: If provided, the lock must be held with this value to set the state.
            context: The event context.

        Raises:
            LockExpiredError: If lock_id is provided and the lock for the token is not held by that ID.
            RuntimeError: If the state instance doesn't match the state name in the token.
        """
        token = self._coerce_token(token)
        if isinstance(token, BaseStateToken):
            # Serialize the touched states up front so they go out in one write.
            writes = self._collect_state_writes(token, cast(BaseState, state))
        else:
            # Non-BaseState token: simple single-key write.
            pickle_state = token.serialize(state)
            writes = [(str(token), pickle_state)] if pickle_state else []

        if lock_id is None:
            if writes:
                pipeline = self.redis.pipeline(transaction=False)
                for key, pickle_state in writes:
                    pipeline.set(key, pickle_state, ex=self.token_expiration)
                await pipeline.execute()
                self._record_dev_writes(writes)
            return

        event_suffix = (
            f" Happened in event: {event.name}"
            if (event := context.get("event")) is not None
            else ""
        )
        lock_key = self._lock_key(token)
        # One round trip: the script checks the lock and writes atomically on
        # the server, so an expired or re-acquired lock discards every write,
        # and a retried command re-checks the lock instead of bypassing it.
        # redis-py types EVAL arguments as str and its reply as str; both keys
        # and payloads are bytes here and the script replies with an int or nil.
        fenced_save = cast("Callable[..., Awaitable[int | None]]", self.redis.eval)
        pttl = await fenced_save(
            _FENCED_SAVE_SCRIPT,
            1 + len(writes),
            lock_key,
            *(key for key, _ in writes),
            lock_id,
            self.token_expiration,
            *(pickle_state for _, pickle_state in writes),
        )
        if pttl is None:
            existing_lock_id = await self.redis.get(lock_key)
            msg = (
                f"Lock expired for token {token} while processing. Consider increasing "
                f"`app.state_manager.lock_expiration` (currently {self.lock_expiration}) "
                "or use `@rx.event(background=True)` decorator for long-running tasks. "
                f"Current lock id: {existing_lock_id!r}, expected lock id: {lock_id!r}."
                + event_suffix
            )
            raise LockExpiredError(msg)
        self._record_dev_writes(writes)
        if (
            isinstance(token, BaseStateToken)
            and token.lock_key not in self._local_leases
        ):
            # lock_expiration, the PTTL and the threshold are milliseconds; the
            # warning reports the time held in seconds.
            time_taken = (self.lock_expiration - pttl) / 1000
            if time_taken > self.lock_warning_threshold / 1000:
                logger.warning(
                    f"Lock for token {token} was held too long {time_taken=}s, "
                    "use `@rx.event(background=True)` decorator for long-running "
                    f"tasks.{event_suffix}",
                    extra={"dedupe": True},
                )

    def _collect_state_writes(
        self, token: BaseStateToken, base_state: BaseState
    ) -> list[tuple[str, bytes]]:
        """Serialize a state and every substate attached to it that was touched.

        Args:
            token: The token (any state class) identifying the client.
            base_state: The state instance whose tree to persist.

        Returns:
            The redis keys and pickled payloads to write.
        """
        writes: list[tuple[str, bytes]] = []
        stack = [base_state]
        while stack:
            state = stack.pop()
            # Persist only the given state (parents or substates are excluded by
            # BaseState.__getstate__).
            if state._was_touched and (pickle_state := state._serialize()):
                writes.append((token._state_key(type(state)), pickle_state))
            stack.extend(state.substates.values())
        return writes

    @contextlib.asynccontextmanager
    async def _modify_state_with_lock(
        self,
        token: StateToken[TOKEN_TYPE],
        lock_id: bytes,
        **context: Unpack[StateModificationContext],
    ) -> AsyncIterator[TOKEN_TYPE]:
        """Load and save state under an existing lock, also when the handler fails.

        Args:
            token: The token to modify the state for.
            lock_id: The lock that must still be held when saving.
            context: The state modification context.

        Yields:
            The state for the token.
        """
        state = await self.get_state(token)
        try:
            yield state
        except (Exception, asyncio.CancelledError):
            # A handler may already have yielded these writes to the client.
            await _save_after_failure(
                self.set_state(token, state, lock_id=lock_id, **context)
            )
            raise
        await self.set_state(token, state, lock_id=lock_id, **context)

    @contextlib.asynccontextmanager
    async def _try_modify_state(
        self, token: StateToken[TOKEN_TYPE], **context: Unpack[StateModificationContext]
    ) -> AsyncIterator[TOKEN_TYPE | None]:
        """Modify the state for a token while holding exclusive lock.

        Args:
            token: The token to modify the state for.
            context: The state modification context.

        Yields:
            The state for the token or None if we couldn't get the lock.
        """
        event_name = event.name if (event := context.get("event")) is not None else None
        if not self._oplock_enabled:
            # OpLock is disabled, get a fresh lock, write, and release.
            async with (
                self._lock(token, event_name=event_name) as lock_id,
                self._modify_state_with_lock(token, lock_id, **context) as state,
            ):
                yield state
            return

        # Opportunistically reuse existing lock.
        async with self._get_state_cached(token) as cached_state:
            if cached_state is not None:
                # The lease keeps its lock alive for this use, within the
                # lock expiration from now (see `_Lease.keep_lock_alive`).
                self._hand_off_cached_state(token.lock_key, time.monotonic())
                try:
                    yield cached_state
                finally:
                    self._hand_off_cached_state(token.lock_key, None)
                    # A waiter queued on the redis lock only learns about the
                    # lease from here, also when the holder failed.
                    self._notify_next_waiter(self._lock_key(token))
                return

        # Opportunistic locking is enabled, so try to hold the lock across multiple calls.
        lock_key = token.lock_key
        lock_held_ctx = contextlib.AsyncExitStack()
        try:
            lock_id = await lock_held_ctx.enter_async_context(
                self._lock(token, event_name=event_name)
            )
        except OplockFound:
            # While waiting for the lock, another process has acquired it, but we can piggy back.
            yield None
            return

        # Unless a lease takes the lock over (emptying lock_held_ctx) or the
        # single update below holds it, it is released here, so a cancelled
        # modify cannot leave it behind until it expires.
        try:
            # Do not create a lease break task when other instances are waiting.
            if (
                not await self._get_local_lease(lock_key)
                and await self._n_lock_contenders(self._lock_key(token)) > 0
            ):
                if self._debug_enabled:
                    logger.debug(
                        f"{SMR} [{time.monotonic() - start:.3f}] {lock_key} has contention, not leasing"
                    )
                single_update = True
            else:
                lease_task = await self._create_lease_break_task(
                    token, lock_id, cleanup_ctx=lock_held_ctx, **context
                )
                single_update = False
                if lease_task is not None:
                    if self._debug_enabled:
                        logger.debug(
                            f"{SMR} [{time.monotonic() - start:.3f}] {lock_key} obtained lock {lock_id.decode()}."
                        )
                elif await self._get_local_lease(lock_key) is None:
                    # Check if we still have the redis lock, then just try to send this one update and release it.
                    single_update = await self._extend_lock(
                        self._lock_key(token), lock_id, self.lock_expiration
                    )
                    if self._debug_enabled:
                        outcome = (
                            "still held, doing single update"
                            if single_update
                            else "expired while waiting for lease task to exit"
                        )
                        logger.debug(
                            f"{SMR} [{time.monotonic() - start:.3f}] {lock_key} lock {lock_id.decode()} {outcome}..."
                        )
        except BaseException:
            await lock_held_ctx.aclose()
            raise

        if single_update:
            async with (
                lock_held_ctx,
                self._modify_state_with_lock(token, lock_id, **context) as state,
            ):
                yield state
            return
        # Nothing left to release once a lease took the lock over.
        await lock_held_ctx.aclose()
        # Have to retry getting the state, but now it's probably cached.
        yield None

    @override
    @contextlib.asynccontextmanager
    async def modify_state(
        self, token: StateToken[TOKEN_TYPE], **context: Unpack[StateModificationContext]
    ) -> AsyncIterator[TOKEN_TYPE]:
        """Modify the state for a token while holding exclusive lock.

        Args:
            token: The token to modify the state for.
            context: The state modification context.

        Yields:
            The state for the token.
        """
        token = self._coerce_token(token)
        while True:
            async with self._try_modify_state(token, **context) as state_instance:
                if state_instance is not None:
                    yield cast(TOKEN_TYPE, state_instance)
                    return

    @contextlib.asynccontextmanager
    async def _get_state_cached(
        self, token: StateToken[TOKEN_TYPE]
    ) -> AsyncIterator[TOKEN_TYPE | None]:
        """Get the cached state for a token, while holding the local lease lock.

        Args:
            token: The token to get the cached state for.

        Yields:
            The cached state for the token, or None if not cached/uncachable.
        """
        lock_key = token.lock_key
        # Opportunistically reuse existing lock.
        if lock_key in self._local_leases:
            async with self._cached_states_locks[lock_key]:
                if await self._get_local_lease(lock_key) is not None:
                    if (cached_state := self._cached_states.get(lock_key)) is not None:
                        if isinstance(token, BaseStateToken):
                            # Make sure we have the substate cached (or fetch it from redis).
                            state_path = token.cls.get_full_name()
                            try:
                                substate = cached_state.get_substate(
                                    state_path.split(".")
                                )
                                if len(substate.substates) != len(
                                    type(substate).get_substates()
                                ):
                                    # If the substate is missing substates, we need to refetch it.
                                    raise ValueError  # noqa: TRY301
                            except ValueError:
                                await self.get_state(
                                    token, for_state_instance=cached_state
                                )
                        yield cast(TOKEN_TYPE, cached_state)
                        return
                    elif self._debug_enabled:
                        logger.debug(
                            f"{SMR} [{time.monotonic() - start:.3f}] {lock_key} lease task found, lock held, but no cached state"
                        )
                elif self._debug_enabled:
                    logger.debug(
                        f"{SMR} [{time.monotonic() - start:.3f}] {lock_key} no active lease task found"
                    )
        yield None

    def _notify_next_waiter(self, key: bytes):
        """Notify the next waiter for a given lock key.

        Args:
            key: The redis lock key.
        """
        # Notify the next un-notified waiter, if any.
        for event in self._lock_waiters.get(key, ()):
            if not event.is_set():
                event.set()
                if self._debug_enabled:
                    logger.debug(
                        f"{SMR} [{time.monotonic() - start:.3f}] {key.decode()} NOTIFY 1 / {len(self._lock_waiters[key])} waiters {event=}"
                    )
                break

    async def _create_lease_break_task(
        self,
        token: StateToken[TOKEN_TYPE],
        lock_id: bytes,
        cleanup_ctx: contextlib.AsyncExitStack,
        **context: Unpack[StateModificationContext],
    ) -> asyncio.Task | None:
        """Create a background task to break the local lease after lock expiration.

        Args:
            token: The token to create the lease break task for.
            lock_id: The ID of the lock.
            cleanup_ctx: The context holding the lock; a returned lease task
                takes it over and leaves it empty.
            context: The state modification context.

        Returns:
            The lease break task, or None when there is contention.
        """
        self._ensure_lock_task()

        lock_key = token.lock_key
        redis_lock_key = self._lock_key(token)

        if (state_lock := self._cached_states_locks.get(lock_key)) is not None:
            # We have an existing lock, so lets see if we have an existing lease to cancel.
            async with state_lock:
                if (existing_task := self._local_leases.get(lock_key)) is not None:
                    # There's already a lease break task, so cancel it to clear it out.
                    existing_task.cancel()
            if existing_task is not None:
                # Wait for its flush; its outcome is its own (it reports a
                # failure itself), while a cancellation of this task must stop it.
                await asyncio.wait({existing_task})

        if not self._lock_updates_subscribed.is_set():
            # Only a contention notification breaks the lease early, so the
            # subscriber must be listening before contenders are counted below.
            # Until it is, update without a lease rather than wait for it.
            return None

        # No await between creating the lock and entering it, which registers its user.
        if (state_lock := self._cached_states_locks.get(lock_key)) is None:
            state_lock = self._cached_states_locks[lock_key] = _CachedStateLock(
                self, lock_key
            )
        async with state_lock:
            # Create the task now if one didn't sneak past us.
            if (
                lock_key not in self._local_leases
                and await self._n_lock_contenders(redis_lock_key) == 0
            ):
                state = await self.get_state(token)
                # The lease may start long after the lock was taken (behind the
                # previous lease's flush), so it gets a full expiration of its
                # own, unless the lock already expired.
                if not await self._extend_lock(
                    redis_lock_key, lock_id, self.lock_expiration
                ):
                    return None
                # The lease owns the lock from here, with no await left that
                # could fail before it does.
                self._cached_states[lock_key] = state
                lease = _Lease(
                    self, token, lock_id, redis_lock_key, cleanup_ctx.pop_all(), context
                )
                self._local_leases[lock_key] = task = lease.start_task()
                return task
        return None

    def _hand_off_cached_state(self, lock_key: str, since: float | None) -> None:
        """Record when the current user of a cached state got it.

        Wakes the lock renewal of the lease flushing that state, if any, which
        then renews the lock for the new user.

        Args:
            lock_key: The token's lock key.
            since: The monotonic time the user got the state, None once it is done.
        """
        if since is None:
            self._cached_state_users_since.pop(lock_key, None)
        else:
            self._cached_state_users_since[lock_key] = since
        if (handoff := self._cached_state_handoffs.get(lock_key)) is not None:
            handoff.set()

    @staticmethod
    def _lock_key(token: StateToken[Any]) -> bytes:
        """Get the redis key for a token's lock.

        Args:
            token: The token to get the lock key for.

        Returns:
            The redis lock key for the token.
        """
        return f"{token.lock_key}_lock".encode()

    async def _extend_lock(self, lock_key: bytes, lock_id: bytes, px: int) -> bool:
        """Set the lock's expiration, if it is still held by the given ID.

        Args:
            lock_key: The redis key for the lock.
            lock_id: The ID of the lock.
            px: The new expiration in milliseconds.

        Returns:
            True if the lock was extended.
        """
        # redis-py types EVAL arguments as str; the lock key and ID are bytes here.
        extend = cast("Callable[..., Awaitable[int]]", self.redis.eval)
        return bool(await extend(_EXTEND_LOCK_SCRIPT, 1, lock_key, lock_id, px))

    async def _try_get_lock(self, lock_key: bytes, lock_id: bytes) -> bool:
        """Try to get a redis lock for a token that no instance queues for.

        Args:
            lock_key: The redis key for the lock.
            lock_id: The ID of the lock.

        Returns:
            True if the lock was obtained.
        """
        with self._note_unreachable(lock_id):
            acquire = cast("Callable[..., Awaitable[int]]", self.redis.eval)
            return bool(
                await acquire(
                    _ACQUIRE_LOCK_SCRIPT,
                    2,
                    lock_key,
                    lock_key + b"_queue",
                    lock_id,
                    self.lock_expiration,
                )
            )

    async def _try_get_queued_lock(
        self, lock_key: bytes, lock_id: bytes, absent: bytes
    ) -> int | bytes:
        """Queue this instance for a redis lock and try to get it in turn.

        An instance that gets the lock leaves the queue, so its other waiters
        queue behind the instances already waiting.

        Args:
            lock_key: The redis key for the lock.
            lock_id: The ID of the lock.
            absent: The instance to drop if it is still first in line, or empty.

        Returns:
            1 if the lock was obtained, 0 if it is held, or the instance whose
            turn it is to take the free lock.
        """
        with self._note_unreachable(lock_id):
            # redis-py types EVAL arguments and replies as str.
            acquire = cast("Callable[..., Awaitable[int | bytes]]", self.redis.eval)
            return await acquire(
                _ACQUIRE_LOCK_SCRIPT,
                2,
                lock_key,
                lock_key + b"_queue",
                lock_id,
                self.lock_expiration,
                self._instance_id,
                absent,
            )

    @contextlib.asynccontextmanager
    async def _leave_lock_queue_on_failure(
        self, lock_key: bytes, lock_id: bytes
    ) -> AsyncIterator[None]:
        """Leave a lock's queue when its last local waiter gives up on the lock.

        Runs inside the waiter's `_lock_waiter`, which counts it. An instance
        that cannot leave is dropped once it lets its turn pass.

        Args:
            lock_key: The redis key for the lock.
            lock_id: The ID of the lock.
        """
        try:
            yield
        except BaseException:
            if (
                self._n_lock_waiters(lock_key) <= 1
                and lock_id not in self._unreachable_lock_ids
            ):
                await self.redis.zrem(lock_key + b"_queue", self._instance_id)
            raise

    @contextlib.contextmanager
    def _note_unreachable(self, lock_id: bytes) -> Iterator[None]:
        """Note a lock ID whose acquisition could not reach or write to redis.

        Only wraps calls made while the lock is not held, so skipping its
        release cannot leave a lock this caller knows it holds.

        Args:
            lock_id: The ID of the lock being acquired.

        Yields:
            Nothing.
        """
        try:
            yield
        except (RedisConnectionError, RedisTimeoutError, ReadOnlyError):
            self._unreachable_lock_ids.add(lock_id)
            raise

    async def _handle_lock_release(self, message: RedisPubSubMessage) -> None:
        """Handle a lock release message from redis.

        Args:
            message: The redis message.
        """
        if message["data"] in self._redis_keyspace_lock_release_events:
            key = message["channel"].split(b":", 1)[1]
            if key in self._lock_waiters:
                self._notify_next_waiter(key)

    async def _handle_lock_contention(self, message: RedisPubSubMessage) -> None:
        """Handle a lock contention message from redis.

        Args:
            message: The redis message.
        """
        if message["data"] != b"sadd":
            return
        lock_key = message["channel"].split(b":", 1)[1].removesuffix(b"_waiters")
        token = lock_key.removesuffix(b"_lock").decode()
        lease_task = await self._get_local_lease(token)
        if lease_task is None:
            # A creator holds this lock between counting contenders and
            # publishing its lease. A repeated SADD won't notify us again.
            if (state_lock := self._cached_states_locks.get(token)) is None:
                return
            async with state_lock:
                lease_task = await self._get_local_lease(token)
        # Keep cached edits running while Redis checks for other instances.
        if lease_task is None or not await self._n_lock_contenders(lock_key):
            return
        if (state_lock := self._cached_states_locks.get(token)) is None:
            return
        async with state_lock:
            # The contention notice may predate the current lease.
            if await self._get_local_lease(token) is lease_task:
                lease_task.cancel()
                if self._debug_enabled:
                    logger.debug(
                        f"{SMR} [{time.monotonic() - start:.3f}] {token} OPLOCK CONTEND - lease break task cancelled {lease_task=}"
                    )

    async def _subscribe_lock_updates(self):
        """Subscribe to redis keyspace notifications for lock updates."""
        await self._enable_keyspace_notifications()
        redis_db = self.redis.get_connection_kwargs().get("db", 0)

        lock_key_pattern = f"__keyspace@{redis_db}__:*_lock"
        lock_waiter_key_pattern = f"__keyspace@{redis_db}__:*_lock_waiters"
        handlers = {
            lock_key_pattern: self._handle_lock_release,
            lock_waiter_key_pattern: self._handle_lock_contention,
        }
        async with self.redis.pubsub() as pubsub:
            await pubsub.psubscribe(**handlers)  # pyright: ignore[reportArgumentType]
            try:
                # Notifications are only delivered once redis confirms the subscription.
                async for message in pubsub.listen():
                    if message["type"] == "psubscribe":
                        self._lock_updates_subscribed.set()
            finally:
                self._lock_updates_subscribed.clear()

    def _ensure_lock_task(self) -> None:
        """Ensure the lock updates subscriber task is running."""
        ensure_task(
            owner=self,
            task_attribute="_lock_task",
            coro_function=self._subscribe_lock_updates,
            suppress_exceptions=[Exception],
        )

    async def _ensure_lock_task_subscribed(self, timeout: float | None = None) -> None:
        """Ensure the lock updates subscriber task is running and subscribed to avoid missing notifications.

        Args:
            timeout: How long to wait for the subscriber to be subscribed before
                raising an error. If None, defaults to
                min(LOCK_SUBSCRIBE_TASK_TIMEOUT, lock_expiration).

        Raises:
            TimeoutError: If the lock updates subscriber task fails to subscribe in time.
        """
        if self._lock_updates_subscribed.is_set():
            return
        if timeout is None:
            timeout = min(
                LOCK_SUBSCRIBE_TASK_TIMEOUT,
                max(self.lock_expiration / 1000, 0),
            )
        # Make sure lock waiter task is running.
        self._ensure_lock_task()
        # Make sure the lock waiter is subscribed to avoid missing notifications.
        await asyncio.wait_for(
            self._lock_updates_subscribed.wait(),
            timeout=timeout,
        )

    async def _enable_keyspace_notifications(self):
        """Enable keyspace notifications for the redis server.

        Raises:
            ResponseError: when the keyspace config cannot be set.
        """
        if self._redis_notify_keyspace_events_enabled:
            return

        await enable_keyspace_notifications(
            self.redis, self._redis_notify_keyspace_events
        )
        self._redis_notify_keyspace_events_enabled = True

    @contextlib.asynccontextmanager
    async def _lock_waiter(self, lock_key: bytes) -> AsyncIterator[asyncio.Event]:
        """Create a lock waiter for a given lock key.

        Args:
            lock_key: The redis key for the lock.

        Yields:
            The event that will be set when the lock is released.
        """
        lock_released_events = self._lock_waiters.get(lock_key)
        if lock_released_events is None:
            # Create a new or get existing set of waiters in manager lock.
            async with self._state_manager_lock:
                lock_released_events = self._lock_waiters.setdefault(lock_key, [])
        lock_released_event = asyncio.Event()
        lock_released_events.append(lock_released_event)
        try:
            yield lock_released_event
        finally:
            # Set before removing to signal that we don't care about it anymore.
            lock_released_event.set()
            # Clean up the waiter
            lock_released_events.remove(lock_released_event)
            if not lock_released_events:
                # Try to clean up the whole set if empty.
                async with self._state_manager_lock:
                    if not lock_released_events:
                        self._lock_waiters.pop(lock_key, None)

    def _n_lock_waiters(self, lock_key: bytes) -> int:
        """Get the number of local waiters for a given lock key.

        Args:
            lock_key: The redis key for the lock.

        Returns:
            The number of waiters for the lock key on this instance.
        """
        lock_released_events = self._lock_waiters.get(lock_key)
        if lock_released_events is None:
            return 0
        return len(lock_released_events)

    async def _n_lock_contenders(self, lock_key: bytes) -> int:
        """Get the number of other instances waiting for a given lock key.

        This instance's own waiters do not count, as a lease it takes serves them.

        Args:
            lock_key: The redis key for the lock.

        Returns:
            The number of other instances contending for the lock key.
        """
        # redis-py types EVAL arguments as str; the waiters key is bytes here.
        count = cast("Callable[..., Awaitable[int]]", self.redis.eval)
        return await count(
            _COUNT_OTHER_CONTENDERS_SCRIPT,
            1,
            lock_key + b"_waiters",
            self._instance_id,
        )

    @contextlib.asynccontextmanager
    async def _request_lock_release(
        self, lock_key: bytes, lock_id: bytes
    ) -> AsyncIterator[None]:
        """Request the release of a redis lock.

        The instance stays a contender until its last waiter for the lock
        leaves. Runs inside the waiter's `_lock_waiter`, which counts it.

        Args:
            lock_key: The redis key for the lock.
            lock_id: The ID of the lock.
        """
        if not self._oplock_enabled:
            yield
            return

        try:
            # A waiter cancelled while registering still counted for the others.
            with self._note_unreachable(lock_id):
                await self._register_lock_contender(lock_key)
            yield  # Waiting for redis/oplock to be acquired.
        finally:
            # Waiters that leave while this one awaits count it as staying, so
            # deregister again once they are gone. A cancellation of this
            # cleanup, or redis being unreachable, leaves the registration to
            # expire with its pexpire.
            while (
                self._n_lock_waiters(lock_key) <= 1
                and lock_id not in self._unreachable_lock_ids
            ):
                await cast(
                    "Awaitable[int]",
                    self.redis.srem(lock_key + b"_waiters", self._instance_id),
                )
                if self._n_lock_waiters(lock_key) <= 1:
                    break
                # A waiter that queued meanwhile may have registered before the SREM.
                await self._register_lock_contender(lock_key)

    async def _register_lock_contender(self, lock_key: bytes) -> None:
        """Register this instance as a contender for a lock for one lock expiration.

        Adding it to the contenders breaks a lease another instance holds on the
        lock; registering it again while it is still a contender does not.

        Args:
            lock_key: The redis key for the lock.
        """
        lock_waiter_key = lock_key + b"_waiters"
        pipeline = self.redis.pipeline()
        pipeline.sadd(lock_waiter_key, self._instance_id)
        pipeline.pexpire(lock_waiter_key, self.lock_expiration)
        await pipeline.execute()

    async def _get_local_lease(
        self, token: str, raise_when_found: bool = False
    ) -> asyncio.Task | None:
        """Check if there is a local lease for a token.

        Args:
            token: The token to check for a local lease.
            raise_when_found: If true, raise OplockFound when a local lease is found.

        Returns:
            The local lease task if found, None otherwise.

        Raises:
            OplockFound: If there is a local lease for the token and raise_when_found is True.
        """
        if (
            self._oplock_enabled
            and (lease_task := self._local_leases.get(token)) is not None
            and not lease_task.done()
            and not lease_task.cancelled()
            and not lease_task.cancelling()
        ):
            if raise_when_found:
                raise OplockFound
            return lease_task
        return None

    async def _wait_lock(self, lock_key: bytes, lock_id: bytes) -> None:
        """Wait for a redis lock to be released via pubsub.

        Coroutine will not return until the lock is obtained.

        It _might_ raise OplockFound if another coroutine in this process did
        get the lock and Oplock is enabled.

        Args:
            lock_key: The redis key for the lock.
            lock_id: The ID of the lock.
        """
        token = lock_key.decode().rsplit("_lock", 1)[0]
        if (
            # If there's not a line, try to get the lock immediately.
            not self._n_lock_waiters(lock_key)
            and await self._try_get_lock(lock_key, lock_id)
        ):
            if self._debug_enabled:
                logger.debug(
                    f"{SMR} [{time.monotonic() - start:.3f}] {lock_key.decode()} instaque by {lock_id.decode()}"
                )
            return
        # Make sure lock waiter task is running.
        with contextlib.suppress(TimeoutError, asyncio.TimeoutError):
            await self._ensure_lock_task_subscribed()
        async with (
            self._lock_waiter(lock_key) as lock_released_event,
            self._request_lock_release(lock_key, lock_id),
            self._leave_lock_queue_on_failure(lock_key, lock_id),
        ):
            turn: int | bytes = 0
            absent = b""
            while (
                self._n_lock_waiters(lock_key) > 1 and not lock_released_event.is_set()
            ) or (
                # We didn't get the lock so wait for the next release event.
                lock_released_event.clear() is None
                and (turn := await self._try_get_queued_lock(lock_key, lock_id, absent))
                != 1
            ):
                absent = b""
                # Check if this process got a lease, then we can abandon waiting on the redis lock.
                await self._get_local_lease(token, raise_when_found=True)
                if self._debug_enabled:
                    logger.debug(
                        f"{SMR} [{time.monotonic() - start:.3f}] {lock_key.decode()} waiting for {lock_id.decode()}"
                    )
                try:
                    # Re-check the lock at least every tenth of its expiration:
                    # a release whose notification got lost would otherwise
                    # hold every waiter until the lock expiration.
                    await asyncio.wait_for(
                        lock_released_event.wait(),
                        timeout=max(self.lock_expiration / 10_000, 0),
                    )
                except TimeoutError:
                    if self._debug_enabled:
                        logger.debug(
                            f"{SMR} [{time.monotonic() - start:.3f}] {lock_key.decode()} wait timeout for {lock_id.decode()}"
                        )
                    if self._oplock_enabled:
                        # A lease can keep the lock past one expiration, which
                        # would outlast the registration as a contender.
                        with self._note_unreachable(lock_id):
                            await self._register_lock_contender(lock_key)
                    # An instance that left the free lock unused for the whole
                    # wait is gone, so it must not hold up the line.
                    absent = turn if isinstance(turn, bytes) else b""
                    lock_released_event.set()  # to re-check the lock
            if self._debug_enabled:
                logger.debug(
                    f"{SMR} [{time.monotonic() - start:.3f}] {lock_key.decode()} acquired by {lock_id.decode()} event={lock_released_event}"
                )

    @contextlib.asynccontextmanager
    async def _lock(
        self, token: StateToken[Any], event_name: str | None = None
    ) -> AsyncIterator[bytes]:
        """Obtain a redis lock for a token.

        Args:
            token: The token to obtain a lock for.
            event_name: The name of the event associated with the lock.

        Yields:
            The ID of the lock (to be passed to set_state).

        Raises:
            LockExpiredError: If the lock has expired while processing the event.
        """
        lock_key = self._lock_key(token)
        lock_id = (
            f"{event_name}:{uuid.uuid4().hex}" if event_name else uuid.uuid4().hex
        ).encode()

        try:
            await self._wait_lock(lock_key, lock_id)
        except OplockFound:
            raise
        except BaseException:
            if lock_id in self._unreachable_lock_ids:
                # The acquisition could not reach or write to redis, so a
                # release would most likely fail the same way, often after
                # another round of retries. A lock taken by an acquire whose
                # reply was lost expires on its own.
                self._unreachable_lock_ids.discard(lock_id)
            else:
                # A cancelled acquisition can have set the lock without
                # receiving the reply; release it rather than leave it until
                # it expires.
                await self._release_lock(lock_key, lock_id)
            # It may also have taken the wakeup meant for the next waiter.
            self._notify_next_waiter(lock_key)
            raise
        state_is_locked = True

        try:
            yield lock_id
        except LockExpiredError:
            state_is_locked = False
            raise
        finally:
            try:
                if state_is_locked:
                    owner = await self._release_lock(lock_key, lock_id)
                    if owner == lock_id:
                        if self._debug_enabled:
                            logger.debug(
                                f"{SMR} [{time.monotonic() - start:.3f}] {lock_key.decode()} released by {lock_id.decode()}"
                            )
                    elif owner is not None:
                        # The caller held the lock past its expiration without a
                        # `set_state` noticing, and another holder took it since.
                        logger.warning(
                            f"{lock_key.decode()} expired while held by {lock_id.decode()} and now belongs to {owner.decode()}, leaving it to them."
                        )
            finally:
                # To avoid race when a waiter is registered after the del message is
                # processed, and to let the waiters re-check a lock that expired.
                self._notify_next_waiter(lock_key)

    async def _release_lock(self, lock_key: bytes, lock_id: bytes) -> bytes | None:
        """Delete the redis lock if it is still held by the given ID.

        A cancellation waits for the release to finish before it propagates.

        Args:
            lock_key: The redis key for the lock.
            lock_id: The ID of the lock to release.

        Returns:
            The ID holding the lock before the release, None if nobody held it.
        """
        # redis-py types EVAL arguments as str; the lock key and ID are bytes here.
        release = cast("Callable[..., Awaitable[bytes | None]]", self.redis.eval)
        try:
            return await release(_RELEASE_LOCK_SCRIPT, 1, lock_key, lock_id)
        except asyncio.CancelledError:
            # The release may not have reached redis, so run it again where the
            # cancellation cannot stop it; only this path pays for the extra task.
            await asyncio.shield(release(_RELEASE_LOCK_SCRIPT, 1, lock_key, lock_id))
            raise

    async def close(self):
        """Explicitly close the redis connection and connection_pool.

        It is necessary in testing scenarios to close between asyncio test cases
        to avoid having lingering redis connections associated with event loops
        that will be closed (each test case uses its own event loop).

        Note: Connections will be automatically reopened when needed.
        """
        try:
            # Kill the lock task first so waiters don't get lock notifications.
            if self._lock_task is not None:
                self._lock_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._lock_task
                self._lock_task = None
            # Then cancel all outstanding leases and write the cached states to redis.
            for lease_task in self._local_leases.values():
                lease_task.cancel()
            await asyncio.gather(*self._local_leases.values(), return_exceptions=True)
            # Leases cancelled before they started flush in their own tasks.
            await asyncio.gather(*self._lease_cleanups, return_exceptions=True)
        finally:
            await self.redis.aclose(close_connection_pool=True)


@dataclasses.dataclass(eq=False)
class _Lease:
    """A local lease on a token's redis lock, which serves the token's state from memory.

    Its task holds the lock until the hold time ends or a contender breaks the
    lease, then writes the cached state back and releases the lock.
    """

    manager: StateManagerRedis
    token: StateToken[Any]
    lock_id: bytes
    redis_lock_key: bytes
    # Holds the lock, which the lease releases when it ends.
    lease_ctx: contextlib.AsyncExitStack
    # The state modification context of the event that took the lock.
    context: StateModificationContext
    # Whether the task ran; one cancelled before its first step did not.
    started: bool = False
    # When a contention notice broke the lease before its hold time.
    broken_at: float | None = None
    # The failure the flush reported, which the task raises as well.
    reported_error: BaseException | None = None
    task: asyncio.Task = dataclasses.field(init=False)

    def start_task(self) -> asyncio.Task:
        """Start the lease task, which takes the lock over.

        Returns:
            The lease task.
        """
        self.task = asyncio.create_task(
            self.run(),
            name=f"reflex_lease_breaker|{self.token.lock_key}|{self.lock_id.decode()}",
        )
        self.task.add_done_callback(self._on_done)
        return self.task

    async def run(self) -> None:
        """Hold the lease until its hold time ends or it is broken, then flush it."""
        self.started = True
        cancelled_error: asyncio.CancelledError | None = None
        async with self.lease_ctx:
            lease_break_time = self.manager.oplock_hold_time_ms / 1000
            if self.manager._debug_enabled:
                logger.debug(
                    f"{SMR} [{time.monotonic() - start:.3f}] {self.token.lock_key} lease breaker {self.lock_id.decode()} started, sleeping for {lease_break_time}s"
                )
            try:
                await asyncio.sleep(lease_break_time)
            except asyncio.CancelledError as err:
                cancelled_error = err
                self.broken_at = time.monotonic()
            try:
                await self.flush()
            finally:
                # Re-raise any cancellation error after cleaning up.
                if cancelled_error is not None:
                    raise cancelled_error

    async def release_unstarted(self) -> None:
        """Flush the state of a lease cancelled before it started and release its lock."""
        async with self.lease_ctx:
            await self.flush()

    async def flush(self) -> None:
        """Run the write-back to completion and report a failure to the event loop.

        A cancellation of this task waits for the write-back and is re-raised
        once it is done.
        """
        # The write-back runs to completion even when this task is cancelled,
        # and this task waits for it: returning early would release the lock
        # under the write, which the fenced write then fails, and let the next
        # lease read the state before the write lands.
        flushing = asyncio.create_task(self._write_back())
        cancelled_error: asyncio.CancelledError | None = None
        while not flushing.done():
            if (err := await _wait_unless_cancelled(flushing)) is not None:
                cancelled_error = err
        try:
            flushing.result()
        except Exception as e:
            # Report it here: a cancelled lease raises its cancellation instead.
            self._report(e)
            raise
        if cancelled_error is not None:
            raise cancelled_error

    async def _write_back(self) -> None:
        """Write the cached state to redis and end the local lease.

        Keeps the lock alive while the uses queued ahead of the write and the
        write itself run.
        """
        manager = self.manager
        lock_key = self.token.lock_key
        # Whoever holds or waits for the cached state goes before the flush, and
        # the write takes its time as well, so keep the lock alive meanwhile: it
        # could expire under them, and the flush would then drop their changes.
        keep_alive = asyncio.create_task(self.keep_lock_alive())
        try:
            # Only this write-back unregisters the lease, so its lock is registered.
            async with manager._cached_states_locks[lock_key]:
                # Write the state to redis while no one else can modify the
                # cached copy. A lease cancelled before it started can flush
                # after the next lease took over, whose copy is not its to write.
                state = (
                    manager._cached_states.pop(lock_key, None)
                    if manager._local_leases.get(lock_key) is self.task
                    else None
                )
                try:
                    if state:
                        if manager._debug_enabled:
                            logger.debug(
                                f"{SMR} [{time.monotonic() - start:.3f}] {lock_key} lease breaker {self.lock_id.decode()} flushing state"
                            )
                        await manager.set_state(
                            self.token, state, lock_id=self.lock_id, **self.context
                        )
                finally:
                    if (
                        current_lease := manager._local_leases.get(lock_key)
                    ) is self.task:
                        manager._local_leases.pop(lock_key, None)
                    elif manager._debug_enabled:
                        logger.debug(
                            f"{SMR} [{time.monotonic() - start:.3f}] {lock_key} lease breaker {self.lock_id.decode()} cleanup of task={self.task!r} found different task in _local_leases {current_lease=}."
                        )
        finally:
            keep_alive.cancel()
            # A renewal that failed fails the flush, which reports it.
            with contextlib.suppress(asyncio.CancelledError):
                await keep_alive

    async def keep_lock_alive(self) -> None:
        """Renew the lease's lock for each use of the cached state and for the flush.

        Stops once the lease no longer owns the lock or a use runs past its
        lock expiration.
        """
        # Whoever uses the cached state ahead of the flush gets the lock
        # expiration from when they got it (or from an early lease break, if
        # later), as a handler holding the lock itself would; the flush gets it
        # from now. A use that runs over loses the lock, and the flush then
        # fails instead of writing.
        manager = self.manager
        lock_key = self.token.lock_key
        expiration = manager.lock_expiration / 1000
        handoff = manager._cached_state_handoffs[lock_key] = asyncio.Event()
        try:
            while True:
                handoff.clear()
                now = time.monotonic()
                if (since := manager._cached_state_users_since.get(lock_key)) is None:
                    deadline = now + expiration
                else:
                    deadline = (
                        since if self.broken_at is None else max(since, self.broken_at)
                    ) + expiration
                ttl_ms = int((deadline - now) * 1000)
                if ttl_ms <= 0 or not await manager._extend_lock(
                    self.redis_lock_key, self.lock_id, ttl_ms
                ):
                    return
                # The lock may now expire with the current user's deadline, so
                # renew it as soon as the next user takes over. Not
                # `asyncio.wait_for`, which can swallow the cancellation that
                # ends this loop on Python 3.11.
                renew_later = asyncio.get_running_loop().call_later(
                    expiration / 3, handoff.set
                )
                try:
                    await handoff.wait()
                finally:
                    renew_later.cancel()
        finally:
            if manager._cached_state_handoffs.get(lock_key) is handoff:
                del manager._cached_state_handoffs[lock_key]

    def _on_done(self, task: asyncio.Task) -> None:
        """Report the finished lease task's failure, or release a lease that never started.

        Args:
            task: The finished lease task.
        """
        if self.started:
            self._report_unreported(task)
            return
        # A lease cancelled before its first step never ran, so nothing else
        # flushes its state and releases its lock.
        cleanup = asyncio.create_task(
            self.release_unstarted(),
            name=f"reflex_lease_cleanup|{self.token.lock_key}|{self.lock_id.decode()}",
        )
        cleanups = self.manager._lease_cleanups
        cleanups.add(cleanup)
        cleanup.add_done_callback(cleanups.discard)
        cleanup.add_done_callback(self._report_unreported)

    def _report(self, error: BaseException) -> None:
        """Report a failure of the lease to the event loop.

        Args:
            error: The failure.
        """
        self.reported_error = error
        asyncio.get_running_loop().call_exception_handler({
            "message": "Exception in Redis State Manager lease breaker",
            "exception": error,
        })

    def _report_unreported(self, task: asyncio.Task) -> None:
        """Retrieve a finished task's failure and report it, unless the flush did.

        Args:
            task: The finished lease or cleanup task.
        """
        if (
            not task.cancelled()
            and (error := task.exception()) is not None
            and error is not self.reported_error
        ):
            self._report(error)
