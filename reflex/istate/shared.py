"""Base classes for shared / linked states."""

import asyncio
import contextlib
import dataclasses
import logging
from collections.abc import AsyncIterator
from dataclasses import MISSING
from operator import itemgetter
from typing import TYPE_CHECKING, Self, TypeVar, cast

from reflex_base.constants import ROUTER_DATA, ROUTER_VARS
from reflex_base.event import Event, get_hydrate_event
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken, authorize, is_client_token
from reflex_base.state.delta import _suppress_delta_recording
from reflex_base.state.proxy import _forget_tree_lock
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import ReflexRuntimeError
from reflex_base.vars.base import _owner_state

from reflex.state import BaseState, OnLoadInternalState, State, _override_base_method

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
    # The linked state is in this client's tree for now.
    _forget_tree_lock(linked_state)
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
        # Recompute what reads the router for this client's tree. The router
        # itself is unchanged, so it stays out of the delta.
        root_state = original_state._get_root_state()
        root_state._mark_dirty_computed_vars((*ROUTER_VARS, ROUTER_DATA))
        # The delta is discarded: it is only resolved to refresh computed vars,
        # so its values must not count as sent to the client.
        with _suppress_delta_recording():
            await root_state._get_resolved_delta()
        yield
    finally:
        original_parent_state.substates[state_name] = original_state
        linked_state.parent_state = linked_parent_state
        _forget_tree_lock(linked_state)
        # Computed vars reading this state cached the linked state's values:
        # recompute them from the original state it is swapped back for.
        original_cls = type(original_state)
        original_state._mark_dirty_computed_vars(
            name
            for name, f in original_cls.get_fields().items()
            if f._owner is original_cls
        )


_EMPTY_SNAPSHOT_VARS: frozenset[str] = frozenset()
_Snapshot = tuple[bool, frozenset[str], tuple[tuple[str, object], ...], int]


def _state_snapshot(state: BaseState) -> _Snapshot:
    """Capture dirty-tracking markers of a state at lock acquisition.

    Args:
        state: The state instance to snapshot.

    Returns:
        A tuple of (_was_touched, dirty_vars, dirty_values_by_id, _mutations).
    """
    dirty_vars = state.dirty_vars
    if not dirty_vars:
        return (state._was_touched, _EMPTY_SNAPSHOT_VARS, (), state._mutations)
    state_dict = state.__dict__
    return (
        state._was_touched,
        frozenset(dirty_vars),
        tuple((name, state_dict.get(name)) for name in sorted(dirty_vars)),
        state._mutations,
    )


def _snapshot_matches(state: BaseState, snap: _Snapshot) -> bool:
    """Return whether a state is unchanged relative to an earlier snapshot.

    Args:
        state: The state instance to check.
        snap: The snapshot captured at lock acquisition.

    Returns:
        True if no fields or tracked mutables changed since ``snap``.
    """
    was_touched, dirty_vars, dirty_values, mutations = snap
    if (
        state._was_touched != was_touched
        or state._mutations != mutations
        or state.dirty_vars != dirty_vars
    ):
        return False
    if not dirty_values:
        return True
    state_dict = state.__dict__
    return all(state_dict.get(name) is value for name, value in dirty_values)


@dataclasses.dataclass(slots=True)
class _HeldToken:
    """Bookkeeping for one linked token lock held during an event."""

    exit_stack: contextlib.AsyncExitStack
    root_state: BaseState
    states: dict[type[BaseState], "SharedState"] = dataclasses.field(
        default_factory=dict
    )
    patches: list[tuple["SharedStateBaseInternal", bool]] = dataclasses.field(
        default_factory=list
    )
    snapshots: dict[int, _Snapshot] = dataclasses.field(default_factory=dict)
    in_setup: int = 0


def _is_held_token_releasable(
    held: _HeldToken, target_state: "SharedStateBaseInternal"
) -> bool:
    """Return whether a higher-ordered held token lock can be safely released.

    Args:
        held: The held token bookkeeping to check.
        target_state: The state currently requesting a lower-ordered token.

    Returns:
        True if the held token is idle, unmutated, and unrelated to target_state's ancestors.
    """
    if held.in_setup:
        return False
    held_state_ids = {id(state) for state in held.states.values()}
    node: BaseState | None = target_state
    while node is not None:
        if id(node) in held_state_ids:
            return False
        node = node.parent_state

    stack: list[BaseState] = [held.root_state, *held.states.values()]
    seen: set[int] = set()
    while stack:
        state = stack.pop()
        state_id = id(state)
        if state_id in seen:
            continue
        seen.add(state_id)
        if (snap := held.snapshots.get(state_id)) is not None:
            if not _snapshot_matches(state, snap):
                return False
        elif state._was_touched or state.dirty_vars:
            return False
        stack.extend(state.substates.values())
    return True


