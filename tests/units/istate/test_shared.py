"""Unit tests for shared state fan-out to other linked clients."""

import asyncio
import contextlib
import dataclasses
import gc
import pickle
import weakref
from contextlib import asynccontextmanager
from pathlib import Path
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
from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.redis import StateManagerRedis
from reflex.istate.manager.token import BaseStateToken
from reflex.istate.shared import (
    SharedState,
    SharedStateBaseInternal,
    _do_update_other_tokens,
    _owned_field_names,
    _patch_state,
)
from reflex.state import BaseState, OnLoadInternalState, State
from reflex.utils import prerequisites
from reflex.utils.token_manager import (
    LocalTokenManager,
    RedisTokenManager,
    SocketRecord,
)
from tests.units.mock_redis import mock_redis as create_mock_redis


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

    held_token = BaseStateToken(ident="acquired", cls=HeldState)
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
        assert shared_base._held_patches is None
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


@pytest.mark.asyncio
async def test_state_fetched_from_a_linked_tree_stays_out_of_the_entered_tree(
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    mock_root_event_context: EventContext,
):
    """Entering a client's state leaves a state fetched from a linked tree alone.

    Linking locks the linked token through the client's event context, so a
    state of that tree looks like one of the client's own to ``get_state``.
    Putting it into the client's tree would copy the client's values over the
    linked token's.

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

    class Plain(State):
        value: int = 0

    class LinkedCounter(rx.SharedState):
        count: int = 0

    ctx = mock_root_event_context.fork(token="private")
    shared_plain = BaseStateToken(ident="sharedtok", cls=Plain)
    context_token = EventContext.set(ctx)
    try:
        async with ctx.modify_state(shared_plain, with_links=False) as shared_root:
            (await shared_root.get_state(Plain)).value = 2
        async with ctx.modify_state(
            BaseStateToken(ident="private", cls=LinkedCounter)
        ) as root:
            (await root.get_state(Plain)).value = 1
            linked = await (await root.get_state(LinkedCounter))._link_to("sharedtok")

        other = await linked.get_state(Plain)
        assert other.value == 2
        async with root:
            pass

        assert other.value == 2
        assert other.parent_state is not root
        async with ctx.modify_state(shared_plain, with_links=False) as shared_root:
            assert (await shared_root.get_state(Plain)).value == 2
        async with ctx.modify_state(
            BaseStateToken(ident="private", cls=Plain), with_links=False
        ) as root:
            assert (await root.get_state(Plain)).value == 1
    finally:
        EventContext.reset(context_token)


@pytest.mark.asyncio
async def test_taking_a_lock_records_no_fetched_state(
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    mock_root_event_context: EventContext,
):
    """The states the framework gets while it takes or releases a lock are not fetched ones.

    Linking calls ``get_state`` before the lock is recorded as held and after
    it is released. Only a state a handler got outside of the lock is put into
    the tree a later entry locks.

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

    class LinkedTotal(rx.SharedState):
        total: int = 0

    ctx = mock_root_event_context.fork(token="private")
    token = BaseStateToken(ident="private", cls=LinkedTotal)
    context_token = EventContext.set(ctx)
    try:
        with patch("reflex.istate.shared._do_update_other_tokens"):
            async with ctx.modify_state(token) as root:
                await (await root.get_state(LinkedTotal))._link_to("sharedtok")
            for _ in range(2):
                async with ctx.modify_state(token) as root:
                    (await root.get_state(LinkedTotal)).total += 1
        assert dict(ctx.state_locks.fetched) == {}
    finally:
        EventContext.reset(context_token)


def _isolate_shared_state_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    """Restore root state shared-state metadata changed by defining SharedState subclasses."""
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )


