"""Unit tests for shared state fan-out to other linked clients."""

import asyncio
import datetime
import pickle
from contextlib import asynccontextmanager
from typing import cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
from reflex_base import constants
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken

import reflex as rx
from reflex.istate import shared as shared_module
from reflex.istate.data import RouterData, SessionData
from reflex.istate.manager.token import BaseStateToken
from reflex.istate.shared import (
    SharedStateBaseInternal,
    _do_update_other_tokens,
    _patch_state,
)
from reflex.state import BaseState, State
from reflex.utils.token_manager import (
    LocalTokenManager,
    RedisTokenManager,
    SocketRecord,
)


@pytest.fixture
def mock_redis():
    """Create a mock Redis client.

    Returns:
        The mock Redis client.
    """
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    redis.get_connection_kwargs = Mock(return_value={"db": 0})
    return redis


@pytest.fixture
def redis_manager(mock_redis):
    """Create a RedisTokenManager instance with mocked config.

    Returns:
        The RedisTokenManager instance.
    """
    with patch("reflex_base.config.get_config") as mock_get_config:
        mock_config = Mock()
        mock_config.redis_token_expiration = 3600
        mock_get_config.return_value = mock_config

        return RedisTokenManager(mock_redis)


def _mock_app(token_manager) -> tuple[Mock, list[str]]:
    """Create a mock app recording the tokens passed to modify_state.

    Returns:
        The mock app and the list collecting modified token idents.
    """
    modified_tokens: list[str] = []

    @asynccontextmanager
    async def modify_state(token, previous_dirty_vars=None, *, session_token):
        assert session_token is SessionToken.SYSTEM
        modified_tokens.append(token.ident)
        yield Mock()

    app = Mock()
    app.modify_state = modify_state
    app.event_namespace = Mock()
    app.event_namespace._token_manager = token_manager
    return app, modified_tokens


async def _run_update_other_tokens(app, affected_tokens: set[str]) -> None:
    """Run _do_update_other_tokens against a mock app and await its tasks."""
    with patch("reflex_base.registry.RegistrationContext.get") as mock_get:
        mock_get.return_value = Mock(app=app)
        tasks = _do_update_other_tokens(
            affected_tokens=affected_tokens,
            previous_dirty_vars={},
            state_type=State,
        )
    await asyncio.gather(*tasks)


async def test_update_other_tokens_local_manager():
    """With a LocalTokenManager, only locally connected tokens are updated."""
    manager = LocalTokenManager()
    manager.token_to_socket["connected"] = SocketRecord(
        instance_id=manager.instance_id, sid="sid1"
    )
    app, modified_tokens = _mock_app(manager)

    await _run_update_other_tokens(app, {"connected", "disconnected"})

    assert modified_tokens == ["connected"]


async def test_update_other_tokens_redis_cross_instance(redis_manager, mock_redis):
    """Tokens connected to another instance are resolved via redis and updated."""
    redis_manager.token_to_socket["local"] = SocketRecord(
        instance_id=redis_manager.instance_id, sid="sid1"
    )
    foreign_record = SocketRecord(instance_id="other-instance", sid="sid2")
    foreign_key = redis_manager._get_redis_key("foreign")
    mock_redis.get.side_effect = lambda key: (
        pickle.dumps(foreign_record) if key == foreign_key else None
    )
    app, modified_tokens = _mock_app(redis_manager)

    await _run_update_other_tokens(app, {"local", "foreign", "disconnected"})

    assert sorted(modified_tokens) == ["foreign", "local"]
    # The foreign socket record is cached locally for later emit_update routing.
    assert redis_manager.token_to_socket["foreign"] == foreign_record
    # Locally owned sockets are authoritative and never require a redis lookup.
    local_key = redis_manager._get_redis_key("local")
    assert local_key not in [call.args[0] for call in mock_redis.get.call_args_list]