async def _acquire_token_lock(
    holder: "SharedStateBaseInternal",
    token: str,
    state_cls: type[BaseState],
) -> _HeldToken:
    """Acquire a state lock for a linked token and register it on holder.

    Args:
        holder: The SharedStateBaseInternal tracking locks for this event.
        token: The linked token to lock.
        state_cls: The shared state class associated with the token.

    Returns:
        The newly registered _HeldToken bookkeeping record.

    Raises:
        ReflexRuntimeError: If called outside `_modify_linked_states`.
    """
    if holder._exit_stack is None or holder._held_locks is None:
        msg = "Cannot link shared state outside of _modify_linked_states context."
        raise ReflexRuntimeError(msg)

    ctx = EventContext.get()
    token_stack = contextlib.AsyncExitStack()
    try:
        linked_root_state: BaseState = await token_stack.enter_async_context(
            ctx.modify_state(
                BaseStateToken(ident=token, cls=state_cls),
                with_links=False,
            )
        )
    except BaseException:
        await token_stack.aclose()
        raise

    # Set client_token on the linked root so that subsequent get_state calls
    # when directly modifying a linked token will load the associated instance.
    if (session := linked_root_state.rx_router_session).client_token != token:
        linked_root_state.rx_router_session = dataclasses.replace(
            session, client_token=token
        )

    holder._exit_stack.push_async_exit(token_stack)
    held = _HeldToken(
        exit_stack=token_stack,
        root_state=linked_root_state,
        snapshots={id(linked_root_state): _state_snapshot(linked_root_state)},
    )
    holder._held_locks[token] = held
    return held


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
        _held_locks: dict[str, _HeldToken] | None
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
        previous_linked = bool(self._linked_to and self._linked_to != token)
        client_token = self.rx_router_session.client_token
        # TODO: Change StateManager to accept token + class instead of combining them in a string.
        if "_" in token:
            msg = f"Invalid token {token} for linking state {self.get_full_name()}, cannot use underscore (_) in the token name."
            raise ReflexRuntimeError(msg)

        # Associate substate with the given link token, rolling back if locking fails.
        state_name = self.get_full_name()
        had_links = self._reflex_internal_links is not None
        if self._reflex_internal_links is None:
            self._reflex_internal_links = {}
        previous_token = self._reflex_internal_links.get(state_name)
        self._reflex_internal_links[state_name] = token
        try:
            linked_state = await self._internal_patch_linked_state(
                token, full_delta=True
            )
        except BaseException:
            if not had_links:
                self._reflex_internal_links = None
            elif previous_token is None:
                self._reflex_internal_links.pop(state_name, None)
            else:
                self._reflex_internal_links[state_name] = previous_token
            raise
        if previous_linked:
            # Disassociate from previous linked token since unlink will not be called.
            self._linked_from.discard(client_token)
        return linked_state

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

    async def _patch_into_held_token(
        self,
        held: _HeldToken,
        token: str,
        full_delta: bool,
        existing_state: "SharedState | None" = None,
    ) -> Self:
        """Resolve and patch this state into a held linked token lock.

        Args:
            held: The held token bookkeeping record.
            token: The token of the linked state.
            full_delta: Whether to resolve a full delta for computed vars.
            existing_state: Previously held SharedState instance to refresh in place
                if re-acquiring from storage returns a distinct object.

        Returns:
            The linked state patched into the tree.

        Raises:
            ReflexRuntimeError: If the resolved state is not a SharedState.
        """
        if type(self) in held.states:
            linked_state = held.states[type(self)]
        else:
            resolved = await held.root_state.get_state(type(self))
            if not isinstance(resolved, SharedState):
                msg = f"Linked state for token {token} is not a SharedState."
                raise ReflexRuntimeError(msg)
            if existing_state is not None and resolved is not existing_state:
                existing_state._take_place_of(resolved)
                linked_state = existing_state
            else:
                linked_state = resolved
            held.states[type(self)] = linked_state

        if self.rx_router_session.client_token not in linked_state._linked_from:
            linked_state._linked_from.add(self.rx_router_session.client_token)
        if linked_state._linked_to != token:
            linked_state._linked_to = token
        await held.exit_stack.enter_async_context(
            _patch_state(
                original_state=self,
                linked_state=linked_state,
                full_delta=full_delta,
            )
        )
        # Snapshot after link bookkeeping and _patch_state so a same-handler
        # _link_to with no user mutations stays safely releasable.
        held.snapshots.setdefault(id(linked_state), _state_snapshot(linked_state))
        held.patches.append((self, full_delta))
        return cast(Self, linked_state)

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

        Raises:
            ReflexRuntimeError: If called outside `_modify_linked_states` or the
                resolved state is not a SharedState.
        """
        holder = self._linked_locks_holder()
        if holder._exit_stack is None or holder._held_locks is None:
            msg = "Cannot link shared state outside of _modify_linked_states context."
            raise ReflexRuntimeError(msg)

        released: list[
            tuple[
                str,
                list[tuple[SharedStateBaseInternal, bool]],
                dict[type[BaseState], SharedState],
            ]
        ] = []
        reacquired: list[
            tuple[
                str,
                _HeldToken,
                list[tuple[SharedStateBaseInternal, bool]],
                dict[type[BaseState], SharedState],
            ]
        ] = []
        held: _HeldToken | None = None
        pending_exc: Exception | None = None

        async with holder._held_locks_lock:
            if (held := holder._held_locks.get(token)) is None:
                higher_tokens = {t for t in holder._held_locks if t > token}
                if higher_tokens and all(
                    _is_held_token_releasable(holder._held_locks[t], self)
                    for t in higher_tokens
                ):
                    # Temporarily release clean higher-ordered locks in LIFO order,
                    # then acquire `token` and re-acquire them in canonical order.
                    for t in reversed(list(holder._held_locks)):
                        if t in higher_tokens:
                            higher_held = holder._held_locks.pop(t)
                            released.append((
                                t,
                                higher_held.patches,
                                higher_held.states,
                            ))
                            await higher_held.exit_stack.aclose()
                    released.sort(key=itemgetter(0))

                try:
                    held = await _acquire_token_lock(holder, token, type(self))
                    held.in_setup += 1
                    for rel_token, patches, old_states in released:
                        rel_cls = type(patches[0][0]) if patches else type(self)
                        rel_held = await _acquire_token_lock(holder, rel_token, rel_cls)
                        rel_held.in_setup += 1
                        reacquired.append((rel_token, rel_held, patches, old_states))
                except Exception as exc:
                    pending_exc = exc
                    # Best-effort restore of temporarily released locks so callers
                    # catching the error keep their earlier linked states patched.
                    for rel_token, patches, old_states in released:
                        if rel_token not in holder._held_locks:
                            with contextlib.suppress(Exception):
                                rel_cls = type(patches[0][0]) if patches else type(self)
                                rel_held = await _acquire_token_lock(
                                    holder, rel_token, rel_cls
                                )
                                rel_held.in_setup += 1
                                reacquired.append((
                                    rel_token,
                                    rel_held,
                                    patches,
                                    old_states,
                                ))
                except BaseException:
                    if held is not None:
                        held.in_setup -= 1
                    for _, rel_held, _, _ in reacquired:
                        rel_held.in_setup -= 1
                    raise
            else:
                held.in_setup += 1

        try:
            for rel_token, rel_held, patches, old_states in reacquired:
                for orig_state, orig_full_delta in patches:
                    await orig_state._patch_into_held_token(
                        rel_held,
                        rel_token,
                        orig_full_delta,
                        existing_state=old_states.get(type(orig_state)),
                    )
            if pending_exc is not None:
                raise pending_exc
            assert held is not None
            return await self._patch_into_held_token(held, token, full_delta)
        finally:
            if held is not None:
                held.in_setup -= 1
            for _, rel_held, _, _ in reacquired:
                rel_held.in_setup -= 1

    def _held_locks_linked_states(self) -> list["SharedState"]:
        """Get all linked states currently held by this state.

        Returns:
            The list of linked states currently held.
        """
        if (held_locks := self._linked_locks_holder()._held_locks) is None:
            return []
        return [
            linked_state
            for held in held_locks.values()
            for linked_state in held.states.values()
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
                # Go through all linked states in canonical token order so concurrent
                # clients do not acquire locks in opposite orders.
                link_items = self._reflex_internal_links.items()
                ordered_links = (
                    sorted(link_items, key=itemgetter(1, 0))
                    if len(self._reflex_internal_links) > 1
                    else link_items
                )
                for linked_state_name, linked_token in ordered_links:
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
