"""Base classes for shared / linked states."""

import asyncio
import contextlib
import hashlib
import logging
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import MISSING
from typing import TYPE_CHECKING, Self, TypeVar, cast
from urllib.parse import quote

from reflex_base.constants import ROUTER_DATA, ROUTER_VARS
from reflex_base.environment import environment
from reflex_base.event import Event, get_hydrate_event
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext
from reflex_base.session import SHARED_TOKEN_PREFIX, SessionToken
from reflex_base.state.delta import _suppress_delta_recording
from reflex_base.state.proxy import _forget_tree_lock
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import ReflexRuntimeError
from reflex_base.vars.base import _owner_state

from reflex.state import BaseState, OnLoadInternalState, State, _override_base_method

if TYPE_CHECKING:
    from reflex.app import App

logger = logging.getLogger(__name__)

UPDATE_OTHER_CLIENT_TASKS: set[asyncio.Task] = set()
# The latest reap per client token, the only one allowed to unlink it.
DISCONNECT_REAP_TASKS: dict[str, asyncio.Task] = {}
# Reaps that started unlinking; a newer disconnect no longer cancels them.
STARTED_REAP_TASKS: set[asyncio.Task] = set()
LINKED_STATE = TypeVar("LINKED_STATE", bound="SharedStateBaseInternal")
# A longer link token keeps this many characters, then the hash of the whole.
_MAX_LINK_TOKEN_LENGTH = 256


def _shared_ident(token: str) -> str:
    """Get the state ident of the shared states linked to a token.

    The prefix, which no client token may have, keeps shared states apart from
    client states. Percent-encoding, of underscores too, keeps the ident free
    of the underscore that delimits legacy string tokens. A token longer than
    256 characters keeps its first 256, followed by the sha256 of the token.

    Args:
        token: The link token.

    Returns:
        The state ident.
    """
    suffix = ""
    if len(token) > _MAX_LINK_TOKEN_LENGTH:
        suffix = hashlib.sha256(token.encode(errors="surrogatepass")).hexdigest()
        token = token[:_MAX_LINK_TOKEN_LENGTH]
    encoded = quote(token, safe="", errors="surrogatepass").replace("_", "%5F")
    return f"{SHARED_TOKEN_PREFIX}{encoded}{suffix}"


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
        # Disconnected clients are removed by schedule_disconnect_reap after
        # the reconnect grace; until then the connectivity check above skips
        # them.
        t = asyncio.create_task(_update_client(affected_token))
        UPDATE_OTHER_CLIENT_TASKS.add(t)
        t.add_done_callback(_log_update_client_errors)
        tasks.append(t)
    return tasks


def _iter_subtree(state: BaseState) -> Iterator[BaseState]:
    """Iterate over a state and the substates loaded below it.

    Linking swaps a state together with its substates, so what applies to a
    linked state applies to each of them.

    Args:
        state: The state at the top of the subtree.

    Yields:
        The state, then each of its loaded descendants.
    """
    pending = [state]
    while pending:
        state = pending.pop()
        yield state
        pending.extend(state.substates.values())


def _mark_subtree_dirty(state: BaseState) -> None:
    """Mark every var of a state and of its substates dirty.

    For a subtree that took the place of another in a client's tree: the next
    delta sends all its values, and the computed vars reading them recompute.

    Args:
        state: The state at the top of the subtree.
    """
    for substate in _iter_subtree(state):
        cls = type(substate)
        substate.dirty_vars.update(
            name for name, f in cls.get_fields().items() if f._owner is cls
        )
        substate.dirty_vars.update(substate.computed_vars)
        substate._mark_dirty()


