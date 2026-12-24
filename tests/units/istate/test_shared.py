"""Unit tests for shared state fan-out to other linked clients."""

import asyncio
import dataclasses
import hashlib
import pickle
import uuid
from collections.abc import Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any, cast
from unittest.mock import AsyncMock, Mock, patch

import pytest
import pytest_asyncio
from reflex_base.constants import ROUTER_VARS, RouteVar
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import Event
from reflex_base.event.context import EventContext
from reflex_base.event.processor import BaseStateEventProcessor
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionToken
from reflex_base.utils.exceptions import ReflexRuntimeError

import reflex as rx
from reflex.app import App, EventNamespace
from reflex.istate.data import RouterData, SessionData
from reflex.istate.manager import StateManager
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.token import BaseStateToken
from reflex.istate.shared import (
    DISCONNECT_REAP_TASKS,
    STARTED_REAP_TASKS,
    UPDATE_OTHER_CLIENT_TASKS,
    SharedState,
    SharedStateBaseInternal,
    _do_update_other_tokens,
    _patch_state,
    _reap_disconnected_client,
    _reap_if_disconnected,
    schedule_disconnect_reap,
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


@pytest.fixture
def shared_state_classes(
    monkeypatch: pytest.MonkeyPatch, clean_registration_context: RegistrationContext
) -> RegistrationContext:
    """Let a test define shared state classes of its own.

    Defining one changes metadata of the root state, which is restored.

    Args:
        monkeypatch: Restores the root metadata.
        clean_registration_context: Isolates the classes the test defines.

    Returns:
        The registration context of the test.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )
    return clean_registration_context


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


@pytest.fixture(autouse=True)
def _clear_reap_tasks():
    """Drop the reap bookkeeping left by tests calling the reap without scheduling it."""
    yield
    DISCONNECT_REAP_TASKS.clear()
    STARTED_REAP_TASKS.clear()


def _mock_reap_app(token_manager) -> tuple[Mock, Mock, list[str]]:
    """Create a mock app with one client linked to one shared state.

    Returns:
        The mock app, the mock shared state and the list collecting the
        token idents passed to modify_state.
    """
    modified_tokens: list[str] = []

    shared = Mock(spec=SharedState)
    shared._linked_from = {"gone", "other"}
    shared._on_subscriber_disconnected = AsyncMock()

    @asynccontextmanager
    async def modify_state(token, previous_dirty_vars=None, *, session_token):
        assert session_token is SessionToken.SYSTEM
        modified_tokens.append(token.ident)
        shared_root = Mock()
        shared_root.get_state = AsyncMock(return_value=shared)
        yield shared_root

    root_state = Mock(spec=State)
    root_state._reflex_internal_links = {"state.shared_sub": "room-token"}

    app = Mock()
    app.modify_state = modify_state
    app.event_namespace = Mock()
    app.event_namespace._token_manager = token_manager
    app.state_manager.get_state = AsyncMock(return_value=root_state)
    app._state = Mock()
    app._state.get_class_substate = Mock(return_value=State)
    return app, shared, modified_tokens


@pytest.fixture
def shared_state_defined(
    monkeypatch: pytest.MonkeyPatch, clean_registration_context: RegistrationContext
):
    """Define a shared state, without which no disconnect reap is scheduled.

    Args:
        monkeypatch: Restore root metadata changed by defining a shared state.
        clean_registration_context: Isolate the temporary shared state class.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )

    class ReapRoomState(SharedState):
        pass


async def test_reap_disconnected_client_unsubscribes():
    """A client that stayed disconnected is removed from its linked states."""
    app, shared, modified_tokens = _mock_reap_app(LocalTokenManager())

    await _reap_disconnected_client(app, "gone", grace=0)

    assert modified_tokens == ["reflex-shared/room-token"]
    assert shared._linked_from == {"other"}
    shared._on_subscriber_disconnected.assert_awaited_once_with("gone")


async def test_reap_skips_reconnected_client():
    """A client that reconnected within the grace is left subscribed."""
    manager = LocalTokenManager()
    manager.token_to_socket["gone"] = SocketRecord(
        instance_id=manager.instance_id, sid="sid1"
    )
    app, shared, modified_tokens = _mock_reap_app(manager)

    await _reap_disconnected_client(app, "gone", grace=0)

    assert modified_tokens == []
    assert shared._linked_from == {"gone", "other"}
    shared._on_subscriber_disconnected.assert_not_awaited()


async def test_reap_skips_client_reconnected_before_lock():
    """A client reconnecting while the reap waits for the shared lock stays subscribed."""
    manager = LocalTokenManager()
    app, shared, modified_tokens = _mock_reap_app(manager)
    modify_state = app.modify_state

    @asynccontextmanager
    async def reconnect_then_modify_state(token, *, session_token):
        manager.token_to_socket["gone"] = SocketRecord(
            instance_id=manager.instance_id, sid="sid2"
        )
        async with modify_state(token, session_token=session_token) as shared_root:
            yield shared_root

    app.modify_state = reconnect_then_modify_state

    await _reap_disconnected_client(app, "gone", grace=0)

    assert modified_tokens == ["reflex-shared/room-token"]
    assert shared._linked_from == {"gone", "other"}
    shared._on_subscriber_disconnected.assert_not_awaited()


async def test_reap_skips_unsubscribed_client():
    """A token no longer in the subscriber set does not trigger the hook."""
    app, shared, modified_tokens = _mock_reap_app(LocalTokenManager())

    await _reap_disconnected_client(app, "unknown", grace=0)

    assert modified_tokens == ["reflex-shared/room-token"]
    assert shared._linked_from == {"gone", "other"}
    shared._on_subscriber_disconnected.assert_not_awaited()


