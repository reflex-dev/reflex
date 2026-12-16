"""State manager for managing client states."""

import asyncio
import contextlib
import dataclasses
import logging
import sys
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Coroutine, Iterator
from types import TracebackType
from typing import TYPE_CHECKING, Any, Generic, TypedDict, overload

from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.environment import environment
from reflex_base.event import Event
from reflex_base.state.token import TOKEN_TYPE, BaseStateToken, StateToken
from reflex_base.utils.exceptions import InvalidStateManagerModeError
from typing_extensions import ReadOnly, Unpack, deprecated

from reflex.utils import console, prerequisites

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from reflex.state import BaseState


class StateModificationContext(TypedDict, total=False):
    """The context for modifying state."""

    event: ReadOnly[Event | None]


EmptyContext = StateModificationContext()


@dataclasses.dataclass
class StateManager(ABC):
    """A class to manage many client states."""

    @property
    def state(self):
        """The state class.

        Deprecated: the state manager no longer holds a reference to the state class.

        Returns:
            The State class.
        """
        console.deprecate(
            feature_name="StateManager.state",
            reason="The state manager no longer holds a reference to the state class. "
            "Use reflex.state.State directly instead.",
            deprecation_version="0.9.0",
            removal_version="1.0",
        )
        from reflex.state import State

        return State

    @classmethod
    def create(cls):
        """Create a new state manager.

        Returns:
            The state manager (either disk, memory or redis).

        Raises:
            InvalidStateManagerModeError: If the state manager mode is invalid.
        """
        config = get_config()
        if (
            "state_manager_mode" not in config._non_default_attributes
            and prerequisites.parse_redis_url() is not None
        ):
            config.state_manager_mode = constants.StateManagerMode.REDIS
        if config.state_manager_mode == constants.StateManagerMode.MEMORY:
            from reflex.istate.manager.memory import StateManagerMemory

            return StateManagerMemory()
        if config.state_manager_mode == constants.StateManagerMode.DISK:
            from reflex.istate.manager.disk import StateManagerDisk

            return StateManagerDisk()
        if config.state_manager_mode == constants.StateManagerMode.REDIS:
            redis = prerequisites.get_redis()
            if redis is not None:
                from reflex.istate.manager.redis import StateManagerRedis

                # make sure expiration values are obtained only from the config object on creation
                return StateManagerRedis(
                    redis=redis,
                    token_expiration=config.redis_token_expiration,
                    lock_expiration=config.redis_lock_expiration,
                    lock_warning_threshold=config.redis_lock_warning_threshold,
                )
        msg = f"Expected one of: DISK, MEMORY, REDIS, got {config.state_manager_mode}"
        raise InvalidStateManagerModeError(msg)

    @staticmethod
    def _coerce_token(token: StateToken[TOKEN_TYPE] | str) -> StateToken[TOKEN_TYPE]:
        """Convert a legacy string token to a StateToken if needed.

        Args:
            token: The token, either a StateToken or legacy string.

        Returns:
            The coerced StateToken.
        """
        if isinstance(token, str):
            from reflex_base.state.token import BaseStateToken

            from reflex.state import State

            return BaseStateToken.from_legacy_token(token, root_state=State)  # type: ignore[return-value]
        return token

    @overload
    @deprecated("pass token as rx.BaseStateToken instead of str")
    async def get_state(self, token: str) -> "BaseState": ...

    @overload
    async def get_state(self, token: StateToken[TOKEN_TYPE]) -> TOKEN_TYPE: ...

    @overload
    @deprecated("pass token as rx.BaseStateToken instead of str")
    async def set_state(
        self,
        token: str,
        state: "BaseState",
        **context: Unpack[StateModificationContext],
    ) -> None: ...

    @overload
    async def set_state(
        self,
        token: StateToken[TOKEN_TYPE],
        state: TOKEN_TYPE,
        **context: Unpack[StateModificationContext],
    ) -> None: ...

    @overload
    @deprecated("pass token as rx.BaseStateToken instead of str")
    def modify_state(
        self, token: str, **context: Unpack[StateModificationContext]
    ) -> contextlib.AbstractAsyncContextManager["BaseState"]: ...

    @overload
    def modify_state(
        self,
        token: StateToken[TOKEN_TYPE],
        **context: Unpack[StateModificationContext],
    ) -> contextlib.AbstractAsyncContextManager[TOKEN_TYPE]: ...

    @overload
    @deprecated("pass token as rx.BaseStateToken instead of str")
    def modify_state_with_links(
        self,
        token: str,
        previous_dirty_vars: dict[str, set[str]] | None = None,
        **context: Unpack[StateModificationContext],
    ) -> contextlib.AbstractAsyncContextManager["BaseState"]: ...

    @overload
    def modify_state_with_links(
        self,
        token: StateToken[TOKEN_TYPE],
        previous_dirty_vars: dict[str, set[str]] | None = None,
        **context: Unpack[StateModificationContext],
    ) -> contextlib.AbstractAsyncContextManager[TOKEN_TYPE]: ...

    @abstractmethod
    async def get_state(self, token: StateToken[TOKEN_TYPE] | str) -> TOKEN_TYPE:
        """Get the state for a token.

        Args:
            token: The token to get the state for.

        Returns:
            The state for the token.
        """

    @abstractmethod
    async def set_state(
        self,
        token: StateToken[TOKEN_TYPE] | str,
        state: TOKEN_TYPE,
        **context: Unpack[StateModificationContext],
    ):
        """Set the state for a token.

        Args:
            token: The token to set the state for.
            state: The state to set.
            context: The state modification context.
        """

    @abstractmethod
    @contextlib.asynccontextmanager
    async def modify_state(
        self,
        token: StateToken[TOKEN_TYPE] | str,
        **context: Unpack[StateModificationContext],
    ) -> AsyncIterator[TOKEN_TYPE]:
        """Modify the state for a token while holding exclusive lock.

        Args:
            token: The token to modify the state for.
            context: The state modification context.

        Yields:
            The state for the token.
        """
        yield  # pyright: ignore[reportReturnType]

    def modify_state_with_links(
        self,
        token: StateToken[TOKEN_TYPE] | str,
        previous_dirty_vars: dict[str, set[str]] | None = None,
        **context: Unpack[StateModificationContext],
    ) -> contextlib.AbstractAsyncContextManager[TOKEN_TYPE]:
        """Modify the state for a token, including linked substates, while holding exclusive lock.

        Args:
            token: The token to modify the state for.
            previous_dirty_vars: The previously dirty vars for linked states.
            context: The state modification context.

        Returns:
            An async context manager yielding the state for the token with linked states patched in.
        """
        return _ModifyStateWithLinks(self, token, previous_dirty_vars, context)

    async def close(self):  # noqa: B027
        """Close the state manager."""

    def _reset_instance_id(self) -> None:  # noqa: B027
        """Assign a fresh instance identity when a server worker starts.

        Managers that share state between workers tell them apart by it.
        """