def schedule_disconnect_reap(app: "App", token: str) -> asyncio.Task | None:
    """Schedule unsubscribing a disconnected client from its linked shared states.

    Called on client disconnect. The reap runs after a grace period
    (REFLEX_SHARED_STATE_DISCONNECT_GRACE) so brief reconnects (page reloads,
    network blips) are no-ops; a client reaped too eagerly re-subscribes on its
    next event through _internal_patch_linked_state. A new disconnect for the
    same token restarts the grace; a cleanup already under way finishes the
    shared state it is unlinking and leaves the rest to the new reap.

    Args:
        app: The application object.
        token: The client token that disconnected.

    Returns:
        The scheduled reap task, or None when reaping is disabled or the app
        defines no shared state.
    """
    grace = environment.REFLEX_SHARED_STATE_DISCONNECT_GRACE.get()
    # Without shared states no client has links, so skip reading its state.
    if grace <= 0 or app._state is None or not SharedStateBaseInternal.get_substates():
        return None
    if (
        previous := DISCONNECT_REAP_TASKS.get(token)
    ) is not None and previous not in STARTED_REAP_TASKS:
        previous.cancel()

    task = asyncio.create_task(
        _reap_disconnected_client(app, token, grace),
        name=f"reflex_shared_state_reap|{token}|{time.time()}",
    )
    DISCONNECT_REAP_TASKS[token] = task

    def _on_done(task: asyncio.Task) -> None:
        if DISCONNECT_REAP_TASKS.get(token) is task:
            DISCONNECT_REAP_TASKS.pop(token, None)
        STARTED_REAP_TASKS.discard(task)
        if not task.cancelled() and (exc := task.exception()) is not None:
            logger.warning(f"Error reaping disconnected shared state client: {exc}")

    task.add_done_callback(_on_done)
    return task


async def _reap_if_disconnected(token: str) -> None:
    """Schedule a reap for a client that an event subscribed while it is disconnected.

    An event still running after its client left, such as a background task,
    adds the client back to the shared states its reap already left.

    Args:
        token: The client token the event added to a shared state's subscribers.
    """
    try:
        app = RegistrationContext.get().app
    except (LookupError, ReflexRuntimeError):
        # Without a registration context or a registered app no client is
        # connected, so none is reaped.
        return
    if (event_namespace := app.event_namespace) is None:
        return
    if not await event_namespace._token_manager.is_token_connected(token):
        schedule_disconnect_reap(app, token)


async def _read_client_links(
    app: "App", root_cls: type[BaseState], token: str
) -> dict[str, str]:
    """Read which shared tokens a client's states are linked to.

    A read-only peek; racing a concurrent event is fine, since any later event
    through a link re-adds the client anyway.

    Args:
        app: The application object.
        root_cls: The app's root state class.
        token: The client token.

    Returns:
        A copy of the client's links, keyed by shared state name.
    """
    root_state = await app.state_manager.get_state(
        BaseStateToken(ident=token, cls=root_cls)
    )
    if not isinstance(root_state, State):
        return {}
    return dict(root_state._reflex_internal_links or {})


async def _reap_disconnected_client(app: "App", token: str, grace: float) -> None:
    """Unsubscribe a client from its linked shared states unless it reconnected.

    Args:
        app: The application object.
        token: The client token that disconnected.
        grace: Seconds to wait for a reconnect before unsubscribing.
    """
    if (root_cls := app._state) is None:
        return
    # The client's state expires a token lifetime after its last write, which
    # may fall within the grace: read its links while they still exist.
    links = await _read_client_links(app, root_cls, token)
    await asyncio.sleep(grace)
    if (event_namespace := app.event_namespace) is None:
        return
    token_manager = event_namespace._token_manager
    if await token_manager.is_token_connected(token):
        # The client reconnected, possibly to another instance.
        return
    # Add the links made by events still running when the client disconnected.
    links.update(await _read_client_links(app, root_cls, token))
    for state_name, linked_token in links.items():
        try:
            state_cls = root_cls.get_class_substate(state_name)
            async with app.modify_state(
                BaseStateToken(ident=_shared_ident(linked_token), cls=state_cls),
                session_token=SessionToken.SYSTEM,
            ) as shared_root:
                shared = await shared_root.get_state(state_cls)
                if (
                    not isinstance(shared, SharedState)
                    or token not in shared._linked_from
                ):
                    continue
                # Recheck under the lock: the client may have reconnected, or
                # disconnected again and left this to a newer reap.
                if (
                    await token_manager.is_token_connected(token)
                    or (task := asyncio.current_task()) is None
                    or DISCONNECT_REAP_TASKS.get(token, task) is not task
                ):
                    return
                # Unlinking starts; a newer disconnect must not cancel it midway.
                STARTED_REAP_TASKS.add(task)
                shared._linked_from.discard(token)
                await shared._on_subscriber_disconnected(token)
        except Exception as e:
            logger.warning(f"Error unsubscribing disconnected shared state client: {e}")


