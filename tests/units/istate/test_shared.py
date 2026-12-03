"""Unit tests for shared state fan-out to other linked clients."""

import asyncio
import pickle
import uuid
from contextlib import asynccontextmanager
from typing import cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
from reflex_base.constants import ROUTER_VARS
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event.context import EventContext
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken
from reflex_base.utils.exceptions import ReflexRuntimeError

import reflex as rx
from reflex.istate.data import RouterData, SessionData
from reflex.istate.manager import StateManager
from reflex.istate.manager.redis import StateManagerRedis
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


@pytest.mark.asyncio
@pytest.mark.parametrize("state_manager", ["in_process", "redis"], indirect=True)
async def test_relink_to_an_already_locked_token(
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    mock_root_event_context: EventContext,
    state_manager: StateManager,
):
    """Relinking from A through B to A restores the live A state immediately.

    Args:
        monkeypatch: Restore root metadata changed by defining a shared state.
        clean_registration_context: Isolate the temporary shared state.
        mock_root_event_context: Provides the configured state manager.
        state_manager: The state manager for this run.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )

    class SwitchingState(rx.SharedState):
        value: str = ""

    suffix = uuid.uuid4().hex
    private_token = BaseStateToken(ident=f"private-{suffix}", cls=SwitchingState)
    first_token = BaseStateToken(ident=f"first-{suffix}", cls=SwitchingState)
    second_token = BaseStateToken(ident=f"second-{suffix}", cls=SwitchingState)
    context_token = EventContext.set(mock_root_event_context)
    try:
        async with state_manager.modify_state_with_links(private_token) as root:
            assert isinstance(root, State)
            root.rx_router_session = SessionData(client_token=private_token.ident)
            private = await root.get_state(SwitchingState)
            first = await private._link_to(first_token.ident)
            first.value = "first"
            second = await first._link_to(second_token.ident)
            second.value = "second"
            assert await root.get_state(SwitchingState) is second

            assert await second._link_to(first_token.ident) is first
            assert await root.get_state(SwitchingState) is first
            assert first._linked_from == {private_token.ident}
            assert not second._linked_from
            assert first.value == "first"

            assert await first._link_to(second_token.ident) is second
            assert await first._link_to(first_token.ident) is first
            assert await root.get_state(SwitchingState) is first

            with pytest.raises(ReflexRuntimeError) as invalid_link:
                await first._link_to("bad_token")
            assert str(invalid_link.value) == (
                f"Invalid token bad_token for linking state {SwitchingState.get_full_name()}, "
                "cannot use underscore (_) in the token name."
            )
            assert root._reflex_internal_links == {
                SwitchingState.get_full_name(): first_token.ident
            }
            assert await root.get_state(SwitchingState) is first
            assert first._linked_from == {private_token.ident}

        assert await root.get_state(SwitchingState) is private
        if isinstance(state_manager, StateManagerRedis):
            # Flush any outstanding lease before checking the stored snapshot.
            await state_manager.close()
        for state_token, expected_value in (
            (first_token, "first"),
            (second_token, "second"),
        ):
            saved = await state_manager.get_state(state_token)
            assert (await saved.get_state(SwitchingState)).value == expected_value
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


class LinkedPatchRoot(BaseState):
    """The root of the trees the linked-state delta tests build."""


class LinkedPatchShared(LinkedPatchRoot):
    """A linked state with a computed var that reads the router."""

    counter: int = 0

    @rx.var
    def client_token(self) -> str:
        """Read the token of the client whose tree holds this state.

        Returns:
            The router session's client token.
        """
        return self.router.session.client_token


def _linked_trees() -> tuple[LinkedPatchRoot, LinkedPatchShared, LinkedPatchShared]:
    """Build a client's tree and a linked tree, both clean, with their own tokens.

    Returns:
        The client's root, its private shared state and the linked shared state,
        whose cached client_token belongs to the linked tree.
    """
    private_tree = LinkedPatchRoot()
    private_tree.router = RouterData(session=SessionData(client_token="private"))
    linked_tree = LinkedPatchRoot()
    linked_tree.router = RouterData(session=SessionData(client_token="linked"))
    name = LinkedPatchShared.get_name()
    private_state = cast(LinkedPatchShared, private_tree.substates[name])
    linked_state = cast(LinkedPatchShared, linked_tree.substates[name])
    assert linked_state.client_token == "linked"
    private_tree._clean()
    linked_tree._clean()
    return private_tree, private_state, linked_state


@pytest.mark.asyncio
@pytest.mark.parametrize(("full_delta", "counter"), [(False, 1), (True, 0)])
async def test_linked_state_event_delta_omits_unchanged_router(
    full_delta: bool, counter: int
):
    """A linked-state event sends its change and router readers, not the router.

    An event sets the counter. A link changes nothing, and sends the unchanged
    counter because it sends all the vars of the linked state.

    Args:
        full_delta: Whether the patch links the state, sending all its vars.
        counter: The counter the delta sends.
    """
    private_tree, private_state, linked_state = _linked_trees()

    async with _patch_state(private_state, linked_state, full_delta=full_delta):
        if not full_delta:
            linked_state.counter = counter
        delta = await private_tree._get_resolved_delta()

    assert delta == {
        linked_state.get_full_name(): {
            "client_token" + FIELD_MARKER: "private",
            "counter" + FIELD_MARKER: counter,
        }
    }


@pytest.mark.asyncio
async def test_linked_state_event_delta_keeps_changed_router():
    """A router change made by the event, such as a navigation, is still sent."""
    private_tree, private_state, linked_state = _linked_trees()
    private_tree.router = RouterData(
        session=SessionData(client_token="private"), route_id="/other"
    )

    async with _patch_state(private_state, linked_state):
        delta = await private_tree._get_resolved_delta()

    assert delta == {
        private_tree.get_full_name(): {
            name + FIELD_MARKER: getattr(private_tree, name) for name in ROUTER_VARS
        },
        linked_state.get_full_name(): {"client_token" + FIELD_MARKER: "private"},
    }
    assert delta[private_tree.get_full_name()]["rx_router_route_id" + FIELD_MARKER] == (
        "/other"
    )


@pytest.mark.asyncio
async def test_linked_state_event_delta_keeps_synced_storage(
    clean_registration_context: RegistrationContext,
):
    """A storage value synced while the linked state is patched in is sent.

    Args:
        clean_registration_context: Isolate the storage state classes for this test.
    """

    class StoragePatchRoot(BaseState):
        """A root with a computed var that reads the router."""

        @rx.var
        def router_value(self) -> str:
            """Read the token from the current router session.

            Returns:
                The router session's client token.
            """
            return self.router.session.client_token

    class StoragePatchSource(StoragePatchRoot):
        """The linked state writing to the shared storage key."""

        value: str = rx.LocalStorage("", name="shared", sync=True)

    class StoragePatchSibling(StoragePatchRoot):
        """The sibling receiving the synchronized storage value."""

        value: str = rx.LocalStorage("", name="shared", sync=True)

    private_tree = StoragePatchRoot()
    linked_tree = StoragePatchRoot()
    private_state = private_tree.substates[StoragePatchSource.get_name()]
    linked_state = cast(
        StoragePatchSource, linked_tree.substates[StoragePatchSource.get_name()]
    )
    sibling_state = cast(
        StoragePatchSibling, private_tree.substates[StoragePatchSibling.get_name()]
    )
    private_tree._clean()
    linked_state.value = "updated"

    async with _patch_state(private_state, linked_state):
        delta = private_tree.get_delta()

    assert sibling_state.value == "updated"
    assert delta == {
        private_tree.get_full_name(): {"router_value" + FIELD_MARKER: ""},
        sibling_state.get_full_name(): {"value" + FIELD_MARKER: "updated"},
    }