class _ModifyStateWithLinks(Generic[TOKEN_TYPE]):
    """Async context manager behind `StateManager.modify_state_with_links`.

    Not an `asynccontextmanager`: every event enters two of those (this one and
    the manager's `modify_state`), and building their async generators costs
    more than the locking they wrap.
    """

    __slots__ = (
        "_context",
        "_links",
        "_manager",
        "_previous_dirty_vars",
        "_state_context",
        "_token",
    )

    def __init__(
        self,
        manager: StateManager,
        token: StateToken[TOKEN_TYPE] | str,
        previous_dirty_vars: dict[str, set[str]] | None,
        context: StateModificationContext,
    ):
        """Store the arguments of `modify_state_with_links`.

        Args:
            manager: The state manager.
            token: The token to modify the state for.
            previous_dirty_vars: The previously dirty vars for linked states.
            context: The state modification context.
        """
        self._manager = manager
        self._token = token
        self._previous_dirty_vars = previous_dirty_vars
        self._context = context
        self._links: contextlib.AbstractAsyncContextManager[None] | None = None

    async def __aenter__(self) -> TOKEN_TYPE:
        """Lock the state and patch in its linked states.

        Returns:
            The root state for the token.
        """
        manager = self._manager
        token = manager._coerce_token(self._token)
        state_context = self._state_context = manager.modify_state(
            token, **self._context
        )
        root_state = await state_context.__aenter__()
        try:
            # Only a state that has links needs the shared-state imports.
            if getattr(root_state, "_reflex_internal_links", None) is not None:
                from reflex.istate.shared import SharedStateBaseInternal
                from reflex.state import BaseState

                if isinstance(root_state, BaseState):
                    shared_state = await root_state.get_state(SharedStateBaseInternal)
                    links = shared_state._modify_linked_states(
                        previous_dirty_vars=self._previous_dirty_vars
                    )
                    await links.__aenter__()
                    self._links = links
        except BaseException:
            # __aexit__ does not run when __aenter__ raises: release the lock here.
            await state_context.__aexit__(*sys.exc_info())
            raise
        return root_state

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ):
        """Release the linked states, then the state lock.

        Args:
            exc_type: The type of the exception raised in the context, if any.
            exc: The exception raised in the context, if any.
            tb: The traceback of the exception raised in the context, if any.

        Returns:
            Whether the exception raised in the context is suppressed.
        """
        suppressed = False
        if (links := self._links) is not None:
            try:
                if await links.__aexit__(exc_type, exc, tb):
                    exc_type = exc = tb = None
                    suppressed = True
            except BaseException as links_exc:
                if await self._state_context.__aexit__(
                    type(links_exc), links_exc, links_exc.__traceback__
                ):
                    return True
                raise
        return await self._state_context.__aexit__(exc_type, exc, tb) or suppressed