@contextlib.asynccontextmanager
async def _patch_state(
    original_state: BaseState, linked_state: BaseState, full_delta: bool = False
):
    """Patch the linked state into the original state's tree, restoring it afterward.

    Args:
        original_state: The original shared state.
        linked_state: The linked shared state.
        full_delta: If True, mark all Vars in linked_state and its substates
            dirty and resolve the delta from the root. This option is used when
            linking to ensure that other computed vars in the tree pick up the
            newly linked values.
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
            _mark_subtree_dirty(linked_state)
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


class SharedStateBaseInternal(State):
    """The private base state for all shared states."""

    # Per-event bookkeeping: neither tracked nor persisted.
    __slots__ = (
        "_client_subscribed",
        "_exit_stack",
        "_held_locks",
        "_held_locks_lock",
        "_previous_dirty_vars",
        "_private_states",
    )
    if TYPE_CHECKING:
        # Whether the event added its client to a shared state's _linked_from.
        _client_subscribed: bool
        _exit_stack: contextlib.AsyncExitStack | None
        _held_locks: dict[str, dict[type[BaseState], BaseState]] | None
        _held_locks_lock: asyncio.Lock
        # The vars cleaned since they were last applied to linked clients; None
        # outside of shared states.
        _previous_dirty_vars: set[str] | None
        # The client's own state of each class a linked state is patched in for.
        _private_states: dict[type[BaseState], BaseState] | None

    @_override_base_method
    def _init_bookkeeping(self, parent_state: BaseState | None = None) -> None:
        """Initialize the instance bookkeeping slots.

        Args:
            parent_state: The parent state.
        """
        super()._init_bookkeeping(parent_state)
        self._client_subscribed = False
        self._exit_stack = None
        self._held_locks = None
        self._held_locks_lock = asyncio.Lock()
        self._previous_dirty_vars = None
        self._private_states = None

    @_override_base_method
    def _clean(self):
        """Override BaseState._clean to track the dirty vars it resets.

        They are applied to the other linked clients after the event, which may
        clean more than once: each time a handler yields.
        """
        if (previous_dirty_vars := self._previous_dirty_vars) is not None:
            previous_dirty_vars.update(self.dirty_vars)
        super()._clean()

    def _take_previous_dirty_vars(
        self, current_dirty_vars: dict[str, set[str]]
    ) -> bool:
        """Move the vars cleaned in this state and its substates to a mapping.

        The substates of a linked state are linked with it. Taking the vars
        leaves nothing behind for a later event to send again, where the state
        manager keeps the instance.

        Args:
            current_dirty_vars: Updated with the vars of each state that has
                some, by state full name.

        Returns:
            Whether any state had vars to take.
        """
        taken = False
        for state in _iter_subtree(self):
            # A substate of a shared state is a shared state.
            state = cast("SharedStateBaseInternal", state)
            if previous_dirty_vars := state._previous_dirty_vars:
                current_dirty_vars[state.get_full_name()] = previous_dirty_vars
                state._previous_dirty_vars = set()
                taken = True
        return taken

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
            token: The token to link to. Any non-empty string names its own
                shared state, apart from the state of every client.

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
        if (
            linked_cls := self._get_root_state()._linked_class(type(self))
        ) is not None and linked_cls is not type(self):
            msg = (
                f"Cannot link {type(self).__name__} because its ancestor "
                f"{linked_cls.__name__} is already linked."
            )
            raise ReflexRuntimeError(msg)
        state_name = self.get_full_name()
        if (links := self._reflex_internal_links) and self.get_substates():
            prefix = f"{state_name}."
            linked_name = min(
                (name for name in links if name.startswith(prefix)), default=None
            )
            if linked_name is not None:
                substate_cls = self.get_root_state().get_class_substate(linked_name)
                msg = (
                    f"Cannot link {type(self).__name__} because its substate "
                    f"{substate_cls.__name__} is already linked."
                )
                raise ReflexRuntimeError(msg)
        if self._linked_to == token:
            return self  # already linked to this token
        if self._linked_to and self._linked_to != token:
            # Disassociate from previous linked token since unlink will not be called.
            self._linked_from.discard(self.rx_router_session.client_token)

        # Associate substate with the given link token.
        if self._reflex_internal_links is None:
            self._reflex_internal_links = {}
        self._reflex_internal_links[state_name] = token
        return await self._internal_patch_linked_state(token, full_delta=True)

    async def _unlink(self):
        """Unlink this shared state from its linked token.

        The client's own state takes the place of the linked state for the rest
        of the event, so the delta of the event already carries the values of
        the states the event loaded. The rehydrate sends the others.

        Returns:
            The events to rehydrate the state after unlinking (these should be returned/yielded).

        Raises:
            ReflexRuntimeError: If the state is not linked, or its tree is not
                locked for an event.
        """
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

        private_states = self._linked_locks_holder()._private_states
        if (
            private_states is None
            or (private_state := private_states.get(type(self))) is None
            or (parent_state := private_state.parent_state) is None
        ):
            msg = "Cannot unlink shared state outside of _modify_linked_states context."
            raise ReflexRuntimeError(msg)

        # Break the linkage for future events.
        self._reflex_internal_links.pop(state_name)
        linked_state = cast("SharedState", parent_state.substates[self.get_name()])
        linked_state._linked_from.discard(self.rx_router_session.client_token)

        # Put the client's own state back now rather than when the event ends,
        # and send it whole: the client shows the linked values. The patch that
        # is still to be reverted finds the tree as it leaves it.
        parent_state.substates[self.get_name()] = private_state
        _mark_subtree_dirty(private_state)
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
        holder = self._linked_locks_holder()
        if holder._exit_stack is None or holder._held_locks is None:
            msg = "Cannot link shared state outside of _modify_linked_states context."
            raise ReflexRuntimeError(msg)
        # The first state patched for a class is the client's own.
        if holder._private_states is None:
            holder._private_states = {}
        holder._private_states.setdefault(type(self), self)

        ctx = EventContext.get()
        ident = _shared_ident(token)
        # Get the newly linked state and update pointers/delta for subsequent events.
        if ident not in holder._held_locks:
            async with holder._held_locks_lock:
                if ident not in holder._held_locks:
                    locked_root: BaseState = (
                        await holder._exit_stack.enter_async_context(
                            ctx.modify_state(
                                BaseStateToken(ident=ident, cls=type(self)),
                                with_links=False,
                            )
                        )
                    )
                    holder._held_locks.setdefault(ident, {})
                    # Set client_token on the linked root so that subsequent get_state
                    # calls when directly modifying a linked token will load the
                    # associated instance.
                    if (session := locked_root.rx_router_session).client_token != ident:
                        import dataclasses as dc

                        locked_root.rx_router_session = dc.replace(
                            session, client_token=ident
                        )
        # Locked in this event, now or earlier.
        linked_root_state: BaseState = ctx.state_locks.held[ident][0]
        linked_state = await linked_root_state.get_state(type(self))
        if not isinstance(linked_state, SharedState):
            msg = f"Linked state for token {token} is not a SharedState."
            raise ReflexRuntimeError(msg)
        # Avoid unnecessary dirtiness of shared state when there are no changes.
        if type(self) not in holder._held_locks[ident]:
            holder._held_locks[ident][type(self)] = linked_state
        if self.rx_router_session.client_token not in linked_state._linked_from:
            linked_state._linked_from.add(self.rx_router_session.client_token)
            holder._client_subscribed = True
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
        client_subscribed = False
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
                    if previous_dirty_vars:
                        # The substates of a linked state are linked with it.
                        for state in _iter_subtree(linked_state):
                            if dv := previous_dirty_vars.get(state.get_full_name()):
                                state.dirty_vars.update(dv)
                                state._mark_dirty()
                yield None
                client_subscribed = holder._client_subscribed
                # Collect dirty vars and other affected clients that need to be updated.
                for linked_state in self._held_locks_linked_states():
                    if (
                        parent_state := linked_state.parent_state
                    ) is not None and parent_state.substates[
                        linked_state.get_name()
                    ] is not linked_state:
                        # Unlinked or linked elsewhere during the event: out of
                        # the tree, so the event's deltas did not clean what
                        # the handler wrote to it.
                        linked_state._clean()
                    # Only a changed var concerns the other clients. Not
                    # _was_touched, which also marks what is only to be
                    # persisted, and stays set where nothing is.
                    if linked_state._take_previous_dirty_vars(current_dirty_vars):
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
            # All reset together: the held states belong to other clients'
            # trees, and the private states are only out of theirs meanwhile.
            holder._exit_stack = None
            holder._held_locks = None
            holder._private_states = None
            holder._client_subscribed = False

        if client_subscribed and previous_dirty_vars is None:
            await _reap_if_disconnected(self.rx_router_session.client_token)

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
            if substate._linked_from and substate._take_previous_dirty_vars(
                current_dirty_vars
            ):
                affected_tokens.update(substate._linked_from)
            substate._collect_shared_token_updates(affected_tokens, current_dirty_vars)


class SharedState(SharedStateBaseInternal, mixin=True):
    """Mixin for defining new shared states."""

    _linked_from: set[str] = set()
    _linked_to: str = ""

    @classmethod
    def shared_state_token(cls, token: str) -> BaseStateToken:
        """Get the state token of this shared state for a link token.

        Pass it to ``app.modify_state`` to change the shared state of a token
        from server code, with ``SessionToken.SYSTEM`` as its session.

        Args:
            token: The token that clients link to with ``_link_to``.

        Returns:
            The state token of the shared state.

        Raises:
            ReflexRuntimeError: If the token is empty, which no client can link to.
        """
        if not token:
            msg = "A shared state token cannot be empty."
            raise ReflexRuntimeError(msg)
        return BaseStateToken(ident=_shared_ident(token), cls=cls)

    @_override_base_method
    def _stands_for(self, live: Self) -> bool:
        """Whether this instance can take the place of its state's instance in a locked tree.

        A private copy cannot take the place of the linked state that its
        client linked to since, or of a substate of it: it would take the
        shared values, and keep them as the client's own.

        Args:
            live: The instance of this state in the locked tree.

        Returns:
            Whether live is linked to no token, or to the one this instance
            is. A substate reads `_linked_to` of the shared state it inherits
            it from.
        """
        return not live._linked_to or live._linked_to == self._linked_to

    @_override_base_method
    def _init_bookkeeping(self, parent_state: BaseState | None = None) -> None:
        """Initialize the instance bookkeeping slots, tracking the last dirty vars.

        Args:
            parent_state: The parent state.
        """
        super()._init_bookkeeping(parent_state)
        self._previous_dirty_vars = set()

    async def _on_subscriber_disconnected(self, client_token: str) -> None:
        """Hook called when a subscribed client is unsubscribed after disconnecting.

        Override to clean up per-client data kept on the shared state (e.g.
        presence bookkeeping). Runs with the shared token's state locked, after
        the client token was removed from the subscriber set; mutations
        propagate to the remaining linked clients.

        Args:
            client_token: The client token that was unsubscribed.
        """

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