@pytest.mark.parametrize("linked_before_grace", [True, False])
async def test_reap_unsubscribes_links_read_before_or_after_grace(
    monkeypatch: pytest.MonkeyPatch, linked_before_grace: bool
):
    """A link only readable before or only after the grace is still reaped.

    Before only: the client's state expired during the grace. After only: an
    event still running at the disconnect linked the client.
    """
    sleep = asyncio.sleep
    app, shared, modified_tokens = _mock_reap_app(LocalTokenManager())
    get_state = app.state_manager.get_state
    linked_root = get_state.return_value
    unlinked_root = Mock(spec=State)
    unlinked_root._reflex_internal_links = {}
    before, after = (
        (linked_root, unlinked_root)
        if linked_before_grace
        else (unlinked_root, linked_root)
    )
    get_state.return_value = before

    async def grace_passes(delay):
        get_state.return_value = after
        await sleep(0)

    monkeypatch.setattr(asyncio, "sleep", grace_passes)

    await _reap_disconnected_client(app, "gone", grace=60)

    assert modified_tokens == ["reflex-shared/room-token"]
    assert shared._linked_from == {"other"}
    shared._on_subscriber_disconnected.assert_awaited_once_with("gone")


@pytest.mark.parametrize("error", [LookupError, ReflexRuntimeError])
async def test_reap_if_disconnected_without_an_app(error: type[Exception]):
    """Without a registration context or a registered app no reap is scheduled.

    Args:
        error: What looking up the registered app raises.
    """
    with patch("reflex_base.registry.RegistrationContext.get", side_effect=error):
        await _reap_if_disconnected("gone")

    assert not DISCONNECT_REAP_TASKS


@pytest.mark.parametrize("grace", ["0", "-1"])
def test_schedule_disconnect_reap_disabled(monkeypatch, grace: str):
    """A grace of 0 or less disables scheduling entirely."""
    monkeypatch.setenv("REFLEX_SHARED_STATE_DISCONNECT_GRACE", grace)
    app, _, _ = _mock_reap_app(LocalTokenManager())

    assert schedule_disconnect_reap(app, "gone") is None
    assert not DISCONNECT_REAP_TASKS


def test_schedule_disconnect_reap_without_shared_states(
    monkeypatch: pytest.MonkeyPatch, clean_registration_context: RegistrationContext
):
    """An app defining no shared state has no links to reap."""
    monkeypatch.setenv("REFLEX_SHARED_STATE_DISCONNECT_GRACE", "60")
    app, _, _ = _mock_reap_app(LocalTokenManager())

    assert schedule_disconnect_reap(app, "gone") is None
    assert not DISCONNECT_REAP_TASKS


@pytest.mark.usefixtures("shared_state_defined")
async def test_schedule_disconnect_reap_restarts_grace(monkeypatch):
    """A new disconnect for the same token cancels the pending reap."""
    monkeypatch.setenv("REFLEX_SHARED_STATE_DISCONNECT_GRACE", "60")
    app, _, modified_tokens = _mock_reap_app(LocalTokenManager())

    first = schedule_disconnect_reap(app, "gone")
    second = schedule_disconnect_reap(app, "gone")
    assert first is not None
    assert second is not None
    with pytest.raises(asyncio.CancelledError):
        await first
    assert {"gone": second} == DISCONNECT_REAP_TASKS

    second.cancel()
    with pytest.raises(asyncio.CancelledError):
        await second
    assert not DISCONNECT_REAP_TASKS
    assert modified_tokens == []


@pytest.mark.usefixtures("shared_state_defined")
async def test_schedule_disconnect_reap_lets_started_cleanup_finish(monkeypatch):
    """A new disconnect restarts the grace without cancelling a started cleanup."""
    monkeypatch.setenv("REFLEX_SHARED_STATE_DISCONNECT_GRACE", "60")
    sleep = asyncio.sleep

    async def skip_grace(delay):
        await sleep(0)

    monkeypatch.setattr(asyncio, "sleep", skip_grace)
    app, shared, _ = _mock_reap_app(LocalTokenManager())
    hook_entered = asyncio.Event()
    release_hook = asyncio.Event()

    async def slow_hook(token):
        hook_entered.set()
        await release_hook.wait()

    shared._on_subscriber_disconnected.side_effect = slow_hook

    first = schedule_disconnect_reap(app, "gone")
    await hook_entered.wait()
    second = schedule_disconnect_reap(app, "gone")
    release_hook.set()
    assert first is not None
    assert second is not None
    await first
    await second
    # Let the done callbacks release the tasks.
    await sleep(0)

    assert shared._linked_from == {"other"}
    shared._on_subscriber_disconnected.assert_awaited_once_with("gone")
    assert not DISCONNECT_REAP_TASKS
    assert not STARTED_REAP_TASKS


@pytest.mark.usefixtures("shared_state_defined")
@pytest.mark.parametrize("blocked_link", [0, 1])
async def test_superseded_reap_leaves_unlink_to_new_grace(
    monkeypatch, blocked_link: int
):
    """A reap waiting for a shared lock unlinks nothing once a newer disconnect restarts the grace."""
    monkeypatch.setenv("REFLEX_SHARED_STATE_DISCONNECT_GRACE", "60")
    sleep = asyncio.sleep
    first_grace, second_grace = asyncio.Event(), asyncio.Event()
    graces = [first_grace, second_grace]

    async def wait_for_grace(delay):
        await graces.pop(0).wait()

    monkeypatch.setattr(asyncio, "sleep", wait_for_grace)
    app, _, _ = _mock_reap_app(LocalTokenManager())
    rooms = [Mock(spec=SharedState) for _ in range(2)]
    for room in rooms:
        room._linked_from = {"gone"}
        room._on_subscriber_disconnected = AsyncMock()
    app.state_manager.get_state.return_value._reflex_internal_links = {
        "state.shared_0": "0",
        "state.shared_1": "1",
    }
    lock_wanted = asyncio.Event()
    release_lock = asyncio.Event()

    @asynccontextmanager
    async def modify_state(token, *, session_token):
        assert session_token is SessionToken.SYSTEM
        index = int(token.ident.removeprefix("reflex-shared/"))
        if index == blocked_link:
            lock_wanted.set()
            await release_lock.wait()
        shared_root = Mock()
        shared_root.get_state = AsyncMock(return_value=rooms[index])
        yield shared_root

    app.modify_state = modify_state

    first_grace.set()
    first = schedule_disconnect_reap(app, "gone")
    await lock_wanted.wait()
    # The client reconnects and drops again while the reap waits for the lock.
    second = schedule_disconnect_reap(app, "gone")
    release_lock.set()
    assert first is not None
    assert second is not None
    await asyncio.wait([first])

    for i, room in enumerate(rooms):
        assert ("gone" in room._linked_from) is (i >= blocked_link)
    rooms[blocked_link]._on_subscriber_disconnected.assert_not_awaited()
    assert {"gone": second} == DISCONNECT_REAP_TASKS

    second_grace.set()
    await second
    # Let the done callbacks release the tasks.
    await sleep(0)

    for room in rooms:
        assert not room._linked_from
        room._on_subscriber_disconnected.assert_awaited_once_with("gone")
    assert not DISCONNECT_REAP_TASKS
    assert not STARTED_REAP_TASKS