async def _save_after_failure(save: Coroutine[Any, Any, None]) -> None:
    """Save a failed handler's state, also when the caller is cancelled again.

    The save runs on its own task, so a second cancellation cannot abandon it
    mid-write, and the caller keeps its state lock until the save finishes.

    Args:
        save: The coroutine that saves the state.
    """
    task = asyncio.create_task(save)
    while not task.done():
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.shield(task)
    task.result()


def _release_state_tree(state: "BaseState"):
    """Clear the substate links of a purged state tree.

    Breaking the parent/substate cycles lets reference counting free the tree
    without waiting for a cyclic garbage collection.

    Args:
        state: The root of a state tree that no longer has any users.
    """
    for substate in state.substates.values():
        _release_state_tree(substate)
    state.substates.clear()


def _drop_cached_var_values(state: "BaseState") -> None:
    """Drop the computed var values cached in a state read from storage.

    The process that saved the state may have run older code, as before a hot
    reload. Its fields are kept, and its computed vars are computed again when
    read.

    Args:
        state: The state read from storage.
    """
    for computed_var in state.computed_vars.values():
        computed_var.mark_dirty(instance=state)


def _dev_hot_reload_active() -> bool:
    """Check if the backend runs in dev mode under the reflex hot reloader.

    Only there can a reload bring in new code while stored states still hold
    values cached by the old code.

    Returns:
        Whether stored cached var values may come from older code.
    """
    return (
        environment.REFLEX_ENV_MODE.get() == constants.Env.DEV
        and environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.get()
    )


def _default_token_expiration() -> int:
    """Get the default token expiration time.

    Returns:
        The default token expiration time.
    """
    return get_config().redis_token_expiration


def reset_disk_state_manager():
    """Reset the disk state manager."""
    logger.debug("Resetting disk state manager.")
    states_directory = prerequisites.get_states_dir()
    if states_directory.exists():
        for path in states_directory.iterdir():
            path.unlink()


def get_state_manager() -> StateManager:
    """Get the state manager for the app that is currently running.

    Returns:
        The state manager.
    """
    from reflex_base.event.context import EventContext

    return EventContext.get().state_manager


# A session's saved states get a new deadline once this fraction of the token
# expiration has passed since the last one.
_SESSION_RENEWAL_FRACTION = 0.1


class _SessionRenewals:
    """When the saved states of each session last got a new deadline.

    Giving a session a new deadline touches every state class of its tree, so
    a manager does it once per fraction of the token expiration rather than on
    every save. States saved in between take the deadline the session already
    has, so the session still expires as a whole. A session left idle expires
    up to that fraction of the token expiration early.
    """

    __slots__ = ("_renewed_at",)

    def __init__(self) -> None:
        """Start with no session renewed."""
        # Ordered by renewal time, the oldest first.
        self._renewed_at: dict[tuple[str, type[BaseState]], float] = {}

    def last(
        self, token: StateToken | None, now: float, token_expiration: float
    ) -> float | None:
        """Get when a session's states last got a new deadline, unless one is due.

        Args:
            token: A token of the session, if any.
            now: The current time, on the clock the manager renews with.
            token_expiration: The lifetime of a saved state in seconds.

        Returns:
            The time of the renewal, or None when the session is due a new
            deadline. Without a session, as for a standalone token with no
            siblings, one is always due.
        """
        if not isinstance(token, BaseStateToken):
            return None
        renewed_at = self._renewed_at.get((token.ident, token.cls.get_root_state()))
        if (
            renewed_at is None
            or now - renewed_at >= token_expiration * _SESSION_RENEWAL_FRACTION
        ):
            return None
        return renewed_at

    def record(
        self, token: StateToken | None, now: float, token_expiration: float
    ) -> None:
        """Remember that a session's states got a new deadline.

        Args:
            token: A token of the session, if any.
            now: The time of the renewal, on the clock the manager renews with.
            token_expiration: The lifetime of a saved state in seconds.
        """
        if not isinstance(token, BaseStateToken):
            return
        renewed_at = self._renewed_at
        session = (token.ident, token.cls.get_root_state())
        renewed_at.pop(session, None)
        renewed_at[session] = now
        # A renewal old enough for the next to be due says no more than none,
        # so the sessions that went idle do not accumulate.
        max_age = token_expiration * _SESSION_RENEWAL_FRACTION
        while renewed_at and now - next(iter(renewed_at.values())) >= max_age:
            del renewed_at[next(iter(renewed_at))]


def _session_state_keys(token: StateToken | None) -> Iterator[str]:
    """Walk all storage keys sharing the session deadline.

    Args:
        token: A state tree token, or a standalone token with no siblings.

    Yields:
        Keys for the entire tree, including branches absent from memory.
    """
    if isinstance(token, BaseStateToken):
        remaining = [token.cls.get_root_state()]
        while remaining:
            cls = remaining.pop()
            yield token._state_key(cls)
            remaining.extend(cls.get_substates())