async def test_no_fan_out_without_linked_clients():
    """An event with nothing linked does not reach for the registered App.

    Defining any ``SharedState`` subclass routes every event in the process
    through ``_modify_linked_states``. Apps that never link pay that path on
    each event with no client to fan out to, so it must not do the work -- nor
    require an App to be registered -- when there is nothing to propagate.
    """
    root_state = State.get_root_state()(_reflex_internal_init=True)
    root_state._reflex_internal_links = {}
    shared_base = root_state.substates[SharedStateBaseInternal.get_name()]
    assert isinstance(shared_base, SharedStateBaseInternal)

    with patch("reflex.istate.shared._do_update_other_tokens") as do_update:
        async with shared_base._modify_linked_states():
            pass

    do_update.assert_not_called()


async def test_modify_linked_states_releases_locks_when_cancelled(
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    mock_root_event_context: EventContext,
):
    """Cancelling an event waiting on a linked lock frees the ones it took.

    Waiting for a second linked token's lock is where a superseded or
    disconnected event gets cancelled; the first token's lock must not leak,
    or every client linked to that token hangs on it.

    Args:
        monkeypatch: Restore root metadata changed by defining shared states.
        clean_registration_context: Isolate the temporary shared state classes.
        mock_root_event_context: Provides the memory state manager.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )

    class HeldState(rx.SharedState):
        value: int = 0

    class ContendedState(rx.SharedState):
        value: int = 0

    held_token = BaseStateToken(ident="held", cls=HeldState)
    contended_token = BaseStateToken(ident="contended", cls=ContendedState)
    state_manager = mock_root_event_context.state_manager
    context_token = EventContext.set(mock_root_event_context)
    try:
        root_state = State.get_root_state()(_reflex_internal_init=True)
        original_held = await root_state.get_state(HeldState)
        held_parent = original_held.parent_state
        assert held_parent is not None
        await root_state.get_state(ContendedState)
        root_state._reflex_internal_links = {
            HeldState.get_full_name(): held_token.ident,
            ContendedState.get_full_name(): contended_token.ident,
        }
        shared_base = root_state.substates[SharedStateBaseInternal.get_name()]
        assert isinstance(shared_base, SharedStateBaseInternal)

        async def run_event():
            async with shared_base._modify_linked_states():
                pytest.fail("The event must not run without its linked states.")

        async with state_manager.modify_state(contended_token):
            event = asyncio.create_task(run_event())
            done, _ = await asyncio.wait({event}, timeout=0.1)
            # The held token is patched in and the event waits on the contended lock.
            assert not done
            assert held_parent.substates[HeldState.get_name()] is not original_held
            event.cancel()
            with pytest.raises(asyncio.CancelledError):
                await event

        assert held_parent.substates[HeldState.get_name()] is original_held
        assert shared_base._exit_stack is None
        assert shared_base._held_locks is None
        async with asyncio.timeout(1), state_manager.modify_state(held_token):
            pass
    finally:
        EventContext.reset(context_token)


class PatchRoot(BaseState):
    """The root of a tree a state is patched into."""


class PatchSource(PatchRoot):
    """A state swapped for another instance while patched."""

    who: str = "private"


class PatchReader(PatchRoot):
    """A state with a computed var reading the patched state."""

    @rx.var
    async def greeting(self) -> str:
        """Read the patched state.

        Returns:
            Its value.
        """
        return (await self.get_state(PatchSource)).who


@pytest.mark.asyncio
async def test_patch_state_recomputes_readers_after_restoring():
    """Computed vars read from a patched state are recomputed once it is swapped back."""
    root = PatchRoot(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    original = root.get_substate([PatchSource.get_name()])
    reader = root.get_substate([PatchReader.get_name()])
    # The state of another client, in a tree of its own.
    linked_root = PatchRoot(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    linked = linked_root.get_substate([PatchSource.get_name()])
    linked.who = "linked"  # pyright: ignore[reportAttributeAccessIssue]

    async with _patch_state(original_state=original, linked_state=linked):
        assert await reader.greeting == "linked"  # pyright: ignore[reportAttributeAccessIssue]
    assert await reader.greeting == "private"  # pyright: ignore[reportAttributeAccessIssue]


_PATCH_TEMPORARY_VAR = "temporary"
_PATCH_INTERVAL_VALUE_VAR = "interval_value"
_PATCH_ROUTER_INTERVAL_VALUE_VAR = "router_interval_value"
_PATCH_ROUTER_INTERVAL_DEPENDENT_VAR = "router_interval_dependent_value"
_PATCH_ROOT_VALUE_VAR = "root_value"
_PATCH_ROUTER_VALUE_VAR = "router_client_token"
_PATCH_EXISTING_SUBSTATE = "existing"


class _LinkedStatePatchRoot(BaseState):
    """Root state for testing linked-state dirty propagation."""

    value: int = 0


class _LinkedStatePatchShared(_LinkedStatePatchRoot):
    """Substate used to exercise _patch_state without full SharedState setup."""

    counter: int = 0

    @rx.var
    def root_value(self) -> int:
        """Read the inherited field from the current root state.

        Returns:
            The current root field value.
        """
        return self.value


class _LinkedStatePatchIntervalRoot(BaseState):
    """Root state for testing interval computed refreshes during patching."""

    value: int = 0


class _LinkedStatePatchIntervalShared(_LinkedStatePatchIntervalRoot):
    """Substate used to exercise interval computed refreshes."""

    counter: int = 0

    @rx.var(interval=60)
    def interval_value(self) -> int:
        """Read the inherited field through an interval-cached computation.

        Returns:
            The current root field value.
        """
        return self.value

    @rx.var(interval=60)
    def router_interval_value(self) -> str:
        """Read the current router token through an interval-cached computation.

        Returns:
            The token from the router session.
        """
        return self.router.session.client_token

    @rx.var
    def router_interval_dependent_value(self) -> str:
        """Read a value derived from the interval-cached token.

        Returns:
            The token with the dependent value suffix.
        """
        return self.router_interval_value + "-dependent"


class _LinkedStatePatchRouterRoot(BaseState):
    """Root state with a computed value derived from the router."""

    @rx.var
    def router_client_token(self) -> str:
        """Read the token from the current router session.

        Returns:
            The router session's client token.
        """
        return self.router.session.client_token

    @rx.var
    def unrelated_values(self) -> list[int]:
        """Build a cached value independent of the router.

        Returns:
            The integers from zero through 999.
        """
        return list(range(1000))


class _LinkedStatePatchRouterShared(_LinkedStatePatchRouterRoot):
    """Substate used to exercise root router-dependent computations."""

    counter: int = 0


class _LinkedStatePatchNoComputedRoot(BaseState):
    """Root state with no computed vars for the discarded-delta fast path."""


class _LinkedStatePatchNoComputedShared(_LinkedStatePatchNoComputedRoot):
    """Substate with no computed vars for the discarded-delta fast path."""

    counter: int = 0


@pytest.mark.asyncio
async def test_linked_state_event_does_not_dirty_root_state():
    """Linked-state events should not leak temporary router dirtiness."""
    private_tree = _LinkedStatePatchRoot()
    linked_tree = _LinkedStatePatchRoot()

    shared_state_name = _LinkedStatePatchShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]

    assert isinstance(private_state, _LinkedStatePatchShared)
    assert isinstance(linked_state, _LinkedStatePatchShared)

    private_tree._clean()

    async with _patch_state(private_state, linked_state, full_delta=False):
        linked_state.counter = 1

    assert set(constants.ROUTER_VARS).isdisjoint(private_tree.dirty_vars)
    assert constants.ROUTER_DATA not in private_tree.dirty_vars
    assert private_tree.get_full_name() not in private_tree.get_delta()


@pytest.mark.asyncio
async def test_linked_state_patch_skips_discarded_delta_without_computed_vars():
    """Skip router refresh when no computed var or pending substate needs it."""
    private_tree = _LinkedStatePatchNoComputedRoot()
    linked_tree = _LinkedStatePatchNoComputedRoot()
    shared_state_name = _LinkedStatePatchNoComputedShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]
    resolve_delta = AsyncMock()

    object.__setattr__(private_tree, "_get_resolved_delta", resolve_delta)

    async with _patch_state(private_state, linked_state, full_delta=False):
        assert private_tree.substates[shared_state_name] is linked_state

    resolve_delta.assert_not_awaited()
    assert not private_tree.dirty_vars
    assert not private_tree.dirty_substates


@pytest.mark.asyncio
async def test_linked_state_patch_does_not_emit_unchanged_router_computed_var():
    """Refreshing a router computed var should not emit it when unchanged."""
    private_tree = _LinkedStatePatchRouterRoot()
    linked_tree = _LinkedStatePatchRouterRoot()

    shared_state_name = _LinkedStatePatchRouterShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]

    original_value = private_tree.router_client_token
    private_tree._clean()

    async with _patch_state(private_state, linked_state, full_delta=False):
        assert private_tree.router_client_token == original_value
        assert _PATCH_ROUTER_VALUE_VAR not in private_tree.dirty_vars
        assert private_tree.get_full_name() not in private_tree.get_delta()


@pytest.mark.asyncio
async def test_linked_state_patch_skips_unrelated_computed_value_keys(
    monkeypatch: pytest.MonkeyPatch,
):
    """Only router-dependent computed values need a cache comparison key.

    Args:
        monkeypatch: Fixture for observing cache key generation.
    """
    private_tree = _LinkedStatePatchRouterRoot()
    linked_tree = _LinkedStatePatchRouterRoot()
    shared_state_name = _LinkedStatePatchRouterShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]

    unrelated_values = private_tree.unrelated_values
    private_tree._clean()
    delta_value_key = shared_module._delta_value_key
    unrelated_key_calls = []

    def track_unrelated_value_key(value):
        """Record comparisons of the value unrelated to the router.

        Args:
            value: The value being compared.

        Returns:
            The original comparison key.
        """
        if value is unrelated_values:
            unrelated_key_calls.append(value)
        return delta_value_key(value)

    monkeypatch.setattr(shared_module, "_delta_value_key", track_unrelated_value_key)

    async with _patch_state(private_state, linked_state, full_delta=False):
        pass

    assert unrelated_key_calls == []


@pytest.mark.asyncio
async def test_linked_state_patch_restores_root_dirty_state_on_resolve_error():
    """Temporary root dirtiness should be cleaned if delta resolution fails."""
    private_tree = _LinkedStatePatchRoot()
    linked_tree = _LinkedStatePatchRoot()

    shared_state_name = _LinkedStatePatchShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]

    assert isinstance(private_state, _LinkedStatePatchShared)
    assert isinstance(linked_state, _LinkedStatePatchShared)

    private_tree.value = 1
    private_tree.dirty_substates.add(_PATCH_EXISTING_SUBSTATE)
    original_dirty_vars = set(private_tree.dirty_vars)
    original_dirty_substates = set(private_tree.dirty_substates)

    async def raise_resolve_error():
        """Simulate a failure during the temporary delta resolution.

        Raises:
            RuntimeError: The simulated resolution error.
        """
        await asyncio.sleep(0)
        msg = "delta resolution failed"
        raise RuntimeError(msg)

    object.__setattr__(private_tree, "_get_resolved_delta", raise_resolve_error)

    with pytest.raises(RuntimeError) as exc_info:
        async with _patch_state(private_state, linked_state, full_delta=False):
            pass

    assert str(exc_info.value) == "delta resolution failed"
    assert private_tree.dirty_vars == original_dirty_vars
    assert private_tree.dirty_substates == original_dirty_substates
    assert private_tree.substates[shared_state_name] is private_state
    assert linked_state.parent_state is linked_tree


@pytest.mark.asyncio
async def test_linked_state_patch_restores_descendant_dirty_state_on_resolve_error():
    """Temporary descendant dirtiness should be cleaned on resolution failure."""
    private_tree = _LinkedStatePatchRoot()
    linked_tree = _LinkedStatePatchRoot()

    shared_state_name = _LinkedStatePatchShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]

    async def raise_resolve_error():
        """Fail the temporary resolution after marking the linked state dirty.

        Raises:
            RuntimeError: The simulated descendant resolution error.
        """
        await asyncio.sleep(0)
        linked_state.dirty_vars.add(_PATCH_TEMPORARY_VAR)
        linked_state._mark_dirty()
        msg = "descendant delta resolution failed"
        raise RuntimeError(msg)

    object.__setattr__(private_tree, "_get_resolved_delta", raise_resolve_error)

    with pytest.raises(RuntimeError) as exc_info:
        async with _patch_state(private_state, linked_state, full_delta=False):
            pass

    assert str(exc_info.value) == "descendant delta resolution failed"
    assert linked_state.dirty_vars == set()
    assert linked_state.dirty_substates == set()
    assert private_tree.dirty_substates == set()


@pytest.mark.asyncio
async def test_linked_state_patch_restores_descendant_dirty_state_after_resolve():
    """Temporary descendant dirtiness should be cleaned after resolution."""
    private_tree = _LinkedStatePatchRoot()
    linked_tree = _LinkedStatePatchRoot()

    shared_state_name = _LinkedStatePatchShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]

    async def resolve_with_temporary_dirty_state():
        """Mark the linked state dirty during the temporary resolution.

        Returns:
            An empty delta.
        """
        await asyncio.sleep(0)
        linked_state.dirty_vars.add(_PATCH_TEMPORARY_VAR)
        linked_state._mark_dirty()
        return {}

    object.__setattr__(
        private_tree, "_get_resolved_delta", resolve_with_temporary_dirty_state
    )

    async with _patch_state(private_state, linked_state, full_delta=False):
        assert private_tree.substates[shared_state_name] is linked_state

    assert linked_state.dirty_vars == set()
    assert linked_state.dirty_substates == set()
    assert private_tree.dirty_substates == set()


@pytest.mark.asyncio
async def test_linked_state_patch_preserves_synced_field_updates(
    clean_registration_context: RegistrationContext,
):
    """Fields synchronized during refresh must remain dirty for the final delta.

    Args:
        clean_registration_context: Isolate the storage state classes for this test.
    """

    class _StoragePatchRoot(BaseState):
        """A router-dependent state that triggers temporary delta resolution."""

        @rx.var
        def router_value(self) -> str:
            """Read the token from the current router session.

            Returns:
                The router session's client token.
            """
            return self.router.session.client_token

    class _StoragePatchSource(_StoragePatchRoot):
        """The linked state writing to the shared storage key."""

        value: str = rx.LocalStorage("", name="shared", sync=True)

    class _StoragePatchSibling(_StoragePatchRoot):
        """The sibling receiving the synchronized storage value."""

        value: str = rx.LocalStorage("", name="shared", sync=True)

    private_tree = _StoragePatchRoot()
    linked_tree = _StoragePatchRoot()
    private_state = cast(
        _StoragePatchSource,
        private_tree.substates[_StoragePatchSource.get_name()],
    )
    linked_state = cast(
        _StoragePatchSource,
        linked_tree.substates[_StoragePatchSource.get_name()],
    )
    sibling_state = cast(
        _StoragePatchSibling,
        private_tree.substates[_StoragePatchSibling.get_name()],
    )
    private_tree._clean()
    linked_state.value = "updated"

    async with _patch_state(private_state, linked_state, full_delta=False):
        delta = private_tree.get_delta()

    assert sibling_state.value == "updated"
    assert sibling_state.dirty_vars == {"value"}
    assert sibling_state.get_name() in private_tree.dirty_substates
    assert delta == {
        private_tree.get_full_name(): {"router_value" + FIELD_MARKER: ""},
        sibling_state.get_full_name(): {"value" + FIELD_MARKER: "updated"},
    }


@pytest.mark.asyncio
async def test_linked_state_patch_preserves_interval_computed_refresh():
    """Interval computed vars refreshed during patching must be emitted."""
    private_tree = _LinkedStatePatchIntervalRoot()
    linked_tree = _LinkedStatePatchIntervalRoot()

    shared_state_name = _LinkedStatePatchIntervalShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]

    private_tree._clean()

    resolve_delta = private_tree._get_resolved_delta

    async def resolve_with_dirty_child():
        """Mark the linked child dirty before resolving the delta.

        Returns:
            The resolved delta.
        """
        linked_state._mark_dirty()
        return await resolve_delta()

    object.__setattr__(private_tree, "_get_resolved_delta", resolve_with_dirty_child)

    async with _patch_state(private_state, linked_state, full_delta=False):
        assert private_tree.substates[shared_state_name] is linked_state
        interval_delta = private_tree.get_delta()

    assert _PATCH_INTERVAL_VALUE_VAR in linked_state.dirty_vars
    assert private_tree.dirty_substates == {linked_state.get_name()}
    assert interval_delta == {
        linked_state.get_full_name(): {
            _PATCH_INTERVAL_VALUE_VAR + FIELD_MARKER: 0,
            _PATCH_ROUTER_INTERVAL_VALUE_VAR + FIELD_MARKER: "",
            _PATCH_ROUTER_INTERVAL_DEPENDENT_VAR + FIELD_MARKER: "-dependent",
        }
    }


@pytest.mark.asyncio
async def test_linked_state_patch_preserves_interval_refresh_during_async_router_var():
    """An interval var refreshed during async resolution must be emitted."""
    private_tree = _LinkedStatePatchIntervalRoot()
    linked_tree = _LinkedStatePatchIntervalRoot()
    shared_state_name = _LinkedStatePatchIntervalShared.get_name()
    private_state = cast(
        _LinkedStatePatchIntervalShared, private_tree.substates[shared_state_name]
    )
    linked_state = cast(
        _LinkedStatePatchIntervalShared, linked_tree.substates[shared_state_name]
    )

    assert linked_state.interval_value == linked_state.value
    private_tree._clean()

    resolve_delta = private_tree._get_resolved_delta

    async def resolve_after_async_router_computation():
        """Expire and refresh an interval value during asynchronous resolution.

        Returns:
            The resolved delta.
        """
        await asyncio.sleep(0)
        object.__setattr__(linked_state, "value", 1)
        interval_var = _LinkedStatePatchIntervalShared.computed_vars[
            _PATCH_INTERVAL_VALUE_VAR
        ]
        setattr(linked_state, interval_var._last_updated_attr, datetime.datetime.min)
        assert linked_state.interval_value == 1
        return await resolve_delta()

    object.__setattr__(
        private_tree,
        "_get_resolved_delta",
        resolve_after_async_router_computation,
    )

    async with _patch_state(private_state, linked_state, full_delta=False):
        interval_delta = private_tree.get_delta()

    assert _PATCH_INTERVAL_VALUE_VAR in linked_state.dirty_vars
    assert interval_delta == {
        linked_state.get_full_name(): {
            _PATCH_INTERVAL_VALUE_VAR + FIELD_MARKER: 1,
            _PATCH_ROUTER_INTERVAL_VALUE_VAR + FIELD_MARKER: "",
            _PATCH_ROUTER_INTERVAL_DEPENDENT_VAR + FIELD_MARKER: "-dependent",
        }
    }


@pytest.mark.asyncio
async def test_linked_state_patch_preserves_downstream_of_refreshed_interval_var():
    """A downstream computed var of a refreshed interval var must be emitted."""
    private_tree = _LinkedStatePatchIntervalRoot()
    linked_tree = _LinkedStatePatchIntervalRoot()
    private_tree.router = RouterData(session=SessionData(client_token="before"))
    linked_tree.router = RouterData(session=SessionData(client_token="before"))
    shared_state_name = _LinkedStatePatchIntervalShared.get_name()
    private_state = cast(
        _LinkedStatePatchIntervalShared, private_tree.substates[shared_state_name]
    )
    linked_state = cast(
        _LinkedStatePatchIntervalShared, linked_tree.substates[shared_state_name]
    )

    assert linked_state.router_interval_dependent_value == "before-dependent"
    private_tree._clean()

    resolve_delta = private_tree._get_resolved_delta

    async def resolve_after_router_computation():
        """Change the router and refresh its dependent interval value.

        Returns:
            The resolved delta.
        """
        await asyncio.sleep(0)
        private_tree.router = RouterData(session=SessionData(client_token="after"))
        interval_var = _LinkedStatePatchIntervalShared.computed_vars[
            _PATCH_ROUTER_INTERVAL_VALUE_VAR
        ]
        setattr(linked_state, interval_var._last_updated_attr, datetime.datetime.min)
        assert linked_state.router_interval_dependent_value == "after-dependent"
        return await resolve_delta()

    object.__setattr__(
        private_tree,
        "_get_resolved_delta",
        resolve_after_router_computation,
    )

    async with _patch_state(private_state, linked_state, full_delta=False):
        interval_delta = private_tree.get_delta()

    assert _PATCH_ROUTER_INTERVAL_DEPENDENT_VAR in linked_state.dirty_vars
    assert interval_delta == {
        linked_state.get_full_name(): {
            _PATCH_INTERVAL_VALUE_VAR + FIELD_MARKER: 0,
            _PATCH_ROUTER_INTERVAL_VALUE_VAR + FIELD_MARKER: "after",
            _PATCH_ROUTER_INTERVAL_DEPENDENT_VAR + FIELD_MARKER: "after-dependent",
        }
    }


@pytest.mark.asyncio
async def test_linked_state_patch_preserves_root_dependent_computed_refresh():
    """Computed vars invalidated through the root must remain in the delta."""
    private_tree = _LinkedStatePatchRoot()
    linked_tree = _LinkedStatePatchRoot()

    shared_state_name = _LinkedStatePatchShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]

    private_tree._clean()

    resolve_delta = private_tree._get_resolved_delta

    async def resolve_with_root_change():
        """Change the root field during temporary delta resolution.

        Returns:
            The resolved delta.
        """
        private_tree.value = 1
        return await resolve_delta()

    object.__setattr__(private_tree, "_get_resolved_delta", resolve_with_root_change)

    async with _patch_state(private_state, linked_state, full_delta=False):
        assert private_tree.substates[shared_state_name] is linked_state
        root_dependent_delta = private_tree.get_delta()

    assert _PATCH_ROOT_VALUE_VAR in linked_state.dirty_vars
    assert private_tree.dirty_substates == {linked_state.get_name()}
    assert root_dependent_delta == {
        linked_state.get_full_name(): {_PATCH_ROOT_VALUE_VAR + FIELD_MARKER: 1}
    }


@pytest.mark.asyncio
async def test_linked_state_patch_restores_computed_cache_on_resolve_error():
    """Failed resolution should not hide a partially refreshed computed value."""
    private_tree = _LinkedStatePatchIntervalRoot()
    linked_tree = _LinkedStatePatchIntervalRoot()
    shared_state_name = _LinkedStatePatchIntervalShared.get_name()
    private_state = private_tree.substates[shared_state_name]
    linked_state = linked_tree.substates[shared_state_name]
    computed_var = _LinkedStatePatchIntervalShared.computed_vars[
        _PATCH_INTERVAL_VALUE_VAR
    ]
    cache_attr = computed_var._cache_attr
    last_updated_attr = computed_var._last_updated_attr
    cache_before = (
        hasattr(linked_state, cache_attr),
        getattr(linked_state, cache_attr, None),
        hasattr(linked_state, last_updated_attr),
        getattr(linked_state, last_updated_attr, None),
    )
    was_touched_before = linked_state._was_touched

    private_tree._clean()
    resolve_delta = private_tree._get_resolved_delta

    async def resolve_then_fail():
        """Resolve the delta before simulating a failure.

        Raises:
            RuntimeError: The simulated error after the computed refresh.
        """
        linked_state._mark_dirty()
        linked_state._was_touched = True
        await resolve_delta()
        msg = "computed refresh failed"
        raise RuntimeError(msg)

    object.__setattr__(private_tree, "_get_resolved_delta", resolve_then_fail)

    with pytest.raises(RuntimeError) as exc_info:
        async with _patch_state(private_state, linked_state, full_delta=False):
            assert private_tree.substates[shared_state_name] is linked_state

    assert str(exc_info.value) == "computed refresh failed"
    assert linked_state.dirty_vars == set()
    assert linked_state._was_touched is was_touched_before
    assert (
        hasattr(linked_state, cache_attr),
        getattr(linked_state, cache_attr, None),
        hasattr(linked_state, last_updated_attr),
        getattr(linked_state, last_updated_attr, None),
    ) == cache_before
