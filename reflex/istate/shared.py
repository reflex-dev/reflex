"""Base classes for shared / linked states."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from dataclasses import MISSING
from typing import TYPE_CHECKING, Any, Self, TypeVar

from reflex_base.constants import ROUTER_DATA, ROUTER_VARS
from reflex_base.event import Event, get_hydrate_event
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken, authorize, is_client_token
from reflex_base.utils.exceptions import ReflexRuntimeError
from reflex_base.vars.base import _delta_value_key, _owner_state

from reflex.istate.delta import _suppress_delta_recording
from reflex.istate.manager.token import BaseStateToken
from reflex.state import (
    BaseState,
    OnLoadInternalState,
    State,
    _override_base_method,
    _shared_storage_updates,
)

logger = logging.getLogger(__name__)

UPDATE_OTHER_CLIENT_TASKS: set[asyncio.Task] = set()
LINKED_STATE = TypeVar("LINKED_STATE", bound="SharedStateBaseInternal")


def _log_update_client_errors(task: asyncio.Task):
    """Log errors from updating other clients.

    Args:
        task: The asyncio task to check for errors.
    """
    try:
        task.result()
    except Exception as e:
        logger.warning(f"Error updating linked client: {e}")
    finally:
        UPDATE_OTHER_CLIENT_TASKS.discard(task)


def _do_update_other_tokens(
    affected_tokens: set[str],
    previous_dirty_vars: dict[str, set[str]],
    state_type: type[BaseState],
) -> list[asyncio.Task]:
    """Update other clients after a shared state update.

    Submit the updates in separate asyncio tasks to avoid deadlocking.

    Args:
        affected_tokens: The tokens to update.
        previous_dirty_vars: The dirty vars to apply to other clients.
        state_type: The type of the shared state.

    Returns:
        The list of asyncio tasks created to perform the updates.
    """
    app = RegistrationContext.get().app

    tasks = []
    if (event_namespace := app.event_namespace) is None:
        return tasks
    token_manager = event_namespace._token_manager

    async def _update_client(token: str):
        # Don't send updates for disconnected clients; emit_update relays the
        # delta to the owning instance if the socket lives elsewhere.
        if not await token_manager.is_token_connected(token):
            return
        async with app.modify_state(
            BaseStateToken(ident=token, cls=state_type),
            previous_dirty_vars=previous_dirty_vars,
            session_token=SessionToken.SYSTEM,
        ):
            pass

    for affected_token in affected_tokens:
        # TODO: remove disconnected clients after some time.
        t = asyncio.create_task(_update_client(affected_token))
        UPDATE_OTHER_CLIENT_TASKS.add(t)
        t.add_done_callback(_log_update_client_errors)
        tasks.append(t)
    return tasks


@contextlib.asynccontextmanager
async def _patch_state(
    original_state: BaseState, linked_state: BaseState, full_delta: bool = False
):
    """Patch the linked state into the original state's tree, restoring it afterward.

    Args:
        original_state: The original shared state.
        linked_state: The linked shared state.
        full_delta: If True, mark all Vars in linked_state dirty and resolve
            the delta from the root. This option is used when linking or unlinking
            to ensure that other computed vars in the tree pick up the newly
            linked/unlinked values.
    """
    if (original_parent_state := original_state.parent_state) is None:
        msg = "Cannot patch root state as linked state."
        raise ReflexRuntimeError(msg)

    state_name = original_state.get_name()
    original_parent_state.substates[state_name] = linked_state
    linked_parent_state = linked_state.parent_state
    linked_state.parent_state = original_parent_state
    try:
        if full_delta:
            linked_cls = type(linked_state)
            linked_state.dirty_vars.update(
                name
                for name, f in linked_cls.get_fields().items()
                if f._owner is linked_cls
            )
            linked_state.dirty_vars.update(linked_state.computed_vars)
            linked_state._mark_dirty()
        # Apply the updates into the existing state tree for rehydrate.
        # For regular linked-state events this router dirtiness is temporary:
        # it forces router-dependent computed vars to resolve for the patched
        # tree, but should not leak into the event's final delta.
        root_state = original_state._get_root_state()
        if (
            not full_delta
            and not any(
                root_state._var_dependencies.get(name)
                for name in (*ROUTER_VARS, ROUTER_DATA)
            )
            and all(
                name in ROUTER_VARS or name == ROUTER_DATA
                for name in root_state.dirty_vars
            )
            and not root_state._potentially_dirty_states
        ):
            states_to_check = [root_state]
            while states_to_check:
                state = states_to_check.pop()
                if state.computed_vars:
                    break
                states_to_check.extend(
                    state.substates[name]
                    for name in state.dirty_substates | state._always_dirty_substates
                    if name in state.substates
                )
            else:
                # There is no router-dependent or otherwise pending computed
                # work, so resolving this discarded delta cannot change state.
                yield
                return
        dirty_state_snapshots: list[
            tuple[
                BaseState,
                set[str],
                set[str],
                set[str],
                bool,
            ]
        ] = []
        states_by_name: dict[str, BaseState] = {}
        computed_var_cache_snapshots: dict[
            str, dict[str, tuple[bool, Any, bool, Any]]
        ] = {}
        if not full_delta:
            states_to_snapshot = [root_state]
            while states_to_snapshot:
                state = states_to_snapshot.pop()
                # Interval and always-dirty computed vars are valid output from
                # this refresh and must not be mistaken for temporary router dirtiness.
                computed_vars_to_preserve = state._expired_computed_vars().union(
                    state._always_dirty_computed_vars
                )
                states_by_name[state.get_full_name()] = state
                dirty_state_snapshots.append((
                    state,
                    set(state.dirty_vars),
                    set(state.dirty_substates),
                    computed_vars_to_preserve,
                    state._was_touched,
                ))
                states_to_snapshot.extend(state.substates.values())
            computed_vars_to_snapshot = {
                state.get_full_name(): (
                    dirty_vars.intersection(state.computed_vars)
                    | computed_vars_to_preserve
                    | state._interval_computed_var_names
                )
                for (
                    state,
                    dirty_vars,
                    _,
                    computed_vars_to_preserve,
                    _,
                ) in dirty_state_snapshots
            }
            # Track only caches that dirty propagation can invalidate, before
            # marking router vars deletes those cached values.
            pending_dependencies = [
                (state, name)
                for (
                    state,
                    dirty_vars,
                    _,
                    computed_vars_to_preserve,
                    _,
                ) in dirty_state_snapshots
                for name in dirty_vars | computed_vars_to_preserve
            ]
            pending_dependencies.extend((root_state, name) for name in ROUTER_VARS)
            pending_dependencies.append((root_state, ROUTER_DATA))
            seen_dependencies: set[tuple[str, str]] = set()
            while pending_dependencies:
                state, name = pending_dependencies.pop()
                dependency = (state.get_full_name(), name)
                if dependency in seen_dependencies:
                    continue
                seen_dependencies.add(dependency)
                for target_name, computed_var_name in state._var_dependencies.get(
                    name, ()
                ):
                    target_state = states_by_name.get(target_name)
                    if target_state is None:
                        continue
                    target_vars = computed_vars_to_snapshot[target_name]
                    target_vars.add(computed_var_name)
                    pending_dependencies.append((target_state, computed_var_name))
            for (
                state,
                _,
                _,
                _,
                _,
            ) in dirty_state_snapshots:
                computed_var_cache_snapshots[state.get_full_name()] = {
                    name: (
                        hasattr(state, state.computed_vars[name]._cache_attr),
                        getattr(state, state.computed_vars[name]._cache_attr, None),
                        hasattr(state, state.computed_vars[name]._last_updated_attr),
                        getattr(
                            state, state.computed_vars[name]._last_updated_attr, None
                        ),
                    )
                    for name in computed_vars_to_snapshot[state.get_full_name()]
                }
        root_state.dirty_vars.update(ROUTER_VARS)
        root_state.dirty_vars.add(ROUTER_DATA)
        root_state._mark_dirty()
        router_dirty_snapshots: list[
            tuple[
                BaseState,
                set[str],
                set[str],
                set[str],
                set[str],
                set[str],
                dict[str, tuple[bool, Any]],
                dict[str, tuple[bool, Any, bool, Any]],
            ]
        ] = []
        if not full_delta:
            for (
                state,
                dirty_vars,
                dirty_substates,
                computed_vars_to_preserve,
                _,
            ) in dirty_state_snapshots:
                computed_var_snapshots = computed_var_cache_snapshots[
                    state.get_full_name()
                ]
                router_dirty_vars = (
                    state.dirty_vars - dirty_vars - computed_vars_to_preserve
                )
                router_computed_snapshots = {
                    name: (
                        computed_var_snapshots[name][0],
                        _delta_value_key(computed_var_snapshots[name][1])
                        if computed_var_snapshots[name][0]
                        else None,
                    )
                    for name in router_dirty_vars.intersection(computed_var_snapshots)
                }
                router_dirty_snapshots.append((
                    state,
                    dirty_vars,
                    dirty_substates,
                    router_dirty_vars,
                    state.dirty_substates - dirty_substates,
                    computed_vars_to_preserve,
                    router_computed_snapshots,
                    computed_var_snapshots,
                ))
        storage_updates: set[tuple[str, str]] = set()
        storage_updates_token = _shared_storage_updates.set(storage_updates)
        try:
            try:
                # The delta is discarded: it is only resolved to refresh computed vars,
                # so its values must not count as sent to the client.
                with _suppress_delta_recording():
                    await root_state._get_resolved_delta()
            finally:
                _shared_storage_updates.reset(storage_updates_token)
        except BaseException:
            if not full_delta:
                for (
                    state,
                    dirty_vars,
                    dirty_substates,
                    _,
                    was_touched,
                ) in dirty_state_snapshots:
                    computed_var_snapshots = computed_var_cache_snapshots[
                        state.get_full_name()
                    ]
                    state.dirty_vars = dirty_vars
                    state.dirty_substates = dirty_substates
                    state._was_touched = was_touched
                    for name, (
                        had_cache,
                        cached_value,
                        had_last_updated,
                        last_updated,
                    ) in computed_var_snapshots.items():
                        computed_var = state.computed_vars[name]
                        if had_cache:
                            setattr(state, computed_var._cache_attr, cached_value)
                        else:
                            with contextlib.suppress(AttributeError):
                                delattr(state, computed_var._cache_attr)
                        if had_last_updated:
                            setattr(
                                state,
                                computed_var._last_updated_attr,
                                last_updated,
                            )
                        else:
                            with contextlib.suppress(AttributeError):
                                delattr(state, computed_var._last_updated_attr)
            raise
        else:
            if not full_delta:
                refreshed_states: list[BaseState] = []
                for (
                    state,
                    dirty_vars,
                    dirty_substates,
                    router_dirty_vars,
                    _,
                    computed_vars_to_preserve,
                    router_computed_snapshots,
                    computed_var_snapshots,
                ) in router_dirty_snapshots:
                    computed_vars_refreshed = set(computed_vars_to_preserve) | (
                        state.dirty_vars - router_dirty_vars
                    ).intersection(state.computed_vars)
                    computed_vars_refreshed.update(
                        name
                        for name in state._interval_computed_var_names
                        if (
                            computed_var_snapshots[name][2]
                            != hasattr(
                                state,
                                state.computed_vars[name]._last_updated_attr,
                            )
                            or computed_var_snapshots[name][3]
                            != getattr(
                                state,
                                state.computed_vars[name]._last_updated_attr,
                                None,
                            )
                        )
                    )
                    computed_vars_refreshed.update(
                        name
                        for name, (
                            had_cache,
                            cached_value_key,
                        ) in router_computed_snapshots.items()
                        if hasattr(state, state.computed_vars[name]._cache_attr)
                        and (
                            not had_cache
                            or cached_value_key
                            != _delta_value_key(
                                getattr(state, state.computed_vars[name]._cache_attr)
                            )
                        )
                    )
                    field_vars_refreshed = {
                        var_name
                        for state_name, var_name in storage_updates
                        if state_name == state.get_full_name()
                        and var_name not in state.computed_vars
                    }
                    if computed_vars_refreshed or field_vars_refreshed:
                        refreshed_states.append(state)
                    state.dirty_vars = (
                        dirty_vars
                        | computed_vars_to_preserve
                        | computed_vars_refreshed
                        | field_vars_refreshed
                    )
                    state.dirty_substates = dirty_substates
                for refreshed_state in refreshed_states:
                    state = refreshed_state
                    while state.parent_state is not None:
                        state.parent_state.dirty_substates.add(state.get_name())
                        state = state.parent_state
        yield
    finally:
        original_parent_state.substates[state_name] = original_state
        linked_state.parent_state = linked_parent_state
        # Computed vars reading this state cached the linked state's values:
        # recompute them from the original state it is swapped back for.
        original_cls = type(original_state)
        original_state._mark_dirty_computed_vars(
            name
            for name, f in original_cls.get_fields().items()
            if f._owner is original_cls
        )


class SharedStateBaseInternal(State):
    """The private base state for all shared states."""

    # Per-event bookkeeping: neither tracked nor persisted.
    __slots__ = (
        "_exit_stack",
        "_held_locks",
        "_held_locks_lock",
        "_previous_dirty_vars",
    )
    if TYPE_CHECKING:
        _exit_stack: contextlib.AsyncExitStack | None
        _held_locks: dict[str, dict[type[BaseState], BaseState]] | None
        _held_locks_lock: asyncio.Lock
        # The dirty vars of the last event, applied to linked clients; None
        # outside of shared states.
        _previous_dirty_vars: set[str] | None

    @_override_base_method
    def _init_bookkeeping(self, parent_state: BaseState | None = None) -> None:
        """Initialize the instance bookkeeping slots.

        Args:
            parent_state: The parent state.
        """
        super()._init_bookkeeping(parent_state)
        self._exit_stack = None
        self._held_locks = None
        self._held_locks_lock = asyncio.Lock()
        self._previous_dirty_vars = None

    @_override_base_method
    def _clean(self):
        """Override BaseState._clean to track the last set of dirty vars.

        This is necessary for applying dirty vars from one event to other linked states.
        """
        if (previous_dirty_vars := self._previous_dirty_vars) is not None:
            previous_dirty_vars.clear()
            previous_dirty_vars.update(self.dirty_vars)
        super()._clean()

    def _rehydrate(self):
        """Get the events to rehydrate the state.

        Returns:
            The events to rehydrate the state (these should be returned/yielded).
        """
        return [
            Event(
                name=get_hydrate_event(self._get_root_state()),
            ),
            OnLoadInternalState.set_is_hydrated(True),
        ]

    async def _resolve_linked_state(
        self, state_cls: type["BaseState"], linked_token: str
    ) -> "BaseState":
        """Load and patch a linked state that was not pre-loaded in the tree.

        Called by State._get_state_from_redis when a state in
        _reflex_internal_links is not yet in the cache. This loads the
        private copy into the tree first, then patches the linked version
        on top of it via _internal_patch_linked_state.

        Args:
            state_cls: The shared state class to resolve.
            linked_token: The shared token the state is linked to.

        Returns:
            The linked state instance, patched into the current tree.

        Raises:
            ReflexRuntimeError: If the resolved state is not a SharedState.
        """
        root_state = self._get_root_state()

        # Load the private copy into the tree so _internal_patch_linked_state
        # has an original to swap out (needed for unlink / restore).
        original_state = await BaseState._get_state_from_redis(root_state, state_cls)

        if isinstance(original_state, SharedStateBaseInternal):
            return await original_state._internal_patch_linked_state(linked_token)

        msg = f"Failed to resolve linked state {state_cls.get_full_name()} for token {linked_token}: state does not inherit from rx.SharedState"
        raise ReflexRuntimeError(msg)

    async def _link_to(self, token: str) -> Self:
        """Link this shared state to a token.

        After linking, subsequent access to this shared state will affect the
        linked token's state, and cause changes to be propagated to all other
        clients linked to that token.

        Args:
            token: The token to link to (Cannot contain underscore characters).

        Returns:
            The newly linked state.

        Raises:
            ReflexRuntimeError: If linking fails or token is invalid.
        """
        if not token:
            msg = "Cannot link shared state to empty token."
            raise ReflexRuntimeError(msg)
        if not isinstance(self, SharedState):
            msg = "Can only link SharedState instances."
            raise ReflexRuntimeError(msg)
        if self._linked_to == token:
            return self  # already linked to this token
        if is_client_token(token):
            # A link to a client token reaches that client's own state. Check
            # before the earlier link changes, so a rejected link keeps it.
            authorize(EventContext.get().session_token, token)
        if self._linked_to and self._linked_to != token:
            # Disassociate from previous linked token since unlink will not be called.
            self._linked_from.discard(self.rx_router_session.client_token)
        # TODO: Change StateManager to accept token + class instead of combining them in a string.
        if "_" in token:
            msg = f"Invalid token {token} for linking state {self.get_full_name()}, cannot use underscore (_) in the token name."
            raise ReflexRuntimeError(msg)

        # Associate substate with the given link token.
        state_name = self.get_full_name()
        if self._reflex_internal_links is None:
            self._reflex_internal_links = {}
        self._reflex_internal_links[state_name] = token
        return await self._internal_patch_linked_state(token, full_delta=True)

    async def _unlink(self):
        """Unlink this shared state from its linked token.

        Returns:
            The events to rehydrate the state after unlinking (these should be returned/yielded).
        """
        from reflex.istate.manager import get_state_manager

        if not isinstance(self, SharedState):
            msg = "Can only unlink SharedState instances."
            raise ReflexRuntimeError(msg)

        state_name = self.get_full_name()
        if (
            not self._reflex_internal_links
            or state_name not in self._reflex_internal_links
        ):
            msg = f"State {state_name} is not linked and cannot be unlinked."
            raise ReflexRuntimeError(msg)

        # Break the linkage for future events.
        self._reflex_internal_links.pop(state_name)
        self._linked_from.discard(self.rx_router_session.client_token)

        # Patch in the original state, apply updates, then rehydrate.
        private_root_state = await get_state_manager().get_state(
            BaseStateToken(
                ident=self.rx_router_session.client_token,
                cls=type(self),
            )
        )
        private_state = await private_root_state.get_state(type(self))
        async with _patch_state(
            original_state=self,
            linked_state=private_state,
            full_delta=True,
        ):
            return self._rehydrate()

    def _linked_locks_holder(self) -> "SharedStateBaseInternal":
        """Get the state holding the locks on the linked states of this tree.

        Returns:
            The SharedStateBaseInternal instance of this state's tree.
        """
        return _owner_state(self, SharedStateBaseInternal)

    async def _internal_patch_linked_state(
        self, token: str, full_delta: bool = False
    ) -> Self:
        """Load and replace this state with the linked state for a given token.

        Must be called inside a `_modify_linked_states` context, to ensure locks are
        released after the event is done processing.

        Args:
            token: The token of the linked state.
            full_delta: If True, mark all Vars in linked_state dirty and resolve
                delta to update cached computed vars

        Returns:
            The state that was linked into the tree.
        """
        from reflex.istate.manager import get_state_manager

        holder = self._linked_locks_holder()
        if holder._exit_stack is None or holder._held_locks is None:
            msg = "Cannot link shared state outside of _modify_linked_states context."
            raise ReflexRuntimeError(msg)

        linked_root_state = None

        # Get the newly linked state and update pointers/delta for subsequent events.
        if token not in holder._held_locks:
            async with holder._held_locks_lock:
                if token not in holder._held_locks:
                    linked_root_state = await holder._exit_stack.enter_async_context(
                        get_state_manager().modify_state(
                            BaseStateToken(ident=token, cls=type(self))
                        )
                    )
                    holder._held_locks.setdefault(token, {})
                    # Set client_token on the linked root so that subsequent get_state
                    # calls when directly modifying a linked token will load the
                    # associated instance.
                    if (
                        session := linked_root_state.rx_router_session
                    ).client_token != token:
                        import dataclasses as dc

                        linked_root_state.rx_router_session = dc.replace(
                            session, client_token=token
                        )
        if linked_root_state is None:
            linked_root_state = await get_state_manager().get_state(
                BaseStateToken(ident=token, cls=type(self))
            )
        linked_state = await linked_root_state.get_state(type(self))
        if not isinstance(linked_state, SharedState):
            msg = f"Linked state for token {token} is not a SharedState."
            raise ReflexRuntimeError(msg)
        # Avoid unnecessary dirtiness of shared state when there are no changes.
        if type(self) not in holder._held_locks[token]:
            holder._held_locks[token][type(self)] = linked_state
        if self.rx_router_session.client_token not in linked_state._linked_from:
            linked_state._linked_from.add(self.rx_router_session.client_token)
        if linked_state._linked_to != token:
            linked_state._linked_to = token
        await holder._exit_stack.enter_async_context(
            _patch_state(
                original_state=self,
                linked_state=linked_state,
                full_delta=full_delta,
            )
        )
        return linked_state

    def _held_locks_linked_states(self) -> list["SharedState"]:
        """Get all linked states currently held by this state.

        Returns:
            The list of linked states currently held.
        """
        if (held_locks := self._linked_locks_holder()._held_locks) is None:
            return []
        return [
            linked_state
            for linked_state_cls_to_instance in held_locks.values()
            for linked_state in linked_state_cls_to_instance.values()
            if isinstance(linked_state, SharedState)
        ]

    @contextlib.asynccontextmanager
    async def _modify_linked_states(
        self, previous_dirty_vars: dict[str, set[str]] | None = None
    ) -> AsyncIterator[None]:
        """Take lock, fetch all linked states, and patch them into the current state tree.

        If previous_dirty_vars is NOT provided, then any dirty vars after
        exiting the context will be applied to all other clients linked to this
        state's linked token.

        Args:
            previous_dirty_vars: When apply linked state changes to other
                tokens, provide mapping of state full_name to set of dirty vars.

        Yields:
            None.
        """
        holder = self._linked_locks_holder()
        if holder._exit_stack is not None:
            msg = "Cannot nest _modify_linked_states contexts."
            raise ReflexRuntimeError(msg)
        if self._reflex_internal_links is None:
            msg = "No linked states to modify."
            raise ReflexRuntimeError(msg)
        holder._exit_stack = exit_stack = contextlib.AsyncExitStack()
        holder._held_locks = {}
        current_dirty_vars: dict[str, set[str]] = {}
        affected_tokens: set[str] = set()
        try:
            # Entered before any lock is taken, so a failure (or a cancellation
            # while waiting on a later linked token's lock) releases the locks
            # and reverts the patches taken so far.
            async with exit_stack:
                # Go through all linked states and patch them in if they are present in the tree
                for (
                    linked_state_name,
                    linked_token,
                ) in self._reflex_internal_links.items():
                    linked_state_cls: type[SharedState] = (
                        self.get_root_state().get_class_substate(  # pyright: ignore[reportAssignmentType]
                            linked_state_name
                        )
                    )
                    try:
                        original_state = self._get_state_from_cache(linked_state_cls)
                    except ValueError:
                        # This state wasn't required for processing the event.
                        continue
                    linked_state = await original_state._internal_patch_linked_state(
                        linked_token
                    )
                    if (
                        previous_dirty_vars
                        and (dv := previous_dirty_vars.get(linked_state_name))
                        is not None
                    ):
                        linked_state.dirty_vars.update(dv)
                        linked_state._mark_dirty()
                yield None
                # Collect dirty vars and other affected clients that need to be updated.
                for linked_state in self._held_locks_linked_states():
                    if linked_state._previous_dirty_vars is not None:
                        current_dirty_vars[linked_state.get_full_name()] = set(
                            linked_state._previous_dirty_vars
                        )
                    if (
                        linked_state._was_touched
                        or linked_state._previous_dirty_vars is not None
                    ):
                        affected_tokens.update(
                            token
                            for token in linked_state._linked_from
                            if token != self.rx_router_session.client_token
                        )
                # When modifying a shared token directly (empty _reflex_internal_links),
                # the held locks will be empty. Check SharedState substates for linked
                # clients that need to be notified.
                if not self._reflex_internal_links:
                    shared_state_base_internal = await self.get_state(
                        SharedStateBaseInternal
                    )
                    if not isinstance(
                        shared_state_base_internal, SharedStateBaseInternal
                    ):
                        msg = "Expected SharedStateBaseInternal in substates."
                        raise ReflexRuntimeError(msg)
                    # Collect affected tokens from all potentially linked states.
                    shared_state_base_internal._collect_shared_token_updates(
                        affected_tokens, current_dirty_vars
                    )
        finally:
            # Both reset together: one is never set without the other, and the
            # held states belong to other clients' trees.
            holder._exit_stack = None
            holder._held_locks = None

        # Only propagate dirty vars when we are not already propagating from
        # another state, and only when some other client is linked: every event
        # in an app that defines a SharedState lands here, most with nothing to
        # propagate and no need for the registered App the fan-out reads.
        if previous_dirty_vars is None and affected_tokens:
            _do_update_other_tokens(
                affected_tokens=affected_tokens,
                previous_dirty_vars=current_dirty_vars,
                state_type=type(self),
            )

    def _collect_shared_token_updates(
        self,
        affected_tokens: set[str],
        current_dirty_vars: dict[str, set[str]],
    ) -> None:
        """Recursively collect dirty vars and linked clients from SharedState substates.

        When a shared state is modified directly by its shared token (rather than
        through a private client token), the held locks are empty so the normal
        collection loop above finds nothing. This method recursively checks
        SharedState substates for linked clients that need to be notified.

        Args:
            affected_tokens: Set to update with client tokens that need notification.
            current_dirty_vars: Dict to update with dirty var mappings per state.
        """
        for substate in self.substates.values():
            if not isinstance(substate, SharedState):
                continue
            if substate._linked_from:
                if substate._previous_dirty_vars:
                    current_dirty_vars[substate.get_full_name()] = set(
                        substate._previous_dirty_vars
                    )
                if substate._was_touched or substate._previous_dirty_vars:
                    affected_tokens.update(substate._linked_from)
            substate._collect_shared_token_updates(affected_tokens, current_dirty_vars)


class SharedState(SharedStateBaseInternal, mixin=True):
    """Mixin for defining new shared states."""

    _linked_from: set[str] = set()
    _linked_to: str = ""

    @_override_base_method
    def _init_bookkeeping(self, parent_state: BaseState | None = None) -> None:
        """Initialize the instance bookkeeping slots, tracking the last dirty vars.

        Args:
            parent_state: The parent state.
        """
        super()._init_bookkeeping(parent_state)
        self._previous_dirty_vars = set()

    @classmethod
    def __init_subclass__(cls, **kwargs):
        """Initialize subclass and set up shared state fields.

        Args:
            **kwargs: The kwargs to pass to the init_subclass method.
        """
        kwargs["mixin"] = False
        cls._mixin = False
        super().__init_subclass__(**kwargs)
        root_state = cls.get_root_state()
        links = root_state.get_fields()["_reflex_internal_links"]
        if links.default is None:
            # Linked states in the app: every client gets a links dict.
            links.default, links.default_factory = MISSING, dict
        if root_state is State:
            # Always fetch SharedStateBaseInternal to access
            # `_modify_linked_states` without having to use `.get_state()` which
            # pulls in all linked states and substates which may not actually be
            # accessed for this event.
            root_state._always_dirty_substates.add(SharedStateBaseInternal.get_name())