async def test_reap_unlinks_from_the_shared_state_of_the_link_token(
    monkeypatch: pytest.MonkeyPatch, clean_registration_context: RegistrationContext
):
    """The reap unlinks a disconnected client from the shared state of its link token.

    The hook's changes reach the clients still linked. An event of the client
    after its reap, such as one of its background tasks, subscribes it again
    and schedules another reap.

    Args:
        monkeypatch: Restore root metadata changed by defining a shared state.
        clean_registration_context: Isolate the temporary shared state class.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )

    class PresenceRoom(rx.SharedState):
        present: int = 0

        async def _on_subscriber_disconnected(self, client_token: str) -> None:
            self.present -= 1

    app = App(_state=State)
    state_manager = app._state_manager = StateManagerMemory()
    app._event_processor = Mock(
        _root_context=EventContext(
            token="", state_manager=state_manager, enqueue_impl=AsyncMock()
        )
    )
    event_namespace = app._event_namespace = EventNamespace("/event", app)
    token_manager = event_namespace._token_manager = LocalTokenManager()
    emit = event_namespace.emit = AsyncMock()
    for token in ("stays", "gone"):
        with app.set_contexts():
            await event_namespace.link_token_to_sid(f"{token}-sid", token)
        async with app.modify_state(
            BaseStateToken(ident=token, cls=PresenceRoom),
            session_token=SessionToken.SYSTEM,
        ) as root_state:
            room = await (await root_state.get_state(PresenceRoom))._link_to("lobby")
            room.present += 1
        await asyncio.gather(*UPDATE_OTHER_CLIENT_TASKS)
    await token_manager.disconnect_token("gone", "gone-sid")
    emit.reset_mock()

    await _reap_disconnected_client(app, "gone", grace=0)
    await asyncio.gather(*UPDATE_OTHER_CLIENT_TASKS)

    assert [call.kwargs["to"] for call in emit.await_args_list] == ["stays-sid"]
    async with state_manager.modify_state(
        PresenceRoom.shared_state_token("lobby")
    ) as shared_root:
        room = await shared_root.get_state(PresenceRoom)
        assert room._linked_from == {"stays"}
        assert room.present == 1

    monkeypatch.setenv("REFLEX_SHARED_STATE_DISCONNECT_GRACE", "60")
    sleep = asyncio.sleep

    async def grace_passes(delay: float) -> None:
        await sleep(0)

    monkeypatch.setattr(asyncio, "sleep", grace_passes)
    with app.set_contexts():
        async with app.modify_state(
            BaseStateToken(ident="gone", cls=PresenceRoom),
            session_token=SessionToken.SYSTEM,
        ) as root_state:
            (await root_state.get_state(PresenceRoom)).present += 1
    await DISCONNECT_REAP_TASKS["gone"]
    await asyncio.gather(*UPDATE_OTHER_CLIENT_TASKS)

    async with state_manager.modify_state(
        PresenceRoom.shared_state_token("lobby")
    ) as shared_root:
        room = await shared_root.get_state(PresenceRoom)
        assert room._linked_from == {"stays"}
        assert room.present == 1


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
    shared_state_classes: RegistrationContext,
    mock_root_event_context: EventContext,
):
    """Cancelling an event waiting on a linked lock frees the ones it took.

    Waiting for a second linked token's lock is where a superseded or
    disconnected event gets cancelled; the first token's lock must not leak,
    or every client linked to that token hangs on it.

    Args:
        shared_state_classes: Isolate the temporary shared state classes.
        mock_root_event_context: Provides the memory state manager.
    """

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


class LinkedPatchChild(LinkedPatchShared):
    """A substate of the linked state, swapped into the client's tree with it."""

    depth: int = 0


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
    counter because it sends all the vars of the linked state and its substates.

    Args:
        full_delta: Whether the patch links the state, sending all its vars.
        counter: The counter the delta sends.
    """
    private_tree, private_state, linked_state = _linked_trees()

    async with _patch_state(private_state, linked_state, full_delta=full_delta):
        if not full_delta:
            linked_state.counter = counter
        delta = await private_tree._get_resolved_delta()

    expected = {
        linked_state.get_full_name(): {
            "client_token" + FIELD_MARKER: "private",
            "counter" + FIELD_MARKER: counter,
        }
    }
    if full_delta:
        expected[LinkedPatchChild.get_full_name()] = {"depth" + FIELD_MARKER: 0}
    assert delta == expected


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
    shared_state_classes: RegistrationContext,
    mock_root_event_context: EventContext,
):
    """Entering a client's state leaves a state fetched from a linked tree alone.

    Linking locks the linked token through the client's event context, so a
    state of that tree looks like one of the client's own to ``get_state``.
    Putting it into the client's tree would copy the client's values over the
    linked token's.

    Args:
        shared_state_classes: Isolate the temporary shared state classes.
        mock_root_event_context: Provides the memory state manager.
    """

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
    shared_state_classes: RegistrationContext,
    mock_root_event_context: EventContext,
):
    """The states the framework gets while it takes or releases a lock are not fetched ones.

    Linking calls ``get_state`` before the lock is recorded as held and after
    it is released. Only a state a handler got outside of the lock is put into
    the tree a later entry locks.

    Args:
        shared_state_classes: Isolate the temporary shared state classes.
        mock_root_event_context: Provides the memory state manager.
    """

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


@dataclasses.dataclass
class LinkedClients:
    """An app with a shared state that has a substate, and what its clients show.

    Attributes:
        app: The app whose state the events modify.
        emit: The mock that receives the updates emitted to the clients.
        room: The shared state, with the vars x and y.
        child: The substate of the shared state, with the var z.
        reader: A private state whose async computed vars read x and z.
        suffix: What follows the name of a client in its token, and the name
            of the room in its link token, to keep the states of a test apart.
        shown: The vars each client has received, by client name and state.
    """

    app: App
    emit: AsyncMock
    room: type[SharedState]
    child: type[SharedState]
    reader: type[State]
    suffix: str = dataclasses.field(default_factory=lambda: f"-{uuid.uuid4()}")
    shown: dict[str, dict[str, dict[str, Any]]] = dataclasses.field(
        default_factory=dict
    )

    async def event(
        self,
        client: str | None,
        cls: type[BaseState],
        handler: Callable[[Any], Awaitable[None] | None],
    ) -> None:
        """Run a handler on a state, then deliver the updates to the clients.

        Args:
            client: The name of the client, or None to modify the shared
                state of the room through its state token.
            cls: The state class the event is for; its tree is what gets loaded.
            handler: Called with the instance of the state class.
        """
        if client is None:
            token = self.room.shared_state_token(f"room{self.suffix}").with_cls(cls)
        else:
            token = BaseStateToken(ident=client + self.suffix, cls=cls)
        async with self.app.modify_state(
            token, session_token=SessionToken.SYSTEM
        ) as root:
            if (result := handler(await root.get_state(cls))) is not None:
                await result
        await asyncio.gather(*UPDATE_OTHER_CLIENT_TASKS)
        for call in self.emit.await_args_list:
            self._show(call.kwargs["to"], call.args[1].delta)
        self.emit.reset_mock()

    async def flush(self, client: str, state: BaseState) -> None:
        """Send the client of a running event its delta, like a handler's yield does.

        Args:
            client: The name of the client.
            state: A state of the tree the event runs on.
        """
        root = state._get_root_state()
        delta = await root._get_resolved_delta()
        root._clean()
        self._show(client, delta)

    def _show(self, client: str, delta: Mapping[str, Mapping[str, Any]]) -> None:
        """Apply a delta to what a client shows.

        Args:
            client: The name of the client, which is also its socket id.
            delta: The delta the client receives.
        """
        shown = self.shown.setdefault(client, {})
        for state_name, state_delta in delta.items():
            shown.setdefault(state_name, {}).update(state_delta)

    def view(self, client: str) -> dict[str, Any]:
        """Get the values a client shows.

        Args:
            client: The name of the client.

        Returns:
            The vars x and z, and the computed vars room_x and child_z that
            read them, as the client last received them.
        """
        shown = self.shown[client]
        return {
            name: shown[cls.get_full_name()][name + FIELD_MARKER]
            for cls, name in (
                (self.room, "x"),
                (self.child, "z"),
                (self.reader, "room_x"),
                (self.reader, "child_z"),
            )
        }

    async def set_values(self, client: str | None, x: int, z: int) -> None:
        """Set x and z in the tree of a client, or in the room.

        Args:
            client: The name of the client, or None for the room.
            x: The value of x.
            z: The value of z.
        """

        async def handler(room: Any) -> None:
            room.x = x
            (await room.get_state(self.child)).z = z

        await self.event(client, self.room, handler)

    async def link(self, client: str) -> None:
        """Link the shared state of a client to the room.

        Args:
            client: The name of the client.
        """

        async def handler(room: Any) -> None:
            await room._link_to(f"room{self.suffix}")

        await self.event(client, self.room, handler)


@pytest_asyncio.fixture
async def linked_clients(
    shared_state_classes: RegistrationContext,
    state_manager: StateManager,
) -> LinkedClients:
    """Create an app with the connected clients a and b, on each state manager.

    Args:
        shared_state_classes: Isolate the temporary state classes.
        state_manager: The state manager of the app.

    Returns:
        The app and what its clients show.
    """

    class Room(rx.SharedState):
        x: int = 0
        y: int = 0

    class RoomChild(Room):
        z: int = 0

    class Reader(State):
        @rx.var
        async def room_x(self) -> int:
            return (await self.get_state(Room)).x

        @rx.var
        async def child_z(self) -> int:
            return (await self.get_state(RoomChild)).z

    app = App(_state=State)
    app._state_manager = state_manager
    app._event_processor = Mock(
        _root_context=EventContext(
            token="", state_manager=state_manager, enqueue_impl=AsyncMock()
        )
    )
    event_namespace = app._event_namespace = EventNamespace("/event", app)
    event_namespace._token_manager = LocalTokenManager()
    emit = event_namespace.emit = AsyncMock()
    clients = LinkedClients(
        app=app, emit=emit, room=Room, child=RoomChild, reader=Reader
    )
    with app.set_contexts():
        for client in ("a", "b"):
            await event_namespace.link_token_to_sid(client, client + clients.suffix)
    return clients


async def test_link_shows_the_substates_of_the_linked_state(
    linked_clients: LinkedClients,
):
    """Linking sends a client the shared values of the state and of its substates.

    Args:
        linked_clients: The app and what its clients show.
    """
    clients = linked_clients
    await clients.set_values("a", x=1, z=2)
    await clients.set_values("b", x=3, z=4)
    assert clients.view("a") == {"x": 1, "z": 2, "room_x": 1, "child_z": 2}
    assert clients.view("b") == {"x": 3, "z": 4, "room_x": 3, "child_z": 4}

    await clients.link("a")
    assert clients.view("a") == {"x": 0, "z": 0, "room_x": 0, "child_z": 0}
    await clients.set_values("a", x=5, z=6)
    assert clients.view("a") == {"x": 5, "z": 6, "room_x": 5, "child_z": 6}
    assert clients.view("b") == {"x": 3, "z": 4, "room_x": 3, "child_z": 4}

    await clients.link("b")
    assert clients.view("b") == {"x": 5, "z": 6, "room_x": 5, "child_z": 6}
    assert clients.view("a") == {"x": 5, "z": 6, "room_x": 5, "child_z": 6}


async def test_linked_substate_change_reaches_the_other_linked_clients(
    linked_clients: LinkedClients,
):
    """A change to a substate of a linked state is sent to every linked client.

    Whether a client makes it in an event on the substate or on the linked
    state, or the server makes it through the state token of the shared state.

    Args:
        linked_clients: The app and what its clients show.
    """
    clients = linked_clients
    await clients.set_values("a", x=1, z=2)
    await clients.set_values("b", x=3, z=4)
    await clients.link("a")
    await clients.link("b")

    def set_z(child: Any) -> None:
        child.z = 7

    await clients.event("a", clients.child, set_z)
    assert clients.view("a") == {"x": 0, "z": 7, "room_x": 0, "child_z": 7}
    assert clients.view("b") == {"x": 0, "z": 7, "room_x": 0, "child_z": 7}

    await clients.set_values("b", x=8, z=9)
    assert clients.view("a") == {"x": 8, "z": 9, "room_x": 8, "child_z": 9}
    assert clients.view("b") == {"x": 8, "z": 9, "room_x": 8, "child_z": 9}

    def add_to_z(child: Any) -> None:
        child.z += 1

    await clients.event(None, clients.child, add_to_z)
    assert clients.view("a") == {"x": 8, "z": 10, "room_x": 8, "child_z": 10}
    assert clients.view("b") == {"x": 8, "z": 10, "room_x": 8, "child_z": 10}


async def test_changes_before_a_flush_reach_the_other_linked_clients(
    linked_clients: LinkedClients,
):
    """What an event changed before it sent a delta still reaches the other clients.

    A handler that yields sends its client a delta and goes on. The other
    linked clients are updated once, after the event, with all its changes.

    Args:
        linked_clients: The app and what its clients show.
    """
    clients = linked_clients
    await clients.link("a")
    await clients.link("b")
    room_name = clients.room.get_full_name()
    x, y = "x" + FIELD_MARKER, "y" + FIELD_MARKER
    assert clients.shown["b"][room_name] == {x: 0, y: 0}

    async def set_x_flush_set_y(room: Any) -> None:
        room.x = 5
        await clients.flush("a", room)
        assert clients.shown["a"][room_name] == {x: 5, y: 0}
        room.y = 6

    await clients.event("a", clients.room, set_x_flush_set_y)
    assert clients.shown["a"][room_name] == {x: 5, y: 6}
    assert clients.shown["b"][room_name] == {x: 5, y: 6}


async def test_event_that_changes_nothing_updates_no_other_client(
    linked_clients: LinkedClients, monkeypatch: pytest.MonkeyPatch
):
    """An event that leaves the linked states as they were starts no update of the others.

    Whether it loads the linked state or not. A change after it is still
    sent, with only the vars it changed.

    Args:
        linked_clients: The app and what its clients show.
        monkeypatch: Records the updates of the other linked clients.
    """
    clients = linked_clients
    await clients.link("a")
    await clients.link("b")
    updates: list[tuple[set[str], dict[str, set[str]]]] = []

    def record_update(
        affected_tokens: set[str],
        previous_dirty_vars: dict[str, set[str]],
        state_type: type[BaseState],
    ) -> list[asyncio.Task]:
        updates.append((affected_tokens, previous_dirty_vars))
        return _do_update_other_tokens(affected_tokens, previous_dirty_vars, state_type)

    monkeypatch.setattr("reflex.istate.shared._do_update_other_tokens", record_update)

    def change_nothing(state: Any) -> None:
        pass

    await clients.event("a", clients.room, change_nothing)
    await clients.event("a", clients.child, change_nothing)
    await clients.event("a", clients.reader, change_nothing)
    await clients.event(None, clients.room, change_nothing)
    assert updates == []
    assert clients.emit.await_count == 0

    def set_z(child: Any) -> None:
        child.z = 7

    await clients.event("a", clients.child, set_z)
    assert updates == [({"b" + clients.suffix}, {clients.child.get_full_name(): {"z"}})]
    assert clients.view("b") == {"x": 0, "z": 7, "room_x": 0, "child_z": 7}


async def test_get_state_returns_the_substate_of_the_linked_state(
    linked_clients: LinkedClients,
):
    """A state that is not loaded with the linked state still gets its shared substate.

    An event on a private state loads neither the linked state nor its
    substate where states are loaded on demand. Getting the substate then
    returns the one of the linked state, not the private one of the client.

    Args:
        linked_clients: The app and what its clients show.
    """
    clients = linked_clients
    await clients.set_values("a", x=1, z=2)
    await clients.set_values("b", x=3, z=4)
    await clients.link("a")
    await clients.link("b")
    seen: list[int] = []

    async def add_to_z(state: Any) -> None:
        child = await state.get_state(clients.child)
        seen.append(child.z)
        child.z += 5

    await clients.event("a", clients.reader, add_to_z)
    await clients.event("b", clients.reader, add_to_z)
    await clients.event(None, clients.room, add_to_z)
    assert seen == [0, 5, 10]


async def test_unlink_shows_the_private_state(linked_clients: LinkedClients):
    """The delta of the event that unlinks a state carries the client's private values.

    Of the state, of its substates and of the async computed vars reading
    them, before the rehydrate the unlink asks for. The clients are apart
    from then on.

    Args:
        linked_clients: The app and what its clients show.
    """
    clients = linked_clients
    await clients.set_values("a", x=1, z=2)
    await clients.set_values("b", x=3, z=4)
    await clients.set_values(None, x=5, z=6)
    await clients.link("a")
    await clients.link("b")
    rehydrate: list[list[str]] = []

    async def unlink(room: Any) -> None:
        rehydrate.append([
            event.name if isinstance(event, Event) else event.handler.fn.__qualname__
            for event in await room._unlink()
        ])

    await clients.event("b", clients.room, unlink)
    assert rehydrate == [
        [f"{State.get_full_name()}.hydrate", "OnLoadInternalState.set_is_hydrated"]
    ]
    assert clients.view("b") == {"x": 3, "z": 4, "room_x": 3, "child_z": 4}

    await clients.set_values("a", x=15, z=16)
    assert clients.view("a") == {"x": 15, "z": 16, "room_x": 15, "child_z": 16}
    assert clients.view("b") == {"x": 3, "z": 4, "room_x": 3, "child_z": 4}
    await clients.set_values("b", x=13, z=14)
    assert clients.view("b") == {"x": 13, "z": 14, "room_x": 13, "child_z": 14}
    assert clients.view("a") == {"x": 15, "z": 16, "room_x": 15, "child_z": 16}

    await clients.link("b")
    assert clients.view("b") == {"x": 15, "z": 16, "room_x": 15, "child_z": 16}
    await clients.event("b", clients.room, unlink)
    assert clients.view("b") == {"x": 13, "z": 14, "room_x": 13, "child_z": 14}


async def test_changes_of_the_event_that_unlinks_reach_the_other_linked_clients(
    linked_clients: LinkedClients,
):
    """What a handler writes to the linked state around its unlink is still shared.

    Before the unlink, like a client taking itself off a list as it leaves,
    and after it, through the linked instance the handler still holds.

    Args:
        linked_clients: The app and what its clients show.
    """
    clients = linked_clients
    await clients.set_values("a", x=1, z=2)
    await clients.set_values("b", x=3, z=4)
    await clients.link("a")
    await clients.link("b")

    async def change_unlink_change(room: Any) -> None:
        room.x = 5
        (await room.get_state(clients.child)).z = 6
        await room._unlink()
        room.y = 7

    await clients.event("a", clients.room, change_unlink_change)
    assert clients.view("a") == {"x": 1, "z": 2, "room_x": 1, "child_z": 2}
    assert clients.view("b") == {"x": 5, "z": 6, "room_x": 5, "child_z": 6}
    y = "y" + FIELD_MARKER
    assert clients.shown["a"][clients.room.get_full_name()][y] == 0
    assert clients.shown["b"][clients.room.get_full_name()][y] == 7

    await clients.set_values("b", x=8, z=9)
    assert clients.view("b") == {"x": 8, "z": 9, "room_x": 8, "child_z": 9}
    assert clients.view("a") == {"x": 1, "z": 2, "room_x": 1, "child_z": 2}


async def test_unlink_needs_the_state_patched_in_for_an_event(
    shared_state_classes: RegistrationContext,
):
    """Unlinking outside of an event raises, and leaves the state linked.

    The client's own state is only known while the linked state has its place.

    Args:
        shared_state_classes: Isolate the temporary shared state class.
    """

    class Lobby(rx.SharedState):
        value: int = 0

    root_state = cast(State, State.get_root_state()(_reflex_internal_init=True))
    lobby = cast(Lobby, root_state.get_substate(Lobby.get_full_name().split(".")))

    with pytest.raises(ReflexRuntimeError) as error:
        await lobby._unlink()
    assert str(error.value) == (
        f"State {Lobby.get_full_name()} is not linked and cannot be unlinked."
    )
    root_state._reflex_internal_links = {Lobby.get_full_name(): "lobby"}
    with pytest.raises(ReflexRuntimeError) as error:
        await lobby._unlink()
    assert str(error.value) == (
        "Cannot unlink shared state outside of _modify_linked_states context."
    )
    assert root_state._reflex_internal_links == {Lobby.get_full_name(): "lobby"}


@dataclasses.dataclass
class _LinkedRoom:
    """A client with a shared room, a substate of it, and background readers."""

    room: type[SharedState]
    child: type[SharedState]
    reader: type[BaseState]
    link_token: str
    # What the background handlers got outside `async with self`.
    outcomes: list[str]
    # Set by a background handler once it got its state before the link.
    fetched: asyncio.Event
    # Set once the client is linked, for the handler to go on.
    linked: asyncio.Event
    event: Callable[..., Event]
    run: Callable[..., Awaitable[None]]
    values: Callable[[], Awaitable[tuple[tuple[int, str, int, int, int], int]]]


@pytest.fixture
def linked_room(
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    state_manager: StateManager,
    mock_base_state_event_processor: BaseStateEventProcessor,
    token: str,
) -> _LinkedRoom:
    """Define a shared room with a substate, and a state reading them in the background.

    Args:
        monkeypatch: Restore root metadata changed by defining shared states.
        clean_registration_context: Isolate the temporary shared state classes.
        state_manager: The state manager under test, set before the processor
            copies the context holding it.
        mock_base_state_event_processor: Processes the client's events.
        token: The client token.

    Returns:
        The room, its substate and reader classes, and helpers to drive them.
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

    class RoomChild(Room):
        z: int = 0

        @rx.event
        def set_z(self, value: int):
            """Set z.

            Args:
                value: The new z.
            """
            self.z = value

    def get(cls_name: str) -> type[Room]:
        """Get the room or its substate by class name.

        Args:
            cls_name: The class name.

        Returns:
            The class.
        """
        return {"Room": Room, "RoomChild": RoomChild}[cls_name]

    def value(state: Room) -> int:
        """Get x of a room, or z of its substate.

        Args:
            state: The instance.

        Returns:
            The value its class adds.
        """
        return state.z if isinstance(state, RoomChild) else state.x

    class Reader(State):
        read_inside: int = -1

        @rx.var
        async def room_x(self) -> int:
            """Get x of the room, resolved in the delta of the link event.

            Returns:
                The x of the room in this client's tree.
            """
            return (await self.get_state(Room)).x

        @rx.event(background=True)
        async def read(self, cls_name: str):
            """Get a state outside of the lock, then inside it and enter it.

            Args:
                cls_name: The class to get.
            """
            cls = get(cls_name)
            try:
                state = await self.get_state(cls)
            except Exception as err:
                outcomes.append(f"{type(err).__name__}: {err}")
            else:
                outcomes.append(f"read {value(state)}")
            async with self:
                state = await self.get_state(cls)
                self.read_inside = value(state)
            async with state:
                if isinstance(state, RoomChild):
                    state.z += 1
                else:
                    state.x += 1

        @rx.event(background=True)
        async def read_before_link(self, cls_name: str):
            """Get a state outside of the lock, then inside it once linked.

            Args:
                cls_name: The class to get.
            """
            cls = get(cls_name)
            outcomes.append(f"read {value(await self.get_state(cls))}")
            fetched.set()
            await linked.wait()
            async with self:
                self.read_inside = value(await self.get_state(cls))

        @rx.event(background=True)
        async def enter_before_link(self, cls_name: str):
            """Get a state outside of the lock, then enter it once linked.

            Args:
                cls_name: The class to get.
            """
            cls = get(cls_name)
            state = await self.get_state(cls)
            fetched.set()
            await linked.wait()
            try:
                async with state:
                    state.x = -1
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

    async def values() -> tuple[tuple[int, str, int, int, int], int]:
        """Get the client's private room, the shared room and the background read.

        Returns:
            The private x, _linked_to and z, the shared x and z, and the value
            the background task read inside `async with self`.
        """
        states = []
        for state_token, state_cls in (
            (BaseStateToken(ident=token, cls=RoomChild), RoomChild),
            (RoomChild.shared_state_token(link_token), RoomChild),
            (BaseStateToken(ident=token, cls=Reader), Reader),
        ):
            # Under the lock: with opportunistic locking, only the manager
            # leasing the lock holds the latest values.
            async with state_manager.modify_state(state_token) as tree:
                states.append(await tree.get_state(state_cls))
        private, shared, reader = states
        assert isinstance(private, RoomChild)
        assert isinstance(shared, RoomChild)
        assert isinstance(reader, Reader)
        private_room, shared_room = private.parent_state, shared.parent_state
        assert isinstance(private_room, Room)
        assert isinstance(shared_room, Room)
        return (
            private_room.x,
            private_room._linked_to,
            private.z,
            shared_room.x,
            shared.z,
        ), reader.read_inside

    return _LinkedRoom(
        room=Room,
        child=RoomChild,
        reader=Reader,
        link_token=link_token,
        outcomes=outcomes,
        fetched=fetched,
        linked=linked,
        event=event,
        run=run,
        values=values,
    )


