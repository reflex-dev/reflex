"""Unit tests for shared state fan-out to other linked clients."""

import asyncio
import hashlib
import pickle
from contextlib import asynccontextmanager
from typing import cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
from reflex_base.constants import ROUTER_VARS, RouteVar
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import Event
from reflex_base.event.context import EventContext
from reflex_base.event.processor import BaseStateEventProcessor
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken
from reflex_base.utils.exceptions import ReflexRuntimeError

import reflex as rx
from reflex.istate.data import RouterData, SessionData
from reflex.istate.manager import StateManager
from reflex.istate.manager.token import BaseStateToken
from reflex.istate.shared import (
    SharedState,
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

    held_token = HeldState.shared_state_token("held")
    contended_token = ContendedState.shared_state_token("contended")
    state_manager = mock_root_event_context.state_manager
    context_token = EventContext.set(mock_root_event_context)
    try:
        root_state = State.get_root_state()(_reflex_internal_init=True)
        original_held = await root_state.get_state(HeldState)
        held_parent = original_held.parent_state
        assert held_parent is not None
        await root_state.get_state(ContendedState)
        root_state._reflex_internal_links = {
            HeldState.get_full_name(): "held",
            ContendedState.get_full_name(): "contended",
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
    # A link token may hold an underscore.
    shared_plain = LinkedCounter.shared_state_token("shared_tok").with_cls(Plain)
    context_token = EventContext.set(ctx)
    try:
        async with ctx.modify_state(shared_plain, with_links=False) as shared_root:
            (await shared_root.get_state(Plain)).value = 2
        async with ctx.modify_state(
            BaseStateToken(ident="private", cls=LinkedCounter)
        ) as root:
            (await root.get_state(Plain)).value = 1
            linked = await (await root.get_state(LinkedCounter))._link_to("shared_tok")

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


@pytest.mark.asyncio
async def test_background_get_state_of_a_linked_state_needs_the_lock(
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    state_manager: StateManager,
    mock_base_state_event_processor: BaseStateEventProcessor,
    token: str,
):
    """A background task gets a linked state only inside `async with self`.

    Outside the lock the client's tree holds its private copy of a linked
    state, not the linked one. Getting it there must fail the same way with
    every state manager, and must leave the private copy intact for the client
    to unlink to. A state the task got before the client linked it stays the
    private copy too, whether the task enters `async with self` or that state.
    The linked state the task got inside the lock can be entered on its own,
    and an async computed var gets the linked state while an event locks it.

    Args:
        monkeypatch: Restore root metadata changed by defining shared states.
        clean_registration_context: Isolate the temporary shared state classes.
        state_manager: The state manager under test, set before the processor
            copies the context holding it.
        mock_base_state_event_processor: Processes the client's events.
        token: The client token.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )
    # The disk manager keeps the states of earlier tests.
    link_token = f"room-{token}"
    outcomes: list[str] = []
    fetched, linked = asyncio.Event(), asyncio.Event()

    class Room(rx.SharedState):
        x: int = 0

        @rx.event
        def set_x(self, value: int):
            """Set x.

            Args:
                value: The new x.
            """
            self.x = value

        @rx.event
        def inc(self):
            """Increment x."""
            self.x += 1

        @rx.event
        async def link(self, link_token: str):
            """Link the room to a token.

            Args:
                link_token: The token to link to.
            """
            await self._link_to(link_token)

        @rx.event
        async def unlink(self):
            """Unlink the room."""
            await self._unlink()

    class Reader(State):
        read_inside: int = -1

        @rx.var
        async def room_x(self) -> int:
            """Get x of the room, resolved in the delta of every event.

            Returns:
                The x of the room in this client's tree.
            """
            return (await self.get_state(Room)).x

        @rx.event(background=True)
        async def read(self):
            """Get the room outside of the lock, then inside it and enter it."""
            try:
                room = await self.get_state(Room)
            except Exception as err:
                outcomes.append(f"{type(err).__name__}: {err}")
            else:
                outcomes.append(f"read x={room.x}")
            async with self:
                room = await self.get_state(Room)
                self.read_inside = room.x
            async with room:
                room.x += 1

        @rx.event(background=True)
        async def read_before_link(self):
            """Get the room outside of the lock, then inside it once linked."""
            outcomes.append(f"read x={(await self.get_state(Room)).x}")
            fetched.set()
            await linked.wait()
            async with self:
                self.read_inside = (await self.get_state(Room)).x

        @rx.event(background=True)
        async def enter_before_link(self):
            """Get the room outside of the lock, then enter it once linked."""
            room = await self.get_state(Room)
            fetched.set()
            await linked.wait()
            try:
                async with room:
                    room.x = -1
            except Exception as err:
                outcomes.append(f"{type(err).__name__}: {err}")
            async with self:
                room = await self.get_state(Room)
                room.x += 1
                self.read_inside = room.x

    def event(state_cls: type[BaseState], handler: str, **payload) -> Event:
        """Get an event of the client, which a page of it sends.

        Args:
            state_cls: The state of the handler.
            handler: The name of the handler.
            payload: The handler's arguments.

        Returns:
            The event.
        """
        return Event(
            name=f"{state_cls.get_full_name()}.{handler}",
            payload=payload,
            router_data={RouteVar.CLIENT_TOKEN: token, RouteVar.PATH: "/"},
        )

    async def run(state_cls: type[BaseState], handler: str, **payload) -> None:
        """Process one event of the client, with the tasks it starts.

        Args:
            state_cls: The state of the handler.
            handler: The name of the handler.
            payload: The handler's arguments.
        """
        async with mock_base_state_event_processor as processor:
            await processor.enqueue(token, event(state_cls, handler, **payload))

    async def values() -> tuple[tuple[int, str, list[str], int], int]:
        """Get the client's private room, the shared room and the background read.

        Returns:
            The private x, _linked_to and _linked_from, the shared x, and the
            value the background task read inside `async with self`.
        """
        states = []
        for state_token, state_cls in (
            (BaseStateToken(ident=token, cls=Room), Room),
            (Room.shared_state_token(link_token), Room),
            (BaseStateToken(ident=token, cls=Reader), Reader),
        ):
            # Under the lock: with opportunistic locking, only the manager
            # leasing the lock holds the latest values.
            async with state_manager.modify_state(state_token) as tree:
                states.append(await tree.get_state(state_cls))
        private, shared, reader = states
        assert isinstance(private, Room)
        assert isinstance(shared, Room)
        assert isinstance(reader, Reader)
        return (
            private.x,
            private._linked_to,
            sorted(private._linked_from),
            shared.x,
        ), reader.read_inside

    await run(Room, "set_x", value=5)
    await run(Room, "link", link_token=link_token)
    await run(Room, "set_x", value=99)
    await run(Reader, "read")

    assert outcomes == [
        (
            f"ImmutableStateError: {Room.__name__} is linked to a shared state, "
            "which a background task can only get inside `async with self`."
        )
    ]
    assert await values() == ((5, "", [], 100), 99)

    await run(Room, "unlink")
    await run(Room, "inc")
    assert await values() == ((6, "", [], 100), 99)

    await run(Room, "link", link_token=link_token)
    await run(Room, "inc")
    assert await values() == ((6, "", [], 101), 99)

    async def race(handler: str) -> None:
        """Link the client while a background task holds the private room.

        Args:
            handler: The background handler, which gets the room, then waits
                for the link before taking the lock.
        """
        await run(Room, "unlink")
        outcomes.clear()
        fetched.clear()
        linked.clear()
        async with asyncio.timeout(5), mock_base_state_event_processor as processor:
            await processor.enqueue(token, event(Reader, handler))
            await fetched.wait()
            await (
                await processor.enqueue(
                    token, event(Room, "link", link_token=link_token)
                )
            )
            linked.set()

    await race("read_before_link")
    assert outcomes == ["read x=6"]
    assert await values() == ((6, "", [], 101), 101)

    await race("enter_before_link")
    assert outcomes == [
        (
            f"ImmutableStateError: {Room.__name__} was linked to a shared state "
            "after this task got it. Get it again inside `async with self`."
        )
    ]
    assert await values() == ((6, "", [], 102), 102)

    await run(Room, "unlink")
    await run(Room, "inc")
    assert await values() == ((7, "", [], 102), 102)


@pytest.mark.parametrize(
    ("token", "ident"),
    [
        ("lobby", "reflex-shared/lobby"),
        ("room_1", "reflex-shared/room%5F1"),
        ("room%5F1", "reflex-shared/room%255F1"),
        ("a/b c?d=e#f", "reflex-shared/a%2Fb%20c%3Fd%3De%23f"),
        ("ü-é.~", "reflex-shared/%C3%BC-%C3%A9.~"),
        ("\ud800", "reflex-shared/%ED%A0%80"),
        ("r" * 256, "reflex-shared/" + "r" * 256),
        (
            "r" * 257,
            "reflex-shared/"
            + "r" * 256
            + hashlib.sha256(("r" * 257).encode()).hexdigest(),
        ),
    ],
)
def test_shared_state_token(token: str, ident: str):
    """A link token maps to its own state ident, apart from every client token.

    The ident starts with the prefix that no client token may have, percent
    encodes the token, underscores included, and replaces what follows the
    first 256 characters of a longer token with the sha256 of the whole token.

    Args:
        token: The link token.
        ident: The expected state ident.
    """
    assert SharedState.shared_state_token(token) == BaseStateToken(
        ident=ident, cls=SharedState
    )


def test_shared_state_token_rejects_an_empty_token():
    """An empty token names no shared state, since no client can link to it."""
    with pytest.raises(ReflexRuntimeError) as error:
        SharedState.shared_state_token("")
    assert str(error.value) == "A shared state token cannot be empty."