def _create_state_manager(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> StateManager:
    """Create a state manager for the requested backend mode.

    Args:
        mode: Backend mode ("memory", "disk", or "redis").
        tmp_path: Temporary directory for disk state storage.
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        The initialized StateManager instance.

    Raises:
        ValueError: If mode is unknown.
    """
    if mode == "memory":
        return StateManagerMemory(token_expiration=60)
    if mode == "disk":
        monkeypatch.setattr(prerequisites, "get_states_dir", lambda: tmp_path)
        return StateManagerDisk(token_expiration=60)
    if mode == "redis":
        return StateManagerRedis(
            redis=create_mock_redis(),
            token_expiration=60,
            lock_expiration=1500,
            lock_warning_threshold=1000,
            oplock_hold_time_ms=750,
        )
    msg = f"Unsupported state manager mode: {mode}"
    raise ValueError(msg)


@pytest.mark.parametrize("mode", ["memory", "disk", "redis"])
async def test_modify_linked_states_acquires_tokens_in_canonical_order(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Clients with links in opposite dict orders acquire shared locks in canonical order."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    class RoomB(SharedState):
        val: int = 0

    sm = _create_state_manager(mode, tmp_path, monkeypatch)
    try:
        c1 = BaseStateToken(ident="client-1", cls=State)
        c2 = BaseStateToken(ident="client-2", cls=State)
        noop_enqueue = AsyncMock()
        with EventContext(
            token="client-1",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=noop_enqueue,
            emit_delta_impl=None,
        ):
            async with sm.modify_state_with_links(c1) as root1:
                await (await root1.get_state(RoomA))._link_to("room-1")
                await (await root1.get_state(RoomB))._link_to("room-2")
                root1._clean()

        with EventContext(
            token="client-2",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=noop_enqueue,
            emit_delta_impl=None,
        ):
            async with sm.modify_state_with_links(c2) as root2:
                # Reverse insertion order relative to client-1.
                await (await root2.get_state(RoomB))._link_to("room-2")
                await (await root2.get_state(RoomA))._link_to("room-1")
                root2._clean()

        acquired_order: dict[str, list[str]] = {"client-1": [], "client-2": []}
        original_modify_state = sm.modify_state

        @contextlib.asynccontextmanager
        async def recording_modify_state(token, **context):
            coerced = sm._coerce_token(token)
            try:
                current_client = EventContext.get().token
            except LookupError:
                current_client = None
            should_yield = False
            async with original_modify_state(coerced, **context) as state:
                if (
                    coerced.ident.startswith("room-")
                    and current_client in acquired_order
                ):
                    order = acquired_order[current_client]
                    order.append(coerced.ident)
                    if len(order) == 1:
                        should_yield = True
                if should_yield:
                    # Force the other client to run while this client holds its first lock.
                    await asyncio.sleep(0.01)
                yield state

        monkeypatch.setattr(sm, "modify_state", recording_modify_state)

        async def increment_both(client_ident: str, client_token: BaseStateToken):
            with EventContext(
                token=client_ident,
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=noop_enqueue,
                emit_delta_impl=None,
            ):
                async with sm.modify_state_with_links(client_token) as root:
                    (await root.get_state(RoomA)).val += 1
                    (await root.get_state(RoomB)).val += 1
                    root._clean()

        async with asyncio.timeout(1.0):
            await asyncio.gather(
                increment_both("client-1", c1),
                increment_both("client-2", c2),
            )

        assert acquired_order == {
            "client-1": ["room-1", "room-2"],
            "client-2": ["room-1", "room-2"],
        }
        async with sm.modify_state(BaseStateToken(ident="room-1", cls=RoomA)) as r1:
            assert (await r1.get_state(RoomA)).val == 2
        async with sm.modify_state(BaseStateToken(ident="room-2", cls=RoomB)) as r2:
            assert (await r2.get_state(RoomB)).val == 2
    finally:
        await sm.close()


@pytest.mark.parametrize("mode", ["memory", "disk", "redis"])
async def test_dynamic_link_to_opposite_order_does_not_deadlock(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Concurrent clients dynamically calling _link_to in opposite orders do not deadlock."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    class RoomB(SharedState):
        val: int = 0

    sm = _create_state_manager(mode, tmp_path, monkeypatch)
    try:
        c1 = BaseStateToken(ident="client-1", cls=RoomA)
        c2 = BaseStateToken(ident="client-2", cls=RoomA)

        noop_enqueue = AsyncMock()
        with patch("reflex.istate.shared._do_update_other_tokens"):
            with EventContext(
                token="client-1",
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=noop_enqueue,
                emit_delta_impl=None,
            ):
                async with sm.modify_state_with_links(c1) as root1:
                    root1.rx_router_session = dataclasses.replace(
                        root1.rx_router_session, client_token="client-1"
                    )
                    await (await root1.get_state(RoomA))._link_to("room-1")

            with EventContext(
                token="client-2",
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=noop_enqueue,
                emit_delta_impl=None,
            ):
                async with sm.modify_state_with_links(c2) as root2:
                    root2.rx_router_session = dataclasses.replace(
                        root2.rx_router_session, client_token="client-2"
                    )
                    await (await root2.get_state(RoomB))._link_to("room-2")

            async def link_second(
                ident: str,
                tok: BaseStateToken,
                cls: type[SharedState],
                target_room: str,
            ):
                with EventContext(
                    token=ident,
                    session_token=SessionToken.SYSTEM,
                    state_manager=sm,
                    enqueue_impl=noop_enqueue,
                    emit_delta_impl=None,
                ):
                    async with sm.modify_state_with_links(tok) as root:
                        await asyncio.sleep(0.01)
                        await (await root.get_state(cls))._link_to(target_room)

            async with asyncio.timeout(1.0):
                await asyncio.gather(
                    link_second("client-1", c1, RoomB, "room-2"),
                    link_second("client-2", c2, RoomA, "room-1"),
                )

        expected_links = {
            RoomA.get_full_name(): "room-1",
            RoomB.get_full_name(): "room-2",
        }
        async with sm.modify_state(c1) as root1:
            assert isinstance(root1, State)
            assert root1._reflex_internal_links == expected_links
        async with sm.modify_state(c2) as root2:
            assert isinstance(root2, State)
            assert root2._reflex_internal_links == expected_links
        async with sm.modify_state(BaseStateToken(ident="room-1", cls=RoomA)) as r1:
            assert (await r1.get_state(RoomA))._linked_from == {"client-1", "client-2"}
        async with sm.modify_state(BaseStateToken(ident="room-2", cls=RoomB)) as r2:
            assert (await r2.get_state(RoomB))._linked_from == {"client-1", "client-2"}
    finally:
        await sm.close()


async def test_lazy_resolve_linked_state_opposite_order_redis(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Uncached linked states resolved lazily in opposite get_state orders do not deadlock."""
    _isolate_shared_state_metadata(monkeypatch)

    class PrivateState(State):
        pass

    class RoomA(SharedState):
        val: int = 0

    class RoomB(SharedState):
        val: int = 0

    redis = create_mock_redis()
    setup_sm = StateManagerRedis(
        redis=redis,
        token_expiration=60,
        lock_expiration=1500,
        lock_warning_threshold=1000,
        oplock_hold_time_ms=750,
    )
    noop_enqueue = AsyncMock()
    try:
        for ident in ("client-1", "client-2"):
            with EventContext(
                token=ident,
                session_token=SessionToken.SYSTEM,
                state_manager=setup_sm,
                enqueue_impl=noop_enqueue,
                emit_delta_impl=None,
            ):
                async with setup_sm.modify_state_with_links(
                    BaseStateToken(ident=ident, cls=State)
                ) as root:
                    await (await root.get_state(RoomA))._link_to("room-1")
                    await (await root.get_state(RoomB))._link_to("room-2")
    finally:
        await setup_sm.close()

    sm = StateManagerRedis(
        redis=redis,
        token_expiration=60,
        lock_expiration=1500,
        lock_warning_threshold=1000,
        oplock_hold_time_ms=750,
    )
    assert sm._cached_states == {}
    assert sm._local_leases == {}
    try:

        async def resolve_in_order(
            ident: str, first: type[SharedState], second: type[SharedState]
        ):
            with EventContext(
                token=ident,
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=noop_enqueue,
                emit_delta_impl=None,
            ):
                async with sm.modify_state_with_links(
                    BaseStateToken(ident=ident, cls=PrivateState)
                ) as root:
                    s1 = await root.get_state(first)
                    await asyncio.sleep(0.01)
                    s2 = await root.get_state(second)
                    s1.val += 1  # pyright: ignore[reportAttributeAccessIssue]
                    s2.val += 1  # pyright: ignore[reportAttributeAccessIssue]

        async with asyncio.timeout(1.0):
            await asyncio.gather(
                resolve_in_order("client-1", RoomA, RoomB),
                resolve_in_order("client-2", RoomB, RoomA),
            )

        async with sm.modify_state(BaseStateToken(ident="room-1", cls=RoomA)) as r1:
            assert (await r1.get_state(RoomA)).val == 2
        async with sm.modify_state(BaseStateToken(ident="room-2", cls=RoomB)) as r2:
            assert (await r2.get_state(RoomB)).val == 2
    finally:
        await sm.close()


@pytest.mark.parametrize("mode", ["memory", "disk"])
async def test_dirty_out_of_order_dynamic_link_breaks_deadlock(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Dirty higher-ordered locks cannot be dropped, so a cycle raises instead of hanging."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    class RoomB(SharedState):
        val: int = 0

    sm = _create_state_manager(mode, tmp_path, monkeypatch)
    try:
        c1 = BaseStateToken(ident="client-1", cls=RoomA)
        c2 = BaseStateToken(ident="client-2", cls=RoomA)

        noop_enqueue = AsyncMock()
        with EventContext(
            token="client-1",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=noop_enqueue,
            emit_delta_impl=None,
        ):
            async with sm.modify_state_with_links(c1) as root1:
                await (await root1.get_state(RoomA))._link_to("room-1")

        with EventContext(
            token="client-2",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=noop_enqueue,
            emit_delta_impl=None,
        ):
            async with sm.modify_state_with_links(c2) as root2:
                await (await root2.get_state(RoomB))._link_to("room-2")

        barrier = asyncio.Barrier(2)

        async def mutate_and_link(
            ident: str,
            tok: BaseStateToken,
            dirty_cls: type[SharedState],
            link_cls: type[SharedState],
            target_room: str,
        ):
            with EventContext(
                token=ident,
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=noop_enqueue,
                emit_delta_impl=None,
            ):
                async with sm.modify_state_with_links(tok) as root:
                    (await root.get_state(dirty_cls)).val += 1  # pyright: ignore[reportAttributeAccessIssue]
                    await barrier.wait()
                    await (await root.get_state(link_cls))._link_to(target_room)

        async with asyncio.timeout(2.0):
            results = await asyncio.gather(
                mutate_and_link("client-1", c1, RoomA, RoomB, "room-2"),
                mutate_and_link("client-2", c2, RoomB, RoomA, "room-1"),
                return_exceptions=True,
            )

        if results[0] is None:
            assert isinstance(results[1], ReflexRuntimeError)
            assert (
                str(results[1])
                == "Deadlock detected while acquiring lock for token room-1."
            )
            async with sm.modify_state(c2) as root2:
                assert isinstance(root2, State)
                assert root2._reflex_internal_links == {RoomB.get_full_name(): "room-2"}
        else:
            assert results[1] is None
            assert isinstance(results[0], ReflexRuntimeError)
            assert (
                str(results[0])
                == "Deadlock detected while acquiring lock for token room-2."
            )
            async with sm.modify_state(c1) as root1:
                assert isinstance(root1, State)
                assert root1._reflex_internal_links == {RoomA.get_full_name(): "room-1"}
        assert all(not lock.locked() for lock in sm._states_locks.values())  # pyright: ignore[reportAttributeAccessIssue]
    finally:
        await sm.close()


@pytest.mark.parametrize("mode", ["memory", "disk", "redis"])
async def test_same_handler_dual_link_to_opposite_order(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Linking two rooms in opposite orders within a single handler succeeds for both clients."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    class RoomB(SharedState):
        val: int = 0

    sm = _create_state_manager(mode, tmp_path, monkeypatch)
    try:
        c1 = BaseStateToken(ident="client-1", cls=RoomA)
        c2 = BaseStateToken(ident="client-2", cls=RoomA)

        async def link_both(
            ident: str,
            tok: BaseStateToken,
            first_cls: type[SharedState],
            first_room: str,
            second_cls: type[SharedState],
            second_room: str,
        ):
            with EventContext(
                token=ident,
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=AsyncMock(),
                emit_delta_impl=None,
            ):
                async with sm.modify_state_with_links(tok) as root:
                    await (await root.get_state(first_cls))._link_to(first_room)
                    await asyncio.sleep(0.01)
                    await (await root.get_state(second_cls))._link_to(second_room)

        with patch("reflex.istate.shared._do_update_other_tokens"):
            async with asyncio.timeout(1.0):
                await asyncio.gather(
                    link_both("client-1", c1, RoomA, "room-1", RoomB, "room-2"),
                    link_both("client-2", c2, RoomB, "room-2", RoomA, "room-1"),
                )

        expected_links = {
            RoomA.get_full_name(): "room-1",
            RoomB.get_full_name(): "room-2",
        }
        async with sm.modify_state(c1) as root1:
            assert isinstance(root1, State)
            assert root1._reflex_internal_links == expected_links
        async with sm.modify_state(c2) as root2:
            assert isinstance(root2, State)
            assert root2._reflex_internal_links == expected_links
    finally:
        await sm.close()


async def test_failed_link_to_restores_released_higher_locks(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Catching a failed lower-ordered _link_to restores temporarily released rooms."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    class RoomB(SharedState):
        val: int = 0

    sm = StateManagerMemory(token_expiration=60)
    try:
        c2 = BaseStateToken(ident="client-2", cls=RoomA)
        with EventContext(
            token="client-2",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=AsyncMock(),
            emit_delta_impl=None,
        ) as ctx:
            async with ctx.modify_state(c2) as root:
                linked_b = await (await root.get_state(RoomB))._link_to("room-2")
                linked_b.val = 7
                root._clean()

        original_modify_state = sm.modify_state

        @contextlib.asynccontextmanager
        async def failing_room1_modify_state(token, **context):
            coerced = sm._coerce_token(token)
            if coerced.ident == "room-1":
                msg = "Simulated lock failure on room-1."
                raise ReflexRuntimeError(msg)
            async with original_modify_state(coerced, **context) as state:
                yield state

        monkeypatch.setattr(sm, "modify_state", failing_room1_modify_state)

        with EventContext(
            token="client-2",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=AsyncMock(),
            emit_delta_impl=None,
        ) as ctx:
            async with ctx.modify_state(c2) as root:
                with pytest.raises(ReflexRuntimeError) as exc_info:
                    await (await root.get_state(RoomA))._link_to("room-1")
                assert str(exc_info.value) == "Simulated lock failure on room-1."
                # RoomB was re-acquired, re-patched, and remains writable for the handler.
                room_b = await root.get_state(RoomB)
                assert room_b._linked_to == "room-2"
                assert room_b.val == 7
                room_b.val = 8
                assert isinstance(root, State)
                assert root._reflex_internal_links == {RoomB.get_full_name(): "room-2"}
        async with sm.modify_state(BaseStateToken(ident="room-2", cls=RoomB)) as r2:
            assert (await r2.get_state(RoomB)).val == 8
    finally:
        await sm.close()


@pytest.mark.parametrize("mode", ["memory", "disk"])
async def test_client_cross_link_detects_deadlock(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Two clients cross-linking to each other's locked tokens break the cycle cleanly."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    sm = _create_state_manager(mode, tmp_path, monkeypatch)
    try:
        c1 = BaseStateToken(ident="client-1", cls=RoomA)
        c2 = BaseStateToken(ident="client-2", cls=RoomA)
        barrier = asyncio.Barrier(2)

        async def cross_link(ident: str, tok: BaseStateToken, target: str):
            with EventContext(
                token=ident,
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=AsyncMock(),
                emit_delta_impl=None,
            ):
                async with sm.modify_state_with_links(tok) as root:
                    await barrier.wait()
                    await (await root.get_state(RoomA))._link_to(target)

        with patch("reflex.istate.shared._do_update_other_tokens"):
            async with asyncio.timeout(2.0):
                results = await asyncio.gather(
                    cross_link("client-1", c1, "client-2"),
                    cross_link("client-2", c2, "client-1"),
                    return_exceptions=True,
                )

        if results[0] is None:
            assert isinstance(results[1], ReflexRuntimeError)
            assert (
                str(results[1])
                == "Deadlock detected while acquiring lock for token client-1."
            )
            async with sm.modify_state(c2) as root2:
                assert isinstance(root2, State)
                assert root2._reflex_internal_links == {}
        else:
            assert results[1] is None
            assert isinstance(results[0], ReflexRuntimeError)
            assert (
                str(results[0])
                == "Deadlock detected while acquiring lock for token client-2."
            )
            async with sm.modify_state(c1) as root1:
                assert isinstance(root1, State)
                assert root1._reflex_internal_links == {}
        assert all(not lock.locked() for lock in sm._states_locks.values())  # pyright: ignore[reportAttributeAccessIssue]
    finally:
        await sm.close()


@pytest.mark.parametrize("mode", ["memory", "disk"])
async def test_client_self_link_detects_deadlock(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Linking a shared state to the client's own locked token raises instead of hanging."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    sm = _create_state_manager(mode, tmp_path, monkeypatch)
    try:
        c1 = BaseStateToken(ident="client-1", cls=RoomA)
        with EventContext(
            token="client-1",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=AsyncMock(),
            emit_delta_impl=None,
        ):
            async with asyncio.timeout(2.0):
                with pytest.raises(ReflexRuntimeError) as exc_info:
                    async with sm.modify_state_with_links(c1) as root:
                        await (await root.get_state(RoomA))._link_to("client-1")
        assert (
            str(exc_info.value)
            == "Deadlock detected while acquiring lock for token client-1."
        )
        async with sm.modify_state(c1) as root1:
            assert isinstance(root1, State)
            assert root1._reflex_internal_links == {}
        assert all(not lock.locked() for lock in sm._states_locks.values())  # pyright: ignore[reportAttributeAccessIssue]
    finally:
        await sm.close()


@pytest.mark.parametrize("mode", ["memory", "disk", "redis"])
async def test_relink_to_already_held_token_restores_private_state(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Relinking one state to an already-held lower token restores private state cleanly."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    class RoomB(SharedState):
        val: int = 0

    sm = _create_state_manager(mode, tmp_path, monkeypatch)
    try:
        c1 = BaseStateToken(ident="client-1", cls=RoomA)
        with EventContext(
            token="client-1",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=AsyncMock(),
            emit_delta_impl=None,
        ) as ctx:
            async with ctx.modify_state(c1) as root:
                linked_a = await (await root.get_state(RoomA))._link_to("room-1")
                linked_a.val = 10
                linked_b = await (await root.get_state(RoomB))._link_to("room-2")
                linked_b.val = 20
                root._clean()

        with (
            patch("reflex.istate.shared._do_update_other_tokens"),
            EventContext(
                token="client-1",
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=AsyncMock(),
                emit_delta_impl=None,
            ) as ctx,
        ):
            async with ctx.modify_state(c1) as root:
                relinked_b = await (await root.get_state(RoomB))._link_to("room-1")
                assert relinked_b._linked_to == "room-1"
                relinked_b.val = 30
                root._clean()

        if mode != "redis":
            retained_root = sm.states[c1.cache_key]  # pyright: ignore[reportAttributeAccessIssue]
            retained_a = retained_root._get_state_from_cache(RoomA)
            retained_b = retained_root._get_state_from_cache(RoomB)
            assert retained_a.val == 0
            assert retained_a._linked_to == ""
            assert retained_b.val == 0
            assert retained_b._linked_to == ""

        async with sm.modify_state(c1) as private_root:
            private_a = private_root._get_state_from_cache(RoomA)
            assert private_a.val == 0
            assert private_a._linked_to == ""
            assert isinstance(private_root, State)
            assert private_root._reflex_internal_links == {
                RoomA.get_full_name(): "room-1",
                RoomB.get_full_name(): "room-1",
            }
        async with sm.modify_state(
            BaseStateToken(ident="client-1", cls=RoomB)
        ) as private_root_b:
            private_b = private_root_b._get_state_from_cache(RoomB)
            assert private_b.val == 0
            assert private_b._linked_to == ""
        async with sm.modify_state(BaseStateToken(ident="room-1", cls=RoomA)) as r1_a:
            assert r1_a._get_state_from_cache(RoomA).val == 10
        async with sm.modify_state(BaseStateToken(ident="room-1", cls=RoomB)) as r1_b:
            assert r1_b._get_state_from_cache(RoomB).val == 30
        async with sm.modify_state(BaseStateToken(ident="room-2", cls=RoomB)) as r2:
            room2_b = await r2.get_state(RoomB)
            assert room2_b.val == 20
            assert room2_b._linked_from == set()
    finally:
        await sm.close()


async def test_failed_patch_state_rolls_back_target_link_metadata(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Failing inside _patch_state restores target-side _linked_from/_linked_to metadata."""
    _isolate_shared_state_metadata(monkeypatch)

    class BrokenRoom(SharedState):
        val: int = 0
        fail: bool = False

        @rx.var
        def computed_val(self) -> int:
            """Compute a value that fails when configured to break patching.

            Returns:
                The current counter value.

            Raises:
                ReflexRuntimeError: When ``fail`` is enabled.
            """
            if self.fail:
                msg = "Simulated computed var failure during patch."
                raise ReflexRuntimeError(msg)
            return self.val

    sm = StateManagerMemory(token_expiration=60)
    try:
        r1 = BaseStateToken(ident="room-1", cls=BrokenRoom)
        c1 = BaseStateToken(ident="client-1", cls=BrokenRoom)
        async with sm.modify_state(r1) as room_root:
            room_state = await room_root.get_state(BrokenRoom)
            room_state.val = 5
            room_state.fail = True
            room_root._clean()
            room_state._was_touched = False

        with (
            patch("reflex.istate.shared._do_update_other_tokens") as do_update,
            EventContext(
                token="client-1",
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=AsyncMock(),
                emit_delta_impl=None,
            ) as ctx,
        ):
            with pytest.raises(ReflexRuntimeError) as exc_info:
                async with ctx.modify_state(c1) as root:
                    await (await root.get_state(BrokenRoom))._link_to("room-1")
            assert str(exc_info.value) == "Simulated computed var failure during patch."

        do_update.assert_not_called()
        async with sm.modify_state(c1) as client_root:
            assert isinstance(client_root, State)
            assert client_root._reflex_internal_links == {}
        async with sm.modify_state(r1) as room_root:
            room_state = await room_root.get_state(BrokenRoom)
            assert room_state._linked_from == set()
            assert room_state._linked_to == ""
            assert not room_state._was_touched
            assert room_state.dirty_vars == set()
    finally:
        await sm.close()


async def test_reacquire_preserves_kept_child_state_reference(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Re-acquiring a Redis token preserves kept child substate references in place."""
    _isolate_shared_state_metadata(monkeypatch)

    class ParentRoom(SharedState):
        pass

    class ChildRoom(ParentRoom):
        note: str = "initial"

    class OtherRoom(SharedState):
        val: int = 0

    redis = create_mock_redis()
    sm = StateManagerRedis(
        redis=redis,
        token_expiration=60,
        lock_expiration=1500,
        lock_warning_threshold=1000,
        oplock_hold_time_ms=750,
    )
    # Disable oplock so releasing room-2 clears its cached tree and re-acquire reloads fresh objects.
    monkeypatch.setattr(sm, "_oplock_enabled", False)
    try:
        async with sm.modify_state(
            BaseStateToken(ident="room-2", cls=ParentRoom)
        ) as r2:
            child_init = await r2.get_state(ChildRoom)
            child_init.note = "seeded"

        with EventContext(
            token="client-1",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=AsyncMock(),
            emit_delta_impl=None,
        ) as ctx:
            async with ctx.modify_state(
                BaseStateToken(ident="client-1", cls=State)
            ) as root:
                room_parent = await (await root.get_state(ParentRoom))._link_to(
                    "room-2"
                )
                kept_child = await room_parent.get_state(ChildRoom)
                assert kept_child.note == "seeded"

                # Lower-ordered link temporarily releases and re-acquires room-2.
                await (await root.get_state(OtherRoom))._link_to("room-1")

                assert room_parent.substates[ChildRoom.get_name()] is kept_child
                assert await room_parent.get_state(ChildRoom) is kept_child
                kept_child.note = "updated-after-reacquire"

        async with sm.modify_state(
            BaseStateToken(ident="room-2", cls=ParentRoom)
        ) as r2:
            persisted_child = await r2.get_state(ChildRoom)
            assert persisted_child.note == "updated-after-reacquire"
    finally:
        await sm.close()


@pytest.mark.parametrize("mode", ["memory", "disk", "redis"])
async def test_timeout_during_lower_link_restores_earlier_rooms(
    mode: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Cancelling a lower-ordered _link_to with asyncio.timeout keeps earlier rooms patched."""
    _isolate_shared_state_metadata(monkeypatch)

    class RoomA(SharedState):
        val: int = 0

    class RoomB(SharedState):
        val: int = 0

    sm = _create_state_manager(mode, tmp_path, monkeypatch)
    room1_held = asyncio.Event()
    release_room1 = asyncio.Event()

    async def hold_room1() -> None:
        async with sm.modify_state(BaseStateToken(ident="room-1", cls=RoomB)):
            room1_held.set()
            await release_room1.wait()

    blocker = asyncio.create_task(hold_room1())
    try:
        await room1_held.wait()
        with EventContext(
            token="client-1",
            session_token=SessionToken.SYSTEM,
            state_manager=sm,
            enqueue_impl=AsyncMock(),
            emit_delta_impl=None,
        ) as ctx:
            async with ctx.modify_state(
                BaseStateToken(ident="client-1", cls=State)
            ) as root:
                assert isinstance(root, State)
                root.router = RouterData(session=SessionData(client_token="client-1"))
                room_a = await (await root.get_state(RoomA))._link_to("room-2")
                with pytest.raises(TimeoutError):
                    async with asyncio.timeout(0.05):
                        await (await root.get_state(RoomB))._link_to("room-1")

                assert root._reflex_internal_links == {RoomA.get_full_name(): "room-2"}
                live_room_a = await root.get_state(RoomA)
                assert live_room_a is room_a
                assert live_room_a._linked_to == "room-2"
                assert live_room_a._linked_from == {"client-1"}
                live_room_a.val = 99

        async with sm.modify_state(BaseStateToken(ident="room-2", cls=RoomA)) as r2:
            assert (await r2.get_state(RoomA)).val == 99
    finally:
        release_room1.set()
        await blocker
        await sm.close()


async def test_multiple_linked_states_preserve_private_computed_var_in_memory(
    monkeypatch: pytest.MonkeyPatch,
    forked_registration_context: RegistrationContext,
):
    """Patching alphabetically earlier linked states before later ones preserves computed vars."""
    _isolate_shared_state_metadata(monkeypatch)

    class SharedNotes(SharedState):
        note: str = ""

    class SharedRoom(SharedState):
        _who: str = "world"

    class PrivateReader(State):
        @rx.var
        async def greeting(self) -> str:
            """Read the linked room's current name.

            Returns:
                The greeting string.
            """
            shared = await self.get_state(SharedRoom)
            return f"Hello, {shared._who}!"

        @rx.var
        async def linked_to(self) -> str:
            """Read the linked room token.

            Returns:
                The current linked token.
            """
            shared = await self.get_state(SharedRoom)
            return shared._linked_to

    # Ensure SharedNotes sorts before SharedRoom in canonical token-state order.
    assert SharedNotes.get_full_name() < SharedRoom.get_full_name()

    sm = StateManagerMemory(token_expiration=60)
    try:
        with (
            patch("reflex.istate.shared._do_update_other_tokens"),
            EventContext(
                token="tab-1",
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=AsyncMock(),
                emit_delta_impl=None,
            ) as ctx1,
        ):
            async with ctx1.modify_state(
                BaseStateToken(ident="tab-1", cls=SharedRoom)
            ) as root1:
                assert isinstance(root1, State)
                root1.router = RouterData(session=SessionData(client_token="tab-1"))
                root1._clean()
                shared1 = await (await root1.get_state(SharedRoom))._link_to("shared-1")
                shared1._who = "Diana"

        with (
            patch("reflex.istate.shared._do_update_other_tokens"),
            EventContext(
                token="tab-2",
                session_token=SessionToken.SYSTEM,
                state_manager=sm,
                enqueue_impl=AsyncMock(),
                emit_delta_impl=None,
            ) as ctx2,
        ):
            async with ctx2.modify_state(
                BaseStateToken(ident="tab-2", cls=SharedRoom)
            ) as root2:
                assert isinstance(root2, State)
                root2.router = RouterData(session=SessionData(client_token="tab-2"))
                reader = await root2.get_state(PrivateReader)
                assert await reader.greeting == "Hello, world!"
                assert await reader.linked_to == ""
                root2._clean()

            async with ctx2.modify_state(
                BaseStateToken(ident="tab-2", cls=SharedRoom)
            ) as root2:
                await (await root2.get_state(SharedRoom))._link_to("shared-1")
                link1_delta = await root2._get_resolved_delta()
                root2._clean()
                assert link1_delta[PrivateReader.get_full_name()] == {
                    "greeting" + FIELD_MARKER: "Hello, Diana!",
                    "linked_to" + FIELD_MARKER: "shared-1",
                }

            async with ctx2.modify_state(
                BaseStateToken(ident="tab-2", cls=SharedNotes)
            ) as root2:
                await (await root2.get_state(SharedNotes))._link_to("shared-1")
                await root2._get_resolved_delta()
                root2._clean()

            async with ctx2.modify_state(
                BaseStateToken(ident="tab-2", cls=OnLoadInternalState)
            ) as root2:
                assert isinstance(root2, State)
                root2.is_hydrated = True
                followup_delta = await root2._get_resolved_delta()
                root2._clean()

            assert followup_delta == {
                State.get_full_name(): {"is_hydrated" + FIELD_MARKER: True},
                PrivateReader.get_full_name(): {
                    "greeting" + FIELD_MARKER: "Hello, Diana!",
                    "linked_to" + FIELD_MARKER: "shared-1",
                },
            }
    finally:
        await sm.close()


def test_owned_field_names_per_class_cache_avoids_eviction_and_leaks(
    clean_registration_context: RegistrationContext,
):
    """Cached owned field names scale past 256 classes, follow GC, and refresh on add_var.

    Args:
        clean_registration_context: Isolate dynamically registered states for this test.
    """

    class ManyBase(BaseState):
        base_field: int = 0

    states = [
        type(
            f"DynamicOwnedState{i}",
            (ManyBase,),
            {
                "__module__": __name__,
                "__annotations__": {f"field_{i}": int},
                f"field_{i}": i,
            },
        )
        for i in range(300)
    ]

    for i, state_cls in enumerate(states):
        assert _owned_field_names(state_cls) == (f"field_{i}",)

    orig_get_fields = states[0].get_fields
    get_fields_calls = 0

    def spy_get_fields():
        nonlocal get_fields_calls
        get_fields_calls += 1
        return orig_get_fields()

    with patch.object(states[0], "get_fields", side_effect=spy_get_fields):
        assert _owned_field_names(states[0]) == ("field_0",)
    assert get_fields_calls == 0

    states[0].add_var("added_var", int, 1)
    assert _owned_field_names(states[0]) == ("field_0", "added_var")

    with clean_registration_context.fork():
        temp_cls = type(
            "EphemeralOwnedState",
            (ManyBase,),
            {"__module__": __name__, "__annotations__": {"x": int}, "x": 1},
        )
        assert _owned_field_names(temp_cls) == ("x",)
        temp_ref = weakref.ref(temp_cls)
        del temp_cls
    gc.collect()
    assert temp_ref() is None