@pytest.mark.asyncio
async def test_background_get_state_of_a_linked_state_needs_the_lock(
    linked_room: _LinkedRoom,
):
    """A background task gets a linked state, or a substate of one, only inside `async with self`.

    Outside the lock the client's tree holds its private copy of a linked
    state, not the linked one. Getting it there must fail the same way with
    every state manager, and must leave the private copy intact for the client
    to unlink to. The linked state the task got inside the lock can be entered
    on its own, and an async computed var gets the linked state while the link
    event locks it.

    Args:
        linked_room: The client with a shared room.
    """
    case = linked_room
    room, child, reader = case.room, case.child, case.reader
    await case.run(room, "set_x", value=5)
    await case.run(child, "set_z", value=7)
    await case.run(room, "link", link_token=case.link_token)
    await case.run(room, "set_x", value=99)
    await case.run(child, "set_z", value=70)
    await case.run(reader, "read", cls_name="Room")
    await case.run(reader, "read", cls_name="RoomChild")

    assert case.outcomes == [
        (
            f"ImmutableStateError: {cls.__name__} is linked to a shared state, "
            "which a background task can only get inside `async with self`."
        )
        for cls in (room, child)
    ]
    assert await case.values() == ((5, "", 7, 100, 71), 70)

    await case.run(room, "unlink")
    await case.run(room, "inc")
    assert await case.values() == ((6, "", 7, 100, 71), 70)

    await case.run(room, "link", link_token=case.link_token)
    await case.run(room, "inc")
    assert await case.values() == ((6, "", 7, 101, 71), 70)


