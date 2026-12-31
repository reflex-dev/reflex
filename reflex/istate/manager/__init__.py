"""State manager for managing client states."""

import asyncio
import contextlib
import dataclasses
import logging
import sys
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Collection, Coroutine, Iterable, Mapping
from types import TracebackType
from typing import TYPE_CHECKING, Any, Generic, TypedDict, overload

from reflex_base import constants
from reflex_base.config import get_config
from reflex_base.environment import environment
from reflex_base.event import Event
from reflex_base.state.token import TOKEN_TYPE, StateToken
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


def _dependent_computed_vars(
    fresh_classes: Iterable[type["BaseState"]],
) -> list[tuple[str, str]]:
    """Return computed vars depending on any var of ``fresh_classes``, transitively.

    Args:
        fresh_classes: State classes created fresh instead of restored.

    Returns:
        ``(state_full_name, computed_var_name)`` pairs to invalidate.
    """
    pending: list[tuple[type[BaseState], str, str]] = []
    seen: set[tuple[str, str]] = set()
    for state_cls in fresh_classes:
        root_cls = state_cls.get_root_state()
        for dependents in state_cls._var_dependencies.values():
            for dep in dependents:
                if dep not in seen:
                    seen.add(dep)
                    pending.append((root_cls, dep[0], dep[1]))

    result: list[tuple[str, str]] = []
    while pending:
        root_cls, state_name, cvar_name = pending.pop()
        result.append((state_name, cvar_name))
        with contextlib.suppress(ValueError):
            target_cls = root_cls.get_class_substate(state_name)
            for dep in target_cls._var_dependencies.get(cvar_name, ()):
                if dep not in seen:
                    seen.add(dep)
                    pending.append((root_cls, dep[0], dep[1]))
    return result


def _invalidate_dependent_computed_vars(
    states_by_name: Mapping[str, "BaseState"],
    dependents: Iterable[tuple[str, str]],
    fresh_names: Collection[str],
    *,
    loaded_names: Collection[str] | None = None,
) -> dict[str, set[str]]:
    """Invalidate cached computed vars on restored states depending on fresh states.

    Args:
        states_by_name: Loaded state instances keyed by full state name.
        dependents: ``(state_full_name, computed_var_name)`` pairs to invalidate.
        fresh_names: Full names of states created fresh during this load.
        loaded_names: Full names of states deserialized from storage during this
            load. When provided, an uncached in-memory instance not in this set
            keeps its entry pending until storage is actually inspected or written.

    Returns:
        Mapping of state full name to computed var names that still need to be
        invalidated later (not loaded yet, or cleared in memory but not yet
        persisted back to storage).
    """
    pending: dict[str, set[str]] = {}
    for state_name, cvar_name in dependents:
        if state_name in fresh_names:
            continue
        target = states_by_name.get(state_name)
        if target is None:
            pending.setdefault(state_name, set()).add(cvar_name)
            continue
        computed_var = target.computed_vars.get(cvar_name)
        if computed_var is not None and computed_var._cache_attr in target.__dict__:
            computed_var.mark_dirty(instance=target)
            target.dirty_vars.add(cvar_name)
            target._mark_ancestors_dirty()
            target._was_touched = True
            pending.setdefault(state_name, set()).add(cvar_name)
        elif loaded_names is not None and state_name not in loaded_names:
            pending.setdefault(state_name, set()).add(cvar_name)
    return pending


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
