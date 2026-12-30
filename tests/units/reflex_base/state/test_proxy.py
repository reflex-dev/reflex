"""Tests for reflex_base.state.proxy."""

import asyncio
import dataclasses
import gc
import pickle
import subprocess
import sys
import weakref
from asyncio import CancelledError
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Callable, Iterator, Mapping
from contextlib import asynccontextmanager, suppress
from operator import attrgetter, itemgetter
from types import MappingProxyType
from typing import Any, ClassVar, TypeVar, assert_type

import pytest
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event.context import EventContext
from reflex_base.event.processor import BaseStateEventProcessor
from reflex_base.state.proxy import (
    MutableProxy,
    _proxy_class,
    _ProxyItemsView,
    _ProxyValuesView,
)
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import ImmutableStateError
from reflex_base.utils.types import is_mutable_type

import reflex as rx
from reflex.istate.data import HeaderData, PageData, RouterData
from reflex.istate.manager import StateManager
from reflex.state import BaseState

T_STATE = TypeVar("T_STATE", bound=BaseState)


def _detached_state(state: T_STATE, ctx: EventContext) -> T_STATE:
    """Bind a state's root to an event context without holding its lock.

    Simulates the state instance a background task receives: the event that
    loaded it already released the lock, so the state stays read-only until
    something enters it with `async with`.

    Args:
        state: The state instance to bind.
        ctx: The event context to bind the state's root to.

    Returns:
        The same state instance, for chaining.
    """
    state._get_root_state()._event_context = ctx
    return state


def test_proxy_does_not_import_sqlalchemy() -> None:
    """State mutation tracking must not load an unused database integration."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from reflex_base.state.proxy import is_mutable_type

assert is_mutable_type(list)
assert not is_mutable_type(str)
assert "sqlalchemy" not in sys.modules
""",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("models_first", [False, True])
def test_mutable_models_with_either_import_order(models_first: bool) -> None:
    """Model classification works before or after importing state tracking."""
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("sqlmodel")
    script = """
from pydantic import BaseModel
from pydantic.v1 import BaseModel as LegacyPydanticBase
from sqlalchemy.orm import DeclarativeBase, DeclarativeBaseNoMeta, declarative_base
from sqlmodel import SQLModel
"""
    proxy_import = "from reflex_base.state import proxy\n"
    script = script + proxy_import if models_first else proxy_import + script
    script += """
class DatabaseBase(DeclarativeBase):
    pass

class PydanticModel(BaseModel):
    value: int = 1

class SQLModelSubclass(SQLModel):
    value: int = 1

for cls in (DeclarativeBase, DatabaseBase, BaseModel, PydanticModel, SQLModel, SQLModelSubclass):
    assert proxy.is_mutable_type(cls), cls
    assert proxy.is_mutable_type(cls), cls  # Exercise the cached result too.

for cls in (LegacyPydanticBase, DeclarativeBaseNoMeta, declarative_base()):
    assert not proxy.is_mutable_type(cls), cls

Impostor = type("DeclarativeBase", (), {"__module__": "sqlalchemy.orm.decl_api"})
assert not proxy.is_mutable_type(Impostor)
assert proxy.MUTABLE_TYPES == (list, dict, set, DeclarativeBase, BaseModel)
assert "MUTABLE_TYPES" not in dir(proxy)
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("type_", "expected"),
    [
        (list, True),
        (dict, True),
        (set, True),
        (type("ListSubclass", (list,), {}), True),
        (type("DictSubclass", (dict,), {}), True),
        (type("SetSubclass", (set,), {}), True),
        (dataclasses.make_dataclass("Data", []), True),
        (dataclasses.make_dataclass("FrozenData", [], frozen=True), True),
        (rx.Var, False),
        (int, False),
        (str, False),
        (tuple, False),
        (frozenset, False),
        (object, False),
    ],
)
def test_is_mutable_type(type_: type, expected: bool) -> None:
    """Keep the existing container, dataclass, and Var classification rules."""
    assert is_mutable_type(type_) is expected


@dataclasses.dataclass
class Item:
    """Simple picklable object for testing."""

    id: int


class ProxyTestState(rx.State):
    """Test state with a list field."""

    items: list[Item] = []


def test_mutable_proxy_pickle_preserves_object_identity():
    """Test that same object referenced directly and via proxy maintains identity."""
    state = ProxyTestState()
    obj = Item(1)

    data = {
        "direct": [obj],
        "proxied": [MutableProxy(obj, state, "items")],
    }

    unpickled = pickle.loads(pickle.dumps(data))

    assert unpickled["direct"][0].id == 1
    assert unpickled["proxied"][0].id == 1
    assert unpickled["direct"][0] is unpickled["proxied"][0]


@pytest.mark.asyncio
async def test_state_context_recovery(
    attached_mock_event_context: EventContext, monkeypatch: pytest.MonkeyPatch
):
    """Ensure that `async with self` can be re-entered after a lock issue."""
    state = _detached_state(ProxyTestState(), attached_mock_event_context)

    with monkeypatch.context() as m:

        @asynccontextmanager
        async def mock_modify_state_context(*args, **kwargs):
            msg = "Simulated lock issue"
            raise CancelledError(msg)
            yield

        m.setattr(
            attached_mock_event_context.state_manager,
            "modify_state",
            mock_modify_state_context,
        )

        with pytest.raises(CancelledError, match="Simulated lock issue"):
            async with state:
                pass

    # After the exception, we should be able to enter the context again without issues
    async with state:
        pass


@pytest.mark.asyncio
async def test_state_releases_lock_when_rehydrate_fails(
    attached_mock_event_context: EventContext, monkeypatch: pytest.MonkeyPatch
):
    """A failed rehydrate of an expired tree must release the state lock."""
    state = _detached_state(ProxyTestState(), attached_mock_event_context)

    async def failing_rehydrate(root_state: BaseState):  # noqa: RUF029
        msg = "Simulated rehydrate failure"
        raise RuntimeError(msg)

    monkeypatch.setattr(
        BaseStateEventProcessor, "_rehydrate_snapshot", failing_rehydrate
    )
    with pytest.raises(RuntimeError, match="Simulated rehydrate failure"):
        async with state:
            pass

    state_token = BaseStateToken(
        ident=attached_mock_event_context.token, cls=ProxyTestState
    )
    async with asyncio.timeout(1):
        async with attached_mock_event_context.state_manager.modify_state(state_token):
            pass


class ProxyLinkedTestState(rx.State):
    """A state reached from another state through `get_state`."""


@pytest.mark.asyncio
@pytest.mark.parametrize("cancelled", [False, True])
async def test_linked_state_releases_lock_when_entering_fails(
    attached_mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
    cancelled: bool,
):
    """A state from `get_state` that fails to enter must release the lock it took.

    Args:
        attached_mock_event_context: The attached mock event context.
        monkeypatch: The pytest monkeypatch fixture.
        cancelled: Whether entering is cancelled rather than raising.
    """
    root = _detached_state(ProxyTestState(), attached_mock_event_context)
    async with root:
        linked = await root.get_state(ProxyLinkedTestState)

    entering = asyncio.Event()

    async def failing_get_state(self: BaseState, state_cls: type[BaseState]):
        """Fail to load the linked state, after its lock was taken.

        Args:
            self: The root of the locked tree.
            state_cls: The linked state class.

        Raises:
            RuntimeError: Always, unless cancelled first.
        """
        entering.set()
        if cancelled:
            await asyncio.Event().wait()
        msg = "Simulated get_state failure"
        raise RuntimeError(msg)

    async def enter_linked():
        """Enter the linked state as a background task would."""
        async with linked:
            pass

    with monkeypatch.context() as m:
        m.setattr(BaseState, "get_state", failing_get_state)
        task = asyncio.create_task(enter_linked())
        try:
            async with asyncio.timeout(1):
                await entering.wait()
                if cancelled:
                    task.cancel()
                    with pytest.raises(CancelledError):
                        await task
                else:
                    with pytest.raises(
                        RuntimeError, match="Simulated get_state failure"
                    ):
                        await task
        finally:
            task.cancel()
            with suppress(Exception, CancelledError):
                await task

    state_token = BaseStateToken(
        ident=attached_mock_event_context.token, cls=ProxyTestState
    )
    async with asyncio.timeout(1):
        async with attached_mock_event_context.state_manager.modify_state(state_token):
            pass
    async with asyncio.timeout(1), root:
        pass


class FetchedBeforeEnteringState(rx.State):
    """A state a task gets with `get_state` before it takes the lock."""

    value: int = 5
    items: list[int] = [1]


@pytest.mark.asyncio
async def test_state_fetched_before_entering_is_written_through_the_entered_tree(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A state from `get_state` outside the lock is writable once the task enters.

    Entering reloads the tree with a manager like redis, so the fetched state
    takes its place in the reloaded tree along with the entered one: its
    writes are saved, on values as fresh as the entered state's.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context
    state_token = BaseStateToken(ident=token, cls=ProxyTestState)
    fetched_token = BaseStateToken(ident=token, cls=FetchedBeforeEnteringState)
    async with ctx.modify_state(state_token) as root:
        # A state missing from the tree is loaded for the client it routes to.
        root.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        state = await root.get_state(ProxyTestState)

    fetched = await state.get_state(FetchedBeforeEnteringState)
    assert fetched.value == 5
    with pytest.raises(ImmutableStateError):
        fetched.value = 0
    async with state:
        fetched.value += 1
        fetched.items.append(2)
    with pytest.raises(ImmutableStateError):
        fetched.value = 0
    assert fetched.value == 6

    # Another event changes the state while this task holds no lock.
    async with ctx.fork().modify_state(fetched_token) as root:
        (await root.get_state(FetchedBeforeEnteringState)).value = 10
    async with state:
        fetched.value += 1
    assert fetched.value == 11

    async with ctx.modify_state(fetched_token) as root:
        saved = await root.get_state(FetchedBeforeEnteringState)
        assert saved.value == 11
        assert saved.items == [1, 2]


@pytest.mark.asyncio
async def test_state_fetched_again_each_round_keeps_every_write(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """Fetching a state again before each entry does not lose the writes made to it.

    Each fetch returns a new instance once the tree was reloaded. Only the
    latest one stands for its state in the entered tree: an earlier instance
    that is still alive must not hand its stale values back on exit.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context
    state_token = BaseStateToken(ident=token, cls=ProxyTestState)
    async with ctx.modify_state(state_token) as root:
        root.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        state = await root.get_state(ProxyTestState)

    # Kept alive, as a reference cycle keeps an instance until it is collected.
    earlier = []
    for expected in (6, 7, 8):
        fetched = await state.get_state(FetchedBeforeEnteringState)
        earlier.append(fetched)
        async with state:
            fetched.value += 1
        assert fetched.value == expected

    async with ctx.modify_state(
        BaseStateToken(ident=token, cls=FetchedBeforeEnteringState)
    ) as root:
        assert (await root.get_state(FetchedBeforeEnteringState)).value == 8