@pytest.mark.asyncio
@pytest.mark.parametrize("cls_name", ["Room", "RoomChild"])
async def test_background_task_keeps_a_state_got_before_the_link_private(
    linked_room: _LinkedRoom,
    mock_base_state_event_processor: BaseStateEventProcessor,
    token: str,
    cls_name: str,
):
    """A state a background task got before the client linked it stays the private copy.

    Getting it again inside `async with self` gets the linked state, and
    entering the private copy raises rather than overwrite the linked state.

    Args:
        linked_room: The client with a shared room.
        mock_base_state_event_processor: Processes the client's events.
        token: The client token.
        cls_name: The room, or its substate.
    """
    case = linked_room
    room = case.room
    cls = room if cls_name == "Room" else case.child
    await case.run(room, "set_x", value=6)
    await case.run(case.child, "set_z", value=7)
    await case.run(room, "link", link_token=case.link_token)
    await case.run(room, "set_x", value=101)
    await case.run(case.child, "set_z", value=70)

    async def race(handler: str) -> None:
        """Link the client while a background task holds its private copy.

        Args:
            handler: The background handler, which gets the state, then waits
                for the link before taking the lock.
        """
        await case.run(room, "unlink")
        case.outcomes.clear()
        case.fetched.clear()
        case.linked.clear()
        async with asyncio.timeout(5), mock_base_state_event_processor as processor:
            await processor.enqueue(
                token, case.event(case.reader, handler, cls_name=cls_name)
            )
            await case.fetched.wait()
            await (
                await processor.enqueue(
                    token, case.event(room, "link", link_token=case.link_token)
                )
            )
            case.linked.set()

    await race("read_before_link")
    assert case.outcomes == ["read 6" if cls_name == "Room" else "read 7"]
    assert await case.values() == (
        (6, "", 7, 101, 70),
        101 if cls_name == "Room" else 70,
    )

    await race("enter_before_link")
    assert case.outcomes == [
        (
            f"ImmutableStateError: {cls.__name__} was linked to a shared state "
            "after this task got it. Get it again inside `async with self`."
        )
    ]
    assert await case.values() == ((6, "", 7, 102, 70), 102)

    await case.run(room, "unlink")
    await case.run(room, "inc")
    assert await case.values() == ((7, "", 7, 102, 70), 102)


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


@pytest.mark.asyncio
async def test_link_to_substate_of_linked_ancestor_raises(
    shared_state_classes: RegistrationContext,
    state_manager: StateManager,
    mock_base_state_event_processor: BaseStateEventProcessor,
    token: str,
):
    """Linking a substate of an already linked shared state raises ReflexRuntimeError.

    Args:
        shared_state_classes: Isolate the temporary shared state classes.
        state_manager: The state manager under test.
        mock_base_state_event_processor: Processes the client's events.
        token: The client token.
    """
    outcomes: list[str] = []

    class Room(rx.SharedState):
        x: int = 0

        @rx.event
        async def link(self, link_token: str):
            """Link the room.

            Args:
                link_token: The token to link to.
            """
            await self._link_to(link_token)

        @rx.event
        async def unlink(self):
            """Unlink the room."""
            await self._unlink()

        @rx.event
        async def try_link(self, link_token: str):
            """Attempt to link the room and record the outcome.

            Args:
                link_token: The token to link to.
            """
            try:
                await self._link_to(link_token)
            except ReflexRuntimeError as err:
                outcomes.append(str(err))
            else:
                outcomes.append("ok")

        @rx.event
        async def link_child_via_get_state(self, link_token: str):
            """Fetch the substate via get_state and attempt to link it.

            Args:
                link_token: The token to link to.
            """
            child = await self.get_state(RoomChild)
            try:
                await child._link_to(link_token)
            except ReflexRuntimeError as err:
                outcomes.append(str(err))
            else:
                outcomes.append("ok")

    class RoomChild(Room):
        z: int = 0

        @rx.event
        async def link(self, link_token: str):
            """Link the child state.

            Args:
                link_token: The token to link to.
            """
            try:
                await self._link_to(link_token)
            except ReflexRuntimeError as err:
                outcomes.append(str(err))
            else:
                outcomes.append("ok")

        @rx.event
        async def unlink(self):
            """Unlink the child state."""
            await self._unlink()

    def make_event(state_cls: type[BaseState], handler: str, **payload: Any) -> Event:
        """Build a client event targeting a state handler.

        Args:
            state_cls: The state class owning the handler.
            handler: The event handler name.
            **payload: Keyword arguments forwarded in the event payload.

        Returns:
            An Event addressed to the current test client token.
        """
        return Event(
            name=f"{state_cls.get_full_name()}.{handler}",
            payload=payload,
            router_data={RouteVar.CLIENT_TOKEN: token, RouteVar.PATH: "/"},
        )

    async def run_event(
        state_cls: type[BaseState], handler: str, **payload: Any
    ) -> None:
        """Enqueue and process a single event for the test client.

        Args:
            state_cls: The state class owning the handler.
            handler: The event handler name.
            **payload: Keyword arguments forwarded in the event payload.
        """
        async with mock_base_state_event_processor as processor:
            await processor.enqueue(token, make_event(state_cls, handler, **payload))

    room_token = f"room-{token}"
    other_token = f"other-{token}"
    relink_token = f"relink-{token}"
    expected_error = (
        f"Cannot link {RoomChild.__name__} because its ancestor "
        f"{Room.__name__} is already linked."
    )

    await run_event(Room, "link", link_token=room_token)
    await run_event(Room, "link_child_via_get_state", link_token=other_token)
    await run_event(RoomChild, "link", link_token=other_token)

    assert outcomes == [expected_error, expected_error]

    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as root:
        assert isinstance(root, State)
        assert root._reflex_internal_links == {Room.get_full_name(): room_token}

    # Relinking the linked ancestor itself still succeeds.
    await run_event(Room, "link", link_token=relink_token)
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as root:
        assert isinstance(root, State)
        assert root._reflex_internal_links == {Room.get_full_name(): relink_token}

    # Linking the substate succeeds once the ancestor is unlinked.
    await run_event(Room, "unlink")
    await run_event(RoomChild, "link", link_token=other_token)
    assert outcomes == [expected_error, expected_error, "ok"]
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as root:
        assert isinstance(root, State)
        assert root._reflex_internal_links == {RoomChild.get_full_name(): other_token}

    # Linking the ancestor fails while its substate is linked, and succeeds once unlinked.
    expected_substate_error = (
        f"Cannot link {Room.__name__} because its substate "
        f"{RoomChild.__name__} is already linked."
    )
    await run_event(Room, "try_link", link_token=room_token)
    assert outcomes == [expected_error, expected_error, "ok", expected_substate_error]
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as root:
        assert isinstance(root, State)
        assert root._reflex_internal_links == {RoomChild.get_full_name(): other_token}

    await run_event(RoomChild, "unlink")
    await run_event(Room, "try_link", link_token=room_token)
    assert outcomes == [
        expected_error,
        expected_error,
        "ok",
        expected_substate_error,
        "ok",
    ]
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as root:
        assert isinstance(root, State)
        assert root._reflex_internal_links == {Room.get_full_name(): room_token}


@pytest.mark.asyncio
async def test_linked_leaf_does_not_scan_other_links(
    shared_state_classes: RegistrationContext,
):
    """A leaf can check its ancestors without visiting unrelated links.

    Args:
        shared_state_classes: Isolate the temporary shared state classes.
    """

    class Leaf(rx.SharedState):
        count: int = 0

    class Links(dict[str, str]):
        def __iter__(self):
            """Fail if linking a leaf tries to enumerate the link table.

            Raises:
                AssertionError: Whenever the link table is iterated.
            """
            msg = "A leaf has no descendants to check"
            raise AssertionError(msg)

    root = cast(State, State.get_root_state()(_reflex_internal_init=True))
    leaf = cast(Leaf, root.get_substate(Leaf.get_full_name().split(".")))
    leaf._linked_to = "room"
    root._reflex_internal_links = Links({Leaf.get_full_name(): "room"})
    assert await leaf._link_to("room") is leaf