@pytest.mark.asyncio
async def test_state_fetched_from_another_load_follows_the_entered_state(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A fetched state goes into the entered tree whichever load it came from.

    Tasks of one process can share state instances, and entering a state
    relinks the instances it puts into the locked tree. A fetched state is
    therefore not always linked to the tree the entered state is linked to.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context
    state_token = BaseStateToken(ident=token, cls=ProxyTestState)
    async with ctx.modify_state(state_token) as root:
        root.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        state = await root.get_state(ProxyTestState)
    async with ctx.modify_state(state_token) as root:
        from_another_load = await root.get_state(ProxyTestState)

    fetched = await from_another_load.get_state(FetchedBeforeEnteringState)
    async with state:
        fetched.value += 1

    async with ctx.modify_state(
        BaseStateToken(ident=token, cls=FetchedBeforeEnteringState)
    ) as root:
        assert (await root.get_state(FetchedBeforeEnteringState)).value == 6


@pytest.mark.asyncio
async def test_state_fetched_from_a_tree_loaded_by_get_state_follows_it(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A state fetched from a tree `rx.get_state` loaded goes into the entered tree.

    `rx.get_state` loads a tree without its lock, so no lock was ever taken on
    that tree instance.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context.fork(token=token)
    with ctx:
        async with ctx.modify_state(
            BaseStateToken(ident=token, cls=ProxyTestState)
        ) as root:
            root.router = RouterData.from_router_data({
                "query": {},
                "token": token,
                "sid": "test_sid",
            })

        state = await rx.get_state(token, ProxyTestState)
        fetched = await state.get_state(FetchedBeforeEnteringState)
        async with state:
            fetched.value += 1

        async with ctx.modify_state(
            BaseStateToken(ident=token, cls=FetchedBeforeEnteringState)
        ) as root:
            assert (await root.get_state(FetchedBeforeEnteringState)).value == 6


@pytest.mark.asyncio
async def test_state_fetched_for_another_token_while_a_lock_is_held(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A handler that holds its lock can fetch the states of another client to enter later.

    The handler's task holds a lock through its own context, not through the
    one the other client's states enter under.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context.fork(token=token)
    other_token = f"{token}-other"
    other_ctx = ctx.fork(token=other_token)
    with ctx:
        async with other_ctx.modify_state(
            BaseStateToken(ident=other_token, cls=ProxyTestState)
        ) as root:
            root.router = RouterData.from_router_data({
                "query": {},
                "token": other_token,
                "sid": "test_sid",
            })

        async with ctx.modify_state(BaseStateToken(ident=token, cls=ProxyTestState)):
            state = await rx.get_state(other_token, ProxyTestState)
            fetched = await state.get_state(FetchedBeforeEnteringState)
        async with state:
            fetched.value += 1

        async with other_ctx.modify_state(
            BaseStateToken(ident=other_token, cls=FetchedBeforeEnteringState)
        ) as root:
            assert (await root.get_state(FetchedBeforeEnteringState)).value == 6


@pytest.mark.asyncio
async def test_instance_that_left_its_tree_is_read_only(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A write to an instance another one took the place of is refused, not lost.

    The instance keeps its link to the tree, whose lock is held, but it is not
    in the tree anymore: the state manager would not save what is written to it.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context
    async with ctx.modify_state(
        BaseStateToken(ident=token, cls=ProxyTestState)
    ) as root:
        left = await root.get_state(ProxyTestState)
        taking = ProxyTestState(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
        taking._take_place_of(left)
        assert left.parent_state is root
        assert root.substates[ProxyTestState.get_name()] is taking

        taking.items = [Item(1)]
        with pytest.raises(ImmutableStateError) as err:
            left.items = [Item(2)]
        assert str(err.value) == (
            "ProxyTestState is read-only outside of the event that holds its lock. "
            "Use `async with self` to modify state."
        )
        with pytest.raises(ImmutableStateError):
            left.items.append(Item(3))

        left._take_place_of(taking)
        left.items = [Item(4)]
        with pytest.raises(ImmutableStateError):
            taking.items = [Item(5)]


@pytest.mark.asyncio
async def test_thread_without_the_event_context_cannot_write(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
):
    """A thread that did not copy the event's context reads but cannot write.

    The message names the helpers that carry the context to the thread, since
    `async with self` cannot help sync code in another thread.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context
    async with ctx.modify_state(
        BaseStateToken(ident=token, cls=ProxyTestState)
    ) as root:
        state = await root.get_state(ProxyTestState)
        state.items = [Item(1)]

        def write() -> None:
            assert state.items == [Item(1)]
            state.items = [Item(2)]

        with pytest.raises(ImmutableStateError) as err:
            await asyncio.get_running_loop().run_in_executor(None, write)
        assert str(err.value) == (
            "ProxyTestState is read-only outside the event that holds its lock. "
            "If this runs in a worker thread, start it with `rx.run_in_thread` "
            "or `asyncio.to_thread`, which pass the event's context to the thread."
        )
        assert state.items == [Item(1)]

        await asyncio.to_thread(write)
        assert state.items == [Item(2)]


@dataclasses.dataclass
class TaggedModel:
    """A dataclass with a mutable attribute for attr-path refresh tests."""

    ls: list[dict] = dataclasses.field(default_factory=list)


class MutableProxyState(BaseState):
    """A test state with a MutableProxy var."""

    data: dict[str, list[int]] = {"a": [1], "b": [2]}


class NestedMutableProxyState(BaseState):
    """A test state with nested mutable dict values."""

    data: dict[str, dict[str, int]] = {"a": {"x": 1}, "b": {"y": 2}}


class IterableMutableProxyState(BaseState):
    """A test state with mutable values that can be accessed by iteration."""

    data: list[list[int]] = [[1]]


class DataclassMutableProxyState(BaseState):
    """A test state with a dataclass field holding a mutable attribute."""

    dc: TaggedModel = TaggedModel(ls=[{"tag": 1}])


class RouterProxyState(BaseState):
    """A root state for testing the composed router through bound states."""


class RouterProxySubState(RouterProxyState):
    """A substate inheriting its router fields from the root state."""


@pytest.mark.parametrize("state_cls", [RouterProxyState, RouterProxySubState])
@pytest.mark.parametrize(
    "path",
    [
        "rx_router_page.params",
        "router._page.params",
        "router.page.params",
        "rx_router_headers.raw_headers",
        "router.headers.raw_headers",
    ],
)
def test_router_proxy_rejects_mutation(
    attached_mock_event_context: EventContext,
    state_cls: type[BaseState],
    path: str,
) -> None:
    """Router containers stay read-only on a bound but unlocked state.

    Args:
        attached_mock_event_context: The attached event context.
        state_cls: The root or substate to bind.
        path: The access path to a router container.
    """
    root = RouterProxyState()
    root.router = RouterData(
        _page=PageData(params={"x": "before", "parts": ["before"]}),
        headers=HeaderData(raw_headers={"x": "before"}),
    )
    root._clean()
    state = _detached_state(
        root.get_substate(state_cls.get_full_name().split(".")),
        attached_mock_event_context,
    )
    container = attrgetter(path)(state)

    with pytest.raises(ImmutableStateError):
        container["x"] = "after"
    with pytest.raises(ImmutableStateError):
        container.update(x="after")
    with pytest.raises(ImmutableStateError):
        del container["x"]
    if path.endswith("params"):
        with pytest.raises(ImmutableStateError):
            container["parts"].append("after")

    assert root.router._page.params == {"x": "before", "parts": ["before"]}
    assert root.router.headers.raw_headers == {"x": "before"}
    assert not root.dirty_vars


@pytest.mark.asyncio
@pytest.mark.parametrize("state_cls", [RouterProxyState, RouterProxySubState])
async def test_router_proxy_mutable_context(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    state_cls: type[BaseState],
) -> None:
    """Router writes require the entering state's lock and dirty the backing field.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
        emitted_deltas: The captured state updates.
        state_cls: The root or substate to bind.
    """
    state_token = BaseStateToken(ident=token, cls=state_cls)
    async with state_manager.modify_state(state_token) as root:
        root.router = RouterData(_page=PageData(params={"x": "before"}))
        root._clean()
        state = _detached_state(
            root.get_substate(state_cls.get_full_name().split(".")),
            attached_mock_event_context,
        )

    async with state:
        router = state.router
        router._page.params["x"] = "after"
        assert state._get_root_state().dirty_vars == {"rx_router_page"}

    with pytest.raises(ImmutableStateError):
        router._page.params["x"] = "unlocked write"

    assert emitted_deltas == [
        (
            token,
            {
                RouterProxyState.get_full_name(): {
                    "rx_router_page" + FIELD_MARKER: PageData(params={"x": "after"}),
                },
            },
        ),
    ]
    async with state_manager.modify_state(state_token) as root:
        assert root.router._page.params == {"x": "after"}


class InheritedListState(BaseState):
    """A root state storing a list var its substate inherits."""

    items: list[int] = []

    @rx.event
    def add_item(self, value: int):
        """Append to the list.

        Args:
            value: The value to append.
        """
        self.items.append(value)


class InheritedListSubState(InheritedListState):
    """A substate changing the inherited list from a background task."""


class RedeclaringState(BaseState):
    """A root state whose handler writes a var its substate redeclares."""

    count: int = 0

    @rx.event
    def bump(self):
        """Increment the count."""
        self.count += 1


class RedeclaringSubState(RedeclaringState):
    """A substate with a count of its own."""

    count: int = 10


@pytest.mark.asyncio
async def test_inherited_mutable_var_marks_its_owner(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
) -> None:
    """An in-place change to an inherited var from a background task dirties the state storing it.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
        emitted_deltas: The captured state updates.
    """
    state_token = BaseStateToken(ident=token, cls=InheritedListSubState)
    async with state_manager.modify_state(state_token) as root:
        state = _detached_state(
            root.get_substate(InheritedListSubState.get_full_name().split(".")),
            attached_mock_event_context,
        )

    with pytest.raises(ImmutableStateError):
        state.items.append(0)  # pyright: ignore [reportAttributeAccessIssue]
    async with state:
        state.items.append(1)  # pyright: ignore [reportAttributeAccessIssue]

    assert emitted_deltas == [
        (token, {InheritedListState.get_full_name(): {"items" + FIELD_MARKER: [1]}}),
    ]
    async with state_manager.modify_state(state_token) as root:
        assert root.items == [1]  # pyright: ignore [reportAttributeAccessIssue]


@pytest.mark.asyncio
async def test_failed_reload_releases_the_lock(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Entering a state releases the lock it took when reloading the state fails.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
        monkeypatch: The pytest monkeypatch fixture.
    """
    state_token = BaseStateToken(
        ident=attached_mock_event_context.token, cls=InheritedListSubState
    )
    async with attached_mock_event_context.state_manager.modify_state(
        state_token
    ) as root:
        state = _detached_state(
            root.get_substate(InheritedListSubState.get_full_name().split(".")),
            attached_mock_event_context,
        )

    def fail_to_load(self, state_cls):
        raise RuntimeError

    monkeypatch.setattr(BaseState, "get_state", fail_to_load)
    with pytest.raises(RuntimeError):
        async with state:
            pass
    monkeypatch.undo()

    ctx = attached_mock_event_context
    assert not ctx.state_locks.held

    async def reacquire():
        async with ctx.state_manager.modify_state(state_token):
            pass

    await asyncio.wait_for(reacquire(), 5)


@pytest.mark.asyncio
async def test_nested_entry_that_took_the_lock_raises(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
) -> None:
    """Entering a state again inside the `async with` that locked it raises.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    state_token = BaseStateToken(ident=token, cls=InheritedListSubState)
    async with state_manager.modify_state(state_token) as root:
        state = _detached_state(
            root.get_substate(InheritedListSubState.get_full_name().split(".")),
            attached_mock_event_context,
        )

    async with state:
        with pytest.raises(ImmutableStateError, match="Do not nest"):
            async with state:
                pass
        state.add_item(1)  # pyright: ignore [reportAttributeAccessIssue]


@pytest.mark.asyncio
async def test_inherited_handler_runs_on_its_state(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
) -> None:
    """An inherited event handler writes the vars of the state declaring it.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    state_token = BaseStateToken(ident=token, cls=RedeclaringSubState)
    async with state_manager.modify_state(state_token) as root:
        state = _detached_state(
            root.get_substate(RedeclaringSubState.get_full_name().split(".")),
            attached_mock_event_context,
        )

    async with state:
        state.bump()  # pyright: ignore [reportAttributeAccessIssue]
    # A handler taken before entering runs on the state reloaded by entering.
    bump = state.bump  # pyright: ignore [reportAttributeAccessIssue]
    async with state:
        bump()
    async with state_manager.modify_state(state_token) as root:
        assert root.count == 2  # pyright: ignore [reportAttributeAccessIssue]
        substate = root.get_substate(RedeclaringSubState.get_full_name().split("."))
        assert substate.count == 10  # pyright: ignore [reportAttributeAccessIssue]


class SuperBackgroundMixin(BaseState, mixin=True):
    """A mixin whose background handler a state overrides."""

    steps: list[str] = []

    @rx.event(background=True)
    async def save(self):
        """Record the mixin's step."""
        async with self:
            self.steps.append("mixin")


class SuperBackgroundMixinUser(SuperBackgroundMixin, BaseState):
    """A state extending the mixin's background handler through super()."""

    @rx.event(background=True)
    async def save(self):
        """Record this state's step, then the mixin's."""
        async with self:
            self.steps.append("user")
        await super().save()


class SuperBackgroundParent(BaseState):
    """A state whose background handler its substate overrides."""

    steps: list[str] = []

    @rx.event(background=True)
    async def save(self):
        """Record the parent's step."""
        async with self:
            self.steps.append("parent")


class SuperBackgroundChild(SuperBackgroundParent):
    """A substate extending its parent's background handler through super()."""

    @rx.event(background=True)
    async def save(self):
        """Record this state's step, then the parent's."""
        async with self:
            self.steps.append("child")
        await super().save()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("state_cls", "steps_owner", "steps"),
    [
        (SuperBackgroundMixinUser, SuperBackgroundMixinUser, ["user", "mixin"]),
        (SuperBackgroundChild, SuperBackgroundParent, ["child", "parent"]),
    ],
)
async def test_background_handler_extends_its_base_through_super(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
    state_cls: type[BaseState],
    steps_owner: type[BaseState],
    steps: list[str],
) -> None:
    """A background handler calling super() runs the overridden handler in the same task.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
        state_cls: The state overriding the background handler.
        steps_owner: The state storing the recorded steps.
        steps: The steps both handlers record, in order.
    """
    state_token = BaseStateToken(ident=token, cls=state_cls)
    async with state_manager.modify_state(state_token) as root:
        state = _detached_state(
            root.get_substate(state_cls.get_full_name().split(".")),
            attached_mock_event_context,
        )

    await state_cls.save.fn(state)  # pyright: ignore [reportAttributeAccessIssue]

    async with state_manager.modify_state(state_token) as root:
        owner = root.get_substate(steps_owner.get_full_name().split("."))
        assert owner.steps == steps  # pyright: ignore [reportAttributeAccessIssue]


@pytest.mark.asyncio
async def test_inherited_handler_is_guarded(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
) -> None:
    """An inherited event handler writes only while the state's lock is held.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
    """
    state_token = BaseStateToken(ident=token, cls=InheritedListSubState)
    async with state_manager.modify_state(state_token) as root:
        state = _detached_state(
            root.get_substate(InheritedListSubState.get_full_name().split(".")),
            attached_mock_event_context,
        )

    with pytest.raises(ImmutableStateError):
        state.add_item(0)  # pyright: ignore [reportAttributeAccessIssue]
    async with state:
        state.add_item(1)  # pyright: ignore [reportAttributeAccessIssue]
    async with state_manager.modify_state(state_token) as root:
        assert root.items == [1]  # pyright: ignore [reportAttributeAccessIssue]


@pytest.mark.asyncio
@pytest.mark.parametrize("state_cls", [RouterProxyState, RouterProxySubState])
async def test_router_proxy_nested_context(
    token: str,
    state_manager: StateManager,
    attached_mock_event_context: EventContext,
    state_cls: type[BaseState],
) -> None:
    """Nested router contexts refresh the backing field once the owning state is entered.

    Args:
        token: The client token.
        state_manager: The state manager to exercise.
        attached_mock_event_context: The attached event context.
        state_cls: The root or substate to bind.
    """
    state_token = BaseStateToken(ident=token, cls=state_cls)
    async with state_manager.modify_state(state_token) as root:
        root.router = RouterData(_page=PageData(params={"x": "before"}))
        state = _detached_state(
            root.get_substate(state_cls.get_full_name().split(".")),
            attached_mock_event_context,
        )
        params = state.router._page.params

    async with attached_mock_event_context.modify_state(state_token) as root:
        root.router = RouterData(_page=PageData(params={"x": "refreshed"}))

    with pytest.raises(ImmutableStateError):
        params["x"] = "unlocked write"

    async with params:  # pyright: ignore [reportGeneralTypeIssues]
        assert params["x"] == "refreshed"
        params["x"] = "after"

    with pytest.raises(ImmutableStateError):
        params["x"] = "unlocked write"

    async with state_manager.modify_state(state_token) as root:
        assert root.router._page.params["x"] == "after"


@pytest.mark.asyncio
async def test_rebind_mutable_proxy(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """A MutableProxy tracks the state instance it was read from, and requires its lock."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=MutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, MutableProxyState)
        assert isinstance(state.data, MutableProxy)
        # This assigns a MutableProxy to data["a"].
        state.data["a"] = state.data["b"]
        assert isinstance(state.data["a"], MutableProxy)
        assert state.data["a"] is not state.data["b"]
        assert (
            state.data["a"].__wrapped__  # pyright: ignore [reportAttributeAccessIssue]
            is state.data["b"].__wrapped__  # pyright: ignore [reportAttributeAccessIssue]
        )
        assert state.data["a"]._self_state is state  # pyright: ignore [reportAttributeAccessIssue]

    state = _detached_state(state, attached_mock_event_context)
    with pytest.raises(ImmutableStateError):
        state.data["a"].append(3)

    async with state:
        state.data["a"].append(3)

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, MutableProxyState)
        assert final_state.data["a"] == [2, 3]
        # Object identity persists across serialization, so data["b"] is also mutated.
        assert final_state.data["b"] == [2, 3]


@pytest.mark.asyncio
async def test_mutable_proxy_async_context_manager(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """Mutable proxies can enter the owning state's context to become writable."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=MutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, MutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        data_proxy = state.data
        items_proxy = data_proxy["a"]

    assert isinstance(data_proxy, MutableProxy)
    assert isinstance(items_proxy, MutableProxy)
    # __aexit__ without a prior __aenter__ is a no-op.
    await data_proxy.__aexit__(None, None, None)
    with pytest.raises(ImmutableStateError):
        data_proxy["a"].append(3)
    with pytest.raises(ImmutableStateError):
        items_proxy.append(3)

    async with attached_mock_event_context.modify_state(
        state_token
    ) as concurrent_state:
        assert isinstance(concurrent_state, MutableProxyState)
        concurrent_state.data["a"].append(2)

    async with data_proxy as mutable_data:
        assert mutable_data is data_proxy
        with pytest.raises(RuntimeError, match="already in an async context"):
            async with data_proxy:
                pass
        data_proxy["a"].append(3)
        mutable_data["b"].append(4)

    async with items_proxy as mutable_items:
        assert mutable_items is items_proxy
        mutable_items.append(5)
        assert items_proxy.__wrapped__ == [1, 2, 3, 5]

    with pytest.raises(ImmutableStateError):
        data_proxy["a"].append(6)
    with pytest.raises(ImmutableStateError):
        items_proxy.append(6)

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, MutableProxyState)
        assert final_state.data["a"] == [1, 2, 3, 5]
        assert final_state.data["b"] == [2, 4]


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_dict_method_paths(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """Dict method proxies refresh to the returned item, not the parent dict."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=NestedMutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, NestedMutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        existing_proxy = state.data.get("a")
        default_proxy = state.data.get("missing", {"fallback": 4})

    async with state:
        new_proxy = state.data.setdefault("c", {"z": 3})

    assert isinstance(existing_proxy, MutableProxy)
    assert isinstance(new_proxy, MutableProxy)
    assert isinstance(default_proxy, MutableProxy)

    async with existing_proxy as mutable_existing:
        mutable_existing["x"] = 10

    async with new_proxy as mutable_new:
        mutable_new["z"] = 30

    with pytest.raises(RuntimeError, match="Unable to refresh mutable proxy"):
        async with default_proxy:
            pass

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, NestedMutableProxyState)
        assert final_state.data == {
            "a": {"x": 10},
            "b": {"y": 2},
            "c": {"z": 30},
        }


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_rejects_iter_proxy(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """Iteration-sourced mutable proxies fail clearly as async context managers."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=IterableMutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, IterableMutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        [items_proxy] = state.data

    assert isinstance(items_proxy, MutableProxy)
    with pytest.raises(RuntimeError, match="Unable to refresh mutable proxy"):
        async with items_proxy:
            pass

    async with state:
        state.data[0].append(2)

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, IterableMutableProxyState)
        assert final_state.data == [[1, 2]]


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_rejects_list_derived_proxies(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """List-derived proxies cannot safely refresh after structural changes."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=IterableMutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, IterableMutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        items_proxy = state.data[0]
        [sliced_items_proxy] = state.data[:1]

    async with attached_mock_event_context.modify_state(
        state_token
    ) as concurrent_state:
        assert isinstance(concurrent_state, IterableMutableProxyState)
        concurrent_state.data.insert(0, [0])

    for proxy in (items_proxy, sliced_items_proxy):
        with pytest.raises(RuntimeError, match="Unable to refresh mutable proxy"):
            async with proxy:  # pyright: ignore [reportGeneralTypeIssues]
                pass

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, IterableMutableProxyState)
        assert final_state.data == [[0], [1]]


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_missing_key(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """A path whose key was deleted raises the refresh error, not KeyError."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=MutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, MutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        items_proxy = state.data["a"]

    async with attached_mock_event_context.modify_state(
        state_token
    ) as concurrent_state:
        assert isinstance(concurrent_state, MutableProxyState)
        del concurrent_state.data["a"]

    with pytest.raises(RuntimeError, match="Unable to refresh mutable proxy"):
        async with items_proxy:  # pyright: ignore [reportGeneralTypeIssues]
            pass

    assert items_proxy._self_actx_state is None  # pyright: ignore [reportAttributeAccessIssue]


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_attr_path(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """Proxies reached through attribute access refresh via the attr path."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=DataclassMutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, DataclassMutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        ls_proxy = state.dc.ls

    assert isinstance(ls_proxy, MutableProxy)
    async with ls_proxy as mutable_ls:
        assert mutable_ls is ls_proxy
        mutable_ls.append({"tag": 2})

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, DataclassMutableProxyState)
        assert final_state.dc.ls == [{"tag": 1}, {"tag": 2}]


@pytest.mark.asyncio
async def test_mutable_proxy_async_context_plain_state() -> None:
    """A MutableProxy bound to a plain state enters as a no-op refresh."""
    state = MutableProxyState()
    data_proxy = state.data
    assert isinstance(data_proxy, MutableProxy)

    async with data_proxy as mutable_data:
        assert mutable_data is data_proxy
        mutable_data["a"].append(2)

    assert state.data["a"] == [1, 2]
    assert "data" in state.dirty_vars


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_recovers_from_enter_failure(
    token: str,
    attached_mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed owning-state enter does not permanently block the proxy."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=MutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, MutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        data_proxy = state.data

    original_aenter = BaseState.__aenter__
    fail_once = True

    async def fail_first_enter(self: BaseState) -> BaseState:
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise asyncio.CancelledError
        return await original_aenter(self)

    monkeypatch.setattr(BaseState, "__aenter__", fail_first_enter)

    assert isinstance(data_proxy, MutableProxy)
    with pytest.raises(asyncio.CancelledError):
        async with data_proxy:
            pass

    assert data_proxy._self_actx_state is None
    async with data_proxy as mutable_data:
        mutable_data["a"].append(2)

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, MutableProxyState)
        assert final_state.data["a"] == [1, 2]


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_clears_state_when_cleanup_fails(
    token: str,
    attached_mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed cleanup while entering does not leave the proxy marked mutable."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=IterableMutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, IterableMutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        data_proxy = state.data

    original_aenter = BaseState.__aenter__

    async def unrefreshable_enter(self: BaseState) -> BaseState:
        """Enter normally, then make the target state's `data` field unrefreshable.

        Returns:
            The entered state.
        """
        entered = await original_aenter(self)
        if self is state:
            vars(entered)["data"] = 0
        return entered

    original_aexit = BaseState.__aexit__

    async def fail_exit(self: BaseState, *exc_info: Any) -> None:
        # Release the lock taken on entering, then fail.
        await original_aexit(self, *exc_info)
        msg = "cleanup failed"
        raise RuntimeError(msg)

    monkeypatch.setattr(BaseState, "__aenter__", unrefreshable_enter)
    monkeypatch.setattr(BaseState, "__aexit__", fail_exit)

    assert isinstance(data_proxy, MutableProxy)
    with pytest.raises(RuntimeError, match="cleanup failed"):
        async with data_proxy:
            pass

    assert data_proxy._self_actx_state is None


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_cleans_up_base_exception(
    token: str,
    attached_mock_event_context: EventContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A BaseException during refresh releases the owning state context."""

    class FatalRefreshError(BaseException):
        """An error outside the Exception hierarchy."""

    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=IterableMutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, IterableMutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        data_proxy = state.data

    original_getattribute = IterableMutableProxyState.__getattribute__

    def raise_fatal_refresh_error(self: IterableMutableProxyState, name: str) -> Any:
        """Raise while reading the refreshed `data` field of the target state.

        Returns:
            The attribute value for all other reads.
        """
        if name == "data" and self is state:
            raise FatalRefreshError
        return original_getattribute(self, name)

    monkeypatch.setattr(
        IterableMutableProxyState, "__getattribute__", raise_fatal_refresh_error
    )

    assert isinstance(data_proxy, MutableProxy)
    with pytest.raises(FatalRefreshError):
        async with data_proxy:
            pass

    assert data_proxy._self_actx_state is None


@pytest.mark.asyncio
async def test_state_field_writable_after_entering(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """A mutable field of a bound-but-unlocked state becomes writable once entered."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=MutableProxyState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, MutableProxyState)
        state = _detached_state(state, attached_mock_event_context)
        data_proxy = state.data

    assert isinstance(data_proxy, MutableProxy)
    with pytest.raises(ImmutableStateError):
        data_proxy["a"].append(3)

    async with data_proxy:
        data_proxy["a"].append(3)

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, MutableProxyState)
        assert final_state.data["a"] == [1, 3]


@dataclasses.dataclass
class SuccessData:
    """A dataclass variant for union-typed field refresh tests."""

    values: list[int] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class ErrorData:
    """A different dataclass variant for union-typed field refresh tests."""

    messages: list[str] = dataclasses.field(default_factory=list)


class UnionDataclassState(BaseState):
    """A test state with a union-typed dataclass field."""

    result: SuccessData | ErrorData = SuccessData(values=[1])


@pytest.mark.asyncio
async def test_immutable_mutable_proxy_async_context_rejects_type_change(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """Refreshing a dataclass proxy to a different wrapped type fails loudly."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=UnionDataclassState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, UnionDataclassState)
        state = _detached_state(state, attached_mock_event_context)
        result_proxy = state.result

    assert isinstance(result_proxy, MutableProxy)
    async with attached_mock_event_context.modify_state(
        state_token
    ) as concurrent_state:
        assert isinstance(concurrent_state, UnionDataclassState)
        concurrent_state.result = ErrorData(messages=["boom"])

    with pytest.raises(RuntimeError, match="Unable to refresh mutable proxy"):
        async with result_proxy:
            pass
    assert result_proxy._self_actx_state is None

    # A same-type replacement still refreshes normally.
    async with attached_mock_event_context.modify_state(
        state_token
    ) as concurrent_state:
        assert isinstance(concurrent_state, UnionDataclassState)
        concurrent_state.result = SuccessData(values=[2])

    async with result_proxy as mutable_result:
        mutable_result.values.append(3)

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, UnionDataclassState)
        assert final_state.result == SuccessData(values=[2, 3])


@dataclasses.dataclass
class CustomGetRegistry:
    """A dataclass with a custom method shadowing the dict `get` method name."""

    entries: dict[str, list[int]] = dataclasses.field(default_factory=dict)

    def get(self, key: str) -> list[int] | None:
        """Look up an entry list by key.

        Args:
            key: The entry key.

        Returns:
            The entry list, or None if missing.
        """
        return self.entries.get(key)


class CustomGetState(BaseState):
    """A test state holding a dataclass with a custom `get` method."""

    registry: CustomGetRegistry = CustomGetRegistry(entries={"a": [1]})


@pytest.mark.asyncio
async def test_mutable_proxy_custom_get_method_path_tracking(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """A custom `get` method on a proxied dataclass works and tracks paths."""
    state_manager = attached_mock_event_context.state_manager
    state_token = BaseStateToken(ident=token, cls=CustomGetState)

    async with state_manager.modify_state(state_token) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        assert isinstance(state, CustomGetState)
        state = _detached_state(state, attached_mock_event_context)
        entry_proxy = state.registry.get("a")
        assert state.registry.get("missing") is None

    assert isinstance(entry_proxy, MutableProxy)
    assert entry_proxy._self_path == (("attr", "entries"), ("item", "a"))

    async with entry_proxy as mutable_entry:
        mutable_entry.append(2)

    async with state_manager.modify_state(state_token) as final_state:
        assert isinstance(final_state, CustomGetState)
        assert final_state.registry.entries == {"a": [1, 2]}


@dataclasses.dataclass(frozen=True)
class FrozenTaggedModel:
    """A frozen dataclass for dataclass-protocol tests."""

    tag: str = "a"


@dataclasses.dataclass(match_args=False)
class UnmatchableModel:
    """A dataclass declared without `__match_args__`."""

    tag: str = "a"


@dataclasses.dataclass(slots=True)
class SlottedModel:
    """A slots dataclass, whose layout must not leak onto the proxy class."""

    tag: str = "default"
    ls: list[int] = dataclasses.field(default_factory=list)


def _dataclass_proxy(model: Any) -> Any:
    """Build a proxy for a dataclass value held by a state field.

    Args:
        model: The dataclass instance to proxy.

    Returns:
        The MutableProxy wrapping the model.
    """
    return MutableProxy(model, DataclassMutableProxyState(), "dc")


@pytest.mark.parametrize(
    ("model", "frozen"),
    [
        (TaggedModel(ls=[{"tag": 1}]), False),
        (FrozenTaggedModel(), True),
        (SlottedModel(), False),
    ],
)
def test_dataclass_proxy_class_carries_dataclass_metadata(
    model: Any, frozen: bool
) -> None:
    """The proxy class synthesized per dataclass type exposes its metadata."""
    proxy_cls = type(_dataclass_proxy(model))
    model_cls = type(model)

    assert proxy_cls is not model_cls
    assert dataclasses.is_dataclass(proxy_cls)
    assert dataclasses.fields(proxy_cls) == dataclasses.fields(model_cls)
    assert proxy_cls.__dataclass_params__ is model_cls.__dataclass_params__  # pyright: ignore [reportAttributeAccessIssue]
    assert proxy_cls.__dataclass_params__.frozen is frozen  # pyright: ignore [reportAttributeAccessIssue]
    assert proxy_cls.__match_args__ == model_cls.__match_args__  # pyright: ignore [reportAttributeAccessIssue]


def test_dataclass_proxy_class_omits_absent_metadata() -> None:
    """Metadata the wrapped dataclass was declared without is not invented."""
    proxy_cls = type(_dataclass_proxy(UnmatchableModel()))

    assert not hasattr(UnmatchableModel, "__match_args__")
    assert not hasattr(proxy_cls, "__match_args__")


def test_proxy_class_caches_only_dataclass_proxy_classes() -> None:
    """The class generated for a dataclass is reused per base, and other types stay collectable."""
    assert _proxy_class(MutableProxy, TaggedModel) is _proxy_class(
        MutableProxy, TaggedModel
    )

    class RuntimeList(list):
        pass

    assert _proxy_class(MutableProxy, RuntimeList) is MutableProxy
    runtime_list = weakref.ref(RuntimeList)
    del RuntimeList
    gc.collect()
    assert runtime_list() is None


def test_dataclass_proxy_class_copies_no_behavior() -> None:
    """Only metadata is copied: everything else resolves through the wrapped object."""
    model = SlottedModel(tag="instance", ls=[1])
    proxy = _dataclass_proxy(model)
    proxy_cls = type(proxy)

    for attr in (
        "__init__",
        "__repr__",
        "__eq__",
        "__setattr__",
        "__delattr__",
        "__slots__",
        "tag",
    ):
        assert attr not in vars(proxy_cls)

    assert proxy.tag == "instance"
    assert dataclasses.asdict(proxy) == {"tag": "instance", "ls": [1]}

    proxy.ls.append(2)
    assert model.ls == [1, 2]

    proxy.tag = "mutated"
    assert model.tag == "mutated"


@dataclasses.dataclass
class DunderFieldModel:
    """A dataclass whose field names collide with the copied metadata."""

    __match_args__: tuple[str, ...] = ()
    __dataclass_params__: int = 0


def test_dataclass_proxy_class_never_shadows_a_field() -> None:
    """A field named like copied metadata keeps its instance value through the proxy."""
    model = DunderFieldModel(__match_args__=("live",), __dataclass_params__=7)
    proxy = _dataclass_proxy(model)

    assert "__match_args__" not in vars(type(proxy))
    assert "__dataclass_params__" not in vars(type(proxy))
    assert proxy.__match_args__ == ("live",)
    assert proxy.__dataclass_params__ == 7
    assert dataclasses.asdict(proxy) == dataclasses.asdict(model)


@dataclasses.dataclass
class DunderClassVarModel:
    """A dataclass declaring the copied metadata names as class-level entries."""

    __match_args__: ClassVar[tuple[str, ...]] = ("custom",)
    __dataclass_fields__: ClassVar[dict[str, Any]] = {}
    other: int = 0


@dataclasses.dataclass
class DunderInitVarModel:
    """A dataclass declaring a copied metadata name as an InitVar."""

    __match_args__: dataclasses.InitVar[tuple[str, ...]] = ("initvar",)
    other: int = 0

    def __post_init__(self, __match_args__: tuple[str, ...]) -> None:
        """Accept the InitVar.

        Args:
            __match_args__: The InitVar value, unused.
        """


@pytest.mark.parametrize(
    ("model", "match_args"),
    [
        (DunderClassVarModel(other=1), ("custom",)),
        (DunderInitVarModel(other=1), ("initvar",)),
    ],
)
def test_dataclass_proxy_class_copies_class_level_pseudo_fields(
    model: Any, match_args: tuple[str, ...]
) -> None:
    """ClassVar and InitVar entries keep their value on the class, so they are copied."""
    proxy = _dataclass_proxy(model)
    proxy_cls = type(proxy)

    assert dataclasses.is_dataclass(proxy_cls)
    assert proxy_cls.__match_args__ == match_args  # pyright: ignore [reportAttributeAccessIssue]
    assert proxy.__match_args__ == match_args
    assert dataclasses.asdict(proxy) == {"other": 1}


def test_frozen_dataclass_proxy_rejects_mutation() -> None:
    """A frozen dataclass stays frozen through its proxy."""
    proxy = _dataclass_proxy(FrozenTaggedModel())

    with pytest.raises(dataclasses.FrozenInstanceError):
        proxy.tag = "b"


def test_interval_computed_vars_resolve_on_state(
    attached_mock_event_context: EventContext,
):
    """Marking dirty resolves the interval-var class cache via the state's own class.

    `_expired_computed_vars` caches the interval-var names per class, looked up
    via `type(self)`. This is exercised directly on a background-task-style
    state, since no wrapper type is involved in the new design.

    Args:
        attached_mock_event_context: The attached mock event context fixture.
    """
    import datetime

    from reflex.state import State
    from reflex.vars.base import computed_var

    class IntervalState(State):
        base: int = 0

        @computed_var(interval=datetime.timedelta(seconds=30))
        def timed(self) -> int:
            return self.base

    state = IntervalState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    state = _detached_state(state, attached_mock_event_context)
    assert state._expired_computed_vars() == {"timed"}
    assert IntervalState._interval_computed_var_names == frozenset({"timed"})


def test_subclass_overrides_a_framework_method():
    """A marked override of a BaseState method is what the state instance uses.

    The class is a detached root (not a substate of ``State``) so the shadowed
    method never reaches the framework paths that other tests exercise on the
    shared state tree.
    """
    from reflex.state import BaseState

    def get_value(self, key: str):
        return f"shadow:{key}"

    get_value.__override_base_method__ = True  # pyright: ignore [reportFunctionMemberAccess]

    ShadowState = type(
        "ShadowState",
        (BaseState,),
        {
            "__module__": __name__,
            "__qualname__": "ShadowState",
            "get_value": get_value,
        },
    )
    state = ShadowState(_reflex_internal_init=True)  # pyright: ignore [reportCallIssue]
    assert state.get_value("k") == "shadow:k"


class InventoryState(BaseState):
    """A test state with a cached var summing nested values read through `values()`."""

    inventory: dict[str, dict[str, int]] = {
        "tea": {"stock": 10},
        "coffee": {"stock": 20},
    }

    @rx.var(cache=True)
    def total(self) -> int:
        """Sum the stock over the inventory.

        Returns:
            The total stock.
        """
        return sum(item["stock"] for item in self.inventory.values())


@pytest.mark.parametrize(
    ("view_name", "unpack"),
    [("values", lambda value: value), ("items", itemgetter(1))],
)
def test_mutable_proxy_dict_view_tracks_nested_mutation(
    view_name: str, unpack: Callable[[Any], Any]
) -> None:
    """Nested values read through a dict view are proxies that mark the field dirty.

    Args:
        view_name: The dict view method to read the nested values through.
        unpack: Extracts the value from an element of the view.
    """
    state = NestedMutableProxyState()
    state._clean()
    view = getattr(state.data, view_name)()
    values = [unpack(item) for item in view]
    assert all(isinstance(value, MutableProxy) for value in values)
    assert not state.dirty_vars
    for value in values:
        value["z"] = 3
    assert state.dirty_vars == {"data"}
    assert state.data == {"a": {"x": 1, "z": 3}, "b": {"y": 2, "z": 3}}

    # The view keeps the semantics of a dict view: live, sized, reversible, searchable.
    assert len(view) == 2
    state.data["c"] = {"w": 4}
    assert len(view) == 3
    assert [unpack(item) for item in reversed(view)] == [
        {"w": 4},
        {"y": 2, "z": 3},
        {"x": 1, "z": 3},
    ]
    present, missing = {"w": 4}, {"w": 5}
    if view_name == "items":
        present, missing = ("c", present), ("c", missing)
    assert present in view
    assert missing not in view

    # `repr` and `mapping` match the native view, with `mapping` reading through
    # the proxy, so the nested values it hands out keep tracking mutations.
    plain = {"a": {"x": 1, "z": 3}, "b": {"y": 2, "z": 3}, "c": {"w": 4}}
    assert repr(view) == repr(getattr(plain, view_name)())
    mapping = view.mapping
    assert isinstance(mapping, MappingProxyType)
    assert mapping == plain
    assert isinstance(mapping["c"], MutableProxy)
    with pytest.raises(TypeError, match="does not support item assignment"):
        mapping["c"] = {}  # pyright: ignore[reportIndexIssue]
    state._clean()
    mapping["c"]["w"] = 5
    assert state.dirty_vars == {"data"}
    assert state.data["c"] == {"w": 5}


def test_proxy_dict_views_carry_key_and_value_types() -> None:
    """The views are generic in the dict's key and value types, per element shape."""
    state = NestedMutableProxyState()
    values_view: _ProxyValuesView[str, dict[str, int]] = _ProxyValuesView(state.data)
    items_view: _ProxyItemsView[str, dict[str, int]] = _ProxyItemsView(state.data)
    assert_type(next(iter(values_view)), dict[str, int])
    assert_type(next(reversed(values_view)), dict[str, int])
    assert_type(next(iter(items_view)), tuple[str, dict[str, int]])
    assert_type(next(reversed(items_view)), tuple[str, dict[str, int]])
    assert_type(values_view.mapping, MappingProxyType[str, dict[str, int]])
    assert_type(items_view.mapping, MappingProxyType[str, dict[str, int]])
    assert list(values_view) == [{"x": 1}, {"y": 2}]
    assert list(items_view) == [("a", {"x": 1}), ("b", {"y": 2})]


def test_mutable_proxy_dict_values_refresh_cached_var() -> None:
    """A cached var over nested values recomputes after they change through `values()`."""
    state = InventoryState()
    assert state.total == 30
    state._clean()
    for item in state.inventory.values():
        item["stock"] -= 1
    assert state.dirty_vars == {"inventory", "total"}
    assert state.inventory == {"tea": {"stock": 9}, "coffee": {"stock": 19}}
    assert state.total == 28


@pytest.mark.asyncio
async def test_mutable_proxy_async_context_dict_view_paths(
    token: str, attached_mock_event_context: EventContext
) -> None:
    """Proxies read through dict views refresh by the key they were read under."""
    state_manager = attached_mock_event_context.state_manager

    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=NestedMutableProxyState)
    ) as state:
        state.router = RouterData.from_router_data({
            "query": {},
            "token": token,
            "sid": "test_sid",
        })
        data: Any = _detached_state(state, attached_mock_event_context).data  # pyright: ignore[reportAttributeAccessIssue]
        [a_proxy, b_proxy] = data.values()
        [(_, a_item_proxy), (_, b_item_proxy)] = data.items()

    for proxy in (a_proxy, a_item_proxy):
        assert isinstance(proxy, MutableProxy)
        assert proxy._self_path == (("item", "a"),)
        with pytest.raises(ImmutableStateError):
            proxy["x"] = 0
    assert b_proxy._self_path == b_item_proxy._self_path == (("item", "b"),)

    async with a_proxy as mutable_a:
        mutable_a["x"] = 10
    async with b_item_proxy as mutable_b:
        mutable_b["y"] = 20

    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=NestedMutableProxyState)
    ) as state:
        assert isinstance(state, NestedMutableProxyState)
        assert state.data == {"a": {"x": 10}, "b": {"y": 20}}


@pytest.mark.asyncio
async def test_state_context_sets_and_clears_locked_root(
    attached_mock_event_context: EventContext,
):
    """``async with self`` marks the context's locked root for its duration.

    Args:
        attached_mock_event_context: The attached event context fixture.
    """
    state = _detached_state(ProxyTestState(), attached_mock_event_context)
    assert attached_mock_event_context.locked_root is None
    async with state as mutable:
        locked_root = attached_mock_event_context.locked_root
        assert locked_root is not None
        assert locked_root is mutable._get_root_state()
    assert attached_mock_event_context.locked_root is None


class AugmentedAssignState(BaseState):
    """A test state with container vars mutated through augmented assignment."""

    items: list[int] = [1]
    selected: set[int] = {1}
    mapping: dict[str, int] = {"a": 1}


def test_mutable_proxy_inplace_list_operations_mark_dirty() -> None:
    """`+=` and `*=` on a proxied list mark the field dirty.

    The mutation is applied through a local alias of the state var, which is the
    shape that used to bypass dirty tracking: `items = state.items` holds the
    proxy, so the augmented assignment never goes through `__setattr__`.
    """
    state = AugmentedAssignState()
    state._clean()

    items = state.items
    items += [2]
    assert state.dirty_vars == {"items"}
    assert state.items == [1, 2]
    assert state.get_delta() == {
        AugmentedAssignState.get_full_name(): {"items" + FIELD_MARKER: [1, 2]},
    }

    # Start from a clean state so a missing mark in `*=` cannot hide behind the
    # dirty flag that `+=` just set.
    state._clean()
    items = state.items
    items *= 2
    assert state.dirty_vars == {"items"}
    assert state.items == [1, 2, 1, 2]


def test_mutable_proxy_inplace_set_operations_mark_dirty() -> None:
    """`|=`, `&=`, `-=` and `^=` on a proxied set mark the field dirty."""
    state = AugmentedAssignState()
    state._clean()

    selected = state.selected
    selected |= {2}
    assert state.dirty_vars == {"selected"}
    assert state.selected == {1, 2}
    assert state.get_delta() == {
        AugmentedAssignState.get_full_name(): {"selected" + FIELD_MARKER: {1, 2}},
    }

    # Each operator starts from a clean state, otherwise the dirty flag left by
    # the previous one would make the assertion pass unconditionally.
    state._clean()
    selected = state.selected
    selected &= {2}
    assert state.dirty_vars == {"selected"}
    assert state.selected == {2}

    state._clean()
    selected = state.selected
    selected ^= {3}
    assert state.dirty_vars == {"selected"}
    assert state.selected == {2, 3}

    state._clean()
    selected = state.selected
    selected -= {2}
    assert state.dirty_vars == {"selected"}
    assert state.selected == {3}


def test_mutable_proxy_inplace_dict_operations_mark_dirty() -> None:
    """`|=` on a proxied dict marks the field dirty."""
    state = AugmentedAssignState()
    state._clean()

    mapping = state.mapping
    mapping |= {"b": 2}
    assert state.dirty_vars == {"mapping"}
    assert state.mapping == {"a": 1, "b": 2}
    assert state.get_delta() == {
        AugmentedAssignState.get_full_name(): {
            "mapping" + FIELD_MARKER: {"a": 1, "b": 2},
        },
    }


class RecentFilesState(BaseState):
    """A test state with a dict whose order is meaningful."""

    recent: OrderedDict[str, int] = OrderedDict(a=1, b=2, c=3)


def test_mutable_proxy_move_to_end_marks_dirty() -> None:
    """Reordering a proxied OrderedDict marks the field dirty and sends the new order."""
    state = RecentFilesState()
    state._clean()

    state.recent.move_to_end("a")
    assert state.dirty_vars == {"recent"}
    delta = state.get_delta()
    assert delta == {
        RecentFilesState.get_full_name(): {
            "recent" + FIELD_MARKER: OrderedDict(b=2, c=3, a=1),
        },
    }

    state._clean()
    state.recent.move_to_end("a", last=False)
    assert state.dirty_vars == {"recent"}
    assert state.recent == OrderedDict(a=1, b=2, c=3)


def test_mutable_proxy_move_to_end_raises_without_the_lock(
    attached_mock_event_context: EventContext,
) -> None:
    """Reordering without the state's lock leaves the state untouched.

    Args:
        attached_mock_event_context: The attached event context.
    """
    state = _detached_state(RecentFilesState(), attached_mock_event_context)

    with pytest.raises(ImmutableStateError):
        state.recent.move_to_end("a")

    assert state.recent == OrderedDict(a=1, b=2, c=3)
    assert not state.dirty_vars


def test_mutable_proxy_inplace_operations_raise_without_the_lock(
    attached_mock_event_context: EventContext,
) -> None:
    """Augmented assignment without the state's lock leaves the state untouched.

    Args:
        attached_mock_event_context: The attached event context.
    """
    state = _detached_state(AugmentedAssignState(), attached_mock_event_context)

    items = state.items
    with pytest.raises(ImmutableStateError):
        items += [2]

    selected = state.selected
    with pytest.raises(ImmutableStateError):
        selected |= {2}

    mapping = state.mapping
    with pytest.raises(ImmutableStateError):
        mapping |= {"b": 2}

    assert state.items == [1]
    assert state.selected == {1}
    assert state.mapping == {"a": 1}
    assert not state.dirty_vars


class TasksState(BaseState):
    """A test state with a cached var over the elements of a list."""

    tasks: list[dict[str, bool]] = [{"done": False}, {"done": False}, {"done": True}]

    @rx.var(cache=True)
    def remaining(self) -> int:
        """Count the tasks that are not done.

        Returns:
            The number of tasks left.
        """
        return sum(not task["done"] for task in self.tasks)


def test_mutable_proxy_reversed_tracks_nested_mutation() -> None:
    """Elements read through `reversed()` are proxies that mark the field dirty."""
    state = TasksState()
    assert state.remaining == 2
    state._clean()

    # Mark the last unfinished task as done.
    for task in reversed(state.tasks):
        if not task["done"]:
            task["done"] = True
            break

    assert state.tasks == [{"done": False}, {"done": True}, {"done": True}]
    assert state.dirty_vars == {"tasks", "remaining"}
    assert state.remaining == 1


def test_mutable_proxy_reversed_is_read_only_outside_the_lock(
    mock_base_state_event_processor: BaseStateEventProcessor,
) -> None:
    """Elements read through `reversed()` keep the guard of a read-only state."""
    ctx = mock_base_state_event_processor._root_context
    assert ctx is not None
    state = _detached_state(TasksState(), ctx)
    with pytest.raises(ImmutableStateError):
        next(iter(state.tasks))["done"] = True
    with pytest.raises(ImmutableStateError):
        next(reversed(state.tasks))["done"] = True


def test_mutable_proxy_reversed_matches_the_wrapped_type() -> None:
    """`reversed()` yields dict keys, and raises the native error for a set."""
    state = NestedMutableProxyState()
    assert list(reversed(state.data)) == ["b", "a"]
    proxy = MutableProxy({1, 2}, state, "data")
    with pytest.raises(TypeError) as err:
        list(reversed(proxy))
    assert str(err.value) == "'set' object is not reversible"


@pytest.mark.asyncio
@pytest.mark.parametrize("get_iterator", [iter, reversed])
async def test_mutable_proxy_iterator_reads_the_refreshed_list(
    token: str,
    attached_mock_event_context: EventContext,
    get_iterator: Callable[[Any], Iterator[Any]],
) -> None:
    """An iterator created before `async with` yields the items of the fresh state.

    Args:
        token: A client token.
        attached_mock_event_context: The attached event context.
        get_iterator: Creates the iterator over the proxied list.
    """
    ctx = attached_mock_event_context
    state_token = BaseStateToken(ident=token, cls=TasksState)
    async with ctx.state_manager.modify_state(state_token) as state:
        assert isinstance(state, TasksState)
        state._event_context = ctx
        tasks: Any = state.tasks
    unfinished = get_iterator(tasks)
    async with ctx.fork().modify_state(state_token) as state:
        assert isinstance(state, TasksState)
        state.tasks = [{"done": False}]

    async with tasks:
        for task in unfinished:
            task["done"] = True

    async with ctx.state_manager.modify_state(state_token) as state:
        assert isinstance(state, TasksState)
        assert state.tasks == [{"done": True}]


class _InheritedDefaultDict(defaultdict[str, int]):
    """A defaultdict subclass that inherits `defaultdict.__missing__`."""


class _UpperDefaultDict(defaultdict[str, int]):
    """A defaultdict subclass that overrides `__missing__` and calls `super()`."""

    def __missing__(self, key: str) -> int:
        """Normalize the key and delegate to `defaultdict.__missing__`.

        Args:
            key: The missing key.

        Returns:
            The default value inserted under the upper-cased key.
        """
        return super().__missing__(key.upper())


class _MissingMixin:
    """Mixin overriding `__missing__` ahead of `defaultdict` in the MRO."""

    def __missing__(self, key: str) -> int:
        """Return a sentinel value without mutating the mapping.

        Args:
            key: The missing key.

        Returns:
            The non-mutating default value.
        """
        return -1


class _MixinDefaultDict(_MissingMixin, defaultdict[str, int]):
    """A defaultdict subclass whose `__missing__` comes from a mixin."""


class _CaseInsensitiveDict(dict[str, list[int]]):
    """A dict subclass that normalizes keys inside `__getitem__`."""

    def __getitem__(self, key: str) -> list[int]:
        """Look up keys case-insensitively.

        Args:
            key: The lookup key.

        Returns:
            The value stored under the lower-cased key.
        """
        return super().__getitem__(key.lower())


class _CustomMissingAliasDefaultDict(defaultdict[str, list[int]]):
    """A defaultdict subclass whose `__missing__` resolves an alias key."""

    def __missing__(self, key: str) -> list[int]:
        """Resolve upper-case aliases against lower-cased stored keys.

        Args:
            key: The missing key.

        Returns:
            The list stored under `key.lower()`.
        """
        lower = key.lower()
        if lower != key and lower in self:
            return self[lower]
        return super().__missing__(lower)


class _CustomGetitemDefaultDict(defaultdict[str, int]):
    """A defaultdict subclass that overrides `__getitem__`."""

    def __getitem__(self, key: str) -> int:
        """Delegate lookup to `super().__getitem__`.

        Args:
            key: The lookup key.

        Returns:
            The mapped value.
        """
        return super().__getitem__(key.lower())


class _CountingKey:
    """Hashable key that counts how many times `__hash__` is invoked."""

    def __init__(self, value: str) -> None:
        """Initialize the key.

        Args:
            value: The underlying key string.
        """
        self.value = value
        self.hash_calls = 0

    def __hash__(self) -> int:
        """Count and return the hash of `value`.

        Returns:
            Hash of the underlying string.
        """
        self.hash_calls += 1
        return hash(self.value)

    def __eq__(self, other: object) -> bool:
        """Compare by underlying string value.

        Args:
            other: The object to compare against.

        Returns:
            Whether `other` represents the same key.
        """
        if isinstance(other, _CountingKey):
            return self.value == other.value
        return self.value == other


class DefaultDictState(BaseState):
    """A test state with `defaultdict` and `Counter` fields."""

    counts: defaultdict[str, int] = defaultdict(int)
    groups: defaultdict[str, list[int]] = defaultdict(list)
    no_factory: defaultdict[str, int] = defaultdict(None)
    nested: dict[str, defaultdict[str, int]] = {"main": defaultdict(int)}
    inherited: _InheritedDefaultDict = _InheritedDefaultDict(int)
    custom_sub: _UpperDefaultDict = _UpperDefaultDict(int)
    mixin_sub: _MixinDefaultDict = _MixinDefaultDict(int)
    case_insensitive: _CaseInsensitiveDict = _CaseInsensitiveDict({"foo": [1]})
    alias_sub: _CustomMissingAliasDefaultDict = _CustomMissingAliasDefaultDict(
        list, {"foo": [1]}
    )
    custom_getitem_sub: _CustomGetitemDefaultDict = _CustomGetitemDefaultDict(
        int, {"foo": 5}
    )
    counter: Counter[str] = Counter({"a": 1})

    @rx.var(cache=True)
    def count_keys(self) -> int:
        """Count the keys currently stored in `counts`.

        Returns:
            Number of keys in `counts`.
        """
        return len(self.counts)


def test_mutable_proxy_defaultdict_missing_key_marks_dirty() -> None:
    """Missing-key access on a proxied defaultdict marks dirty and invalidates caches."""
    state = DefaultDictState()
    assert state.count_keys == 0
    state._clean()

    assert state.counts["a"] == 0
    assert state.dirty_vars == {"counts", "count_keys"}
    assert state.count_keys == 1
    assert state.get_delta() == {
        DefaultDictState.get_full_name(): {
            "counts" + FIELD_MARKER: defaultdict(int, {"a": 0}),
            "count_keys" + FIELD_MARKER: 1,
        },
    }

    # Reading an existing key hashes once, does not mutate, and stays clean.
    state._clean()
    key = _CountingKey("a")
    assert state.counts[key] == 0  # pyright: ignore[reportArgumentType]
    assert key.hash_calls == 1
    assert state.dirty_vars == set()


def test_mutable_proxy_defaultdict_mutable_value_and_nested_track_dirty() -> None:
    """Missing-key insertion wraps mutable defaults and works on nested and subclassed defaultdicts."""
    state = DefaultDictState()
    state._clean()

    bucket = state.groups["k"]
    assert isinstance(bucket, MutableProxy)
    assert bucket._self_path == (("item", "k"),)
    assert bucket == []
    assert state.dirty_vars == {"groups"}

    state._clean()
    bucket.append(7)
    assert state.dirty_vars == {"groups"}
    assert state.groups == {"k": [7]}

    state._clean()
    assert state.nested["main"]["hits"] == 0
    assert state.dirty_vars == {"nested"}
    assert state.nested == {"main": {"hits": 0}}

    state._clean()
    assert state.inherited["x"] == 0
    assert state.dirty_vars == {"inherited"}
    assert dict(state.inherited) == {"x": 0}


def test_mutable_proxy_defaultdict_missing_raises_without_the_lock(
    attached_mock_event_context: EventContext,
) -> None:
    """Missing-key access on a read-only defaultdict raises before calling default_factory.

    Args:
        attached_mock_event_context: The attached event context.
    """
    calls = 0

    def counting_factory() -> int:
        nonlocal calls
        calls += 1
        return 42

    state = DefaultDictState()
    state.counts = defaultdict(counting_factory, {"existing": 1})
    state._clean()
    detached = _detached_state(state, attached_mock_event_context)

    # Reading an existing key on a read-only state succeeds.
    assert detached.counts["existing"] == 1
    assert calls == 0

    with pytest.raises(ImmutableStateError):
        _ = detached.counts["missing"]

    assert calls == 0
    assert dict(detached.counts) == {"existing": 1}
    assert detached.dirty_vars == set()


def test_mutable_proxy_defaultdict_none_factory_and_failing_factory(
    attached_mock_event_context: EventContext,
) -> None:
    """A None or failing default_factory raises without marking dirty.

    Args:
        attached_mock_event_context: The attached event context.
    """
    state = DefaultDictState()
    state._clean()

    with pytest.raises(KeyError) as err:
        _ = state.no_factory["missing"]
    assert err.value.args == ("missing",)
    assert state.dirty_vars == set()

    detached = _detached_state(state, attached_mock_event_context)
    with pytest.raises(KeyError) as err:
        _ = detached.no_factory["missing"]
    assert err.value.args == ("missing",)
    assert detached.dirty_vars == set()

    def boom() -> int:
        msg = "factory failed"
        raise ValueError(msg)

    writable = DefaultDictState()
    writable.counts = defaultdict(boom)
    writable._clean()
    with pytest.raises(ValueError) as val_err:
        _ = writable.counts["k"]
    assert str(val_err.value) == "factory failed"
    assert dict(writable.counts) == {}
    assert writable.dirty_vars == set()


def test_mutable_proxy_counter_and_overridden_defaultdict_missing(
    attached_mock_event_context: EventContext,
) -> None:
    """`Counter` stays clean and read-only; overridden `defaultdict.__missing__` keeps working.

    Args:
        attached_mock_event_context: The attached event context.
    """
    state = DefaultDictState()
    state._clean()

    assert state.counter["missing"] == 0
    assert dict(state.counter) == {"a": 1}
    assert state.dirty_vars == set()

    # Overridden `__missing__` calling `super().__missing__` must not raise TypeError.
    assert state.custom_sub["hello"] == 0
    assert dict(state.custom_sub) == {"HELLO": 0}
    assert state.custom_getitem_sub["FOO"] == 5

    # Mixin `__missing__` preceding `defaultdict` in MRO must not mark dirty or require lock.
    state._clean()
    assert state.mixin_sub["missing"] == -1
    assert dict(state.mixin_sub) == {}
    assert state.dirty_vars == set()

    detached = _detached_state(state, attached_mock_event_context)
    assert detached.counter["still_missing"] == 0
    assert dict(detached.counter) == {"a": 1}
    assert detached.mixin_sub["still_missing"] == -1
    assert dict(detached.mixin_sub) == {}


@pytest.mark.asyncio
async def test_mutable_proxy_defaultdict_child_refresh_does_not_resurrect_deleted_key(
    token: str,
    attached_mock_event_context: EventContext,
) -> None:
    """Refreshing a child proxy after its defaultdict key is deleted raises instead of re-inserting.

    Args:
        token: A client token.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context
    state_token = BaseStateToken(ident=token, cls=DefaultDictState)
    async with ctx.state_manager.modify_state(state_token) as state:
        assert isinstance(state, DefaultDictState)
        state.groups["k"].append(1)
        state._event_context = ctx
        bucket: Any = state.groups["k"]

    async with ctx.fork().modify_state(state_token) as state:
        assert isinstance(state, DefaultDictState)
        del state.groups["k"]

    with pytest.raises(RuntimeError) as err:
        async with bucket:
            pass
    assert (
        str(err.value) == "Unable to refresh mutable proxy from state field `groups`."
    )

    async with ctx.state_manager.modify_state(state_token) as state:
        assert isinstance(state, DefaultDictState)
        assert dict(state.groups) == {}


@pytest.mark.asyncio
async def test_mutable_proxy_custom_getitem_dict_child_still_refreshes(
    token: str,
    attached_mock_event_context: EventContext,
) -> None:
    """Dict/defaultdict subclasses with custom `__getitem__` or `__missing__` still refresh.

    Args:
        token: A client token.
        attached_mock_event_context: The attached event context.
    """
    ctx = attached_mock_event_context
    state_token = BaseStateToken(ident=token, cls=DefaultDictState)
    async with ctx.state_manager.modify_state(state_token) as state:
        assert isinstance(state, DefaultDictState)
        state._event_context = ctx
        bucket: Any = state.case_insensitive["FOO"]
        alias_bucket: Any = state.alias_sub["FOO"]

    async with bucket as refreshed:
        refreshed.append(2)

    async with alias_bucket as refreshed_alias:
        refreshed_alias.append(3)

    async with ctx.state_manager.modify_state(state_token) as state:
        assert isinstance(state, DefaultDictState)
        assert dict(state.case_insensitive) == {"foo": [1, 2]}
        assert dict(state.alias_sub) == {"foo": [1, 3]}
