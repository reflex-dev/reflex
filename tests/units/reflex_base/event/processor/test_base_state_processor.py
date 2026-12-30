"""Tests for BaseStateEventProcessor, specifically the _rehydrate path."""

import asyncio
import collections
import contextlib
import dataclasses
import datetime
import functools
import gc
import importlib.abc
import importlib.util
import inspect
import json
import logging
import sys
import time
import traceback
import unittest.mock
import warnings
import weakref
from collections.abc import Callable, Coroutine, Iterator, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any, TypedDict, cast

import pytest
import pytest_asyncio
from opentelemetry.trace import SpanKind, StatusCode
from reflex_base import constants, otel
from reflex_base.config import get_config
from reflex_base.constants import CompileVars, RouteVar
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.environment import environment
from reflex_base.event.context import SHARER_ROUNDS_WARNING, EventContext
from reflex_base.event.processor import BaseStateEventProcessor
from reflex_base.event.processor.base_state_processor import (
    _check_valid_yield,
    _is_event_callback_hint,
    _prepare_event_payload,
    _transform_event_arg,
    _transform_event_payload,
)
from reflex_base.event.processor.event_processor import EventQueueEntry
from reflex_base.registry import RegisteredEventHandler, RegistrationContext
from reflex_base.state.node import StateNode
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import BrowserDisconnectedError, EventHandlerTypeError
from reflex_base.utils.form import FORM_DATA_ENTRIES_KEY, FormData
from reflex_base.utils.format import format_event_handler
from reflex_base.utils.types import Receive, Scope, Send
from reflex_base.vars import LiteralVar

import reflex as rx
from reflex import event
from reflex.app import App, EventNamespace, _RootMiddleware
from reflex.compiler.utils import compile_state
from reflex.event import Event, EventHandler, EventSpec
from reflex.istate.delta import Delta
from reflex.istate.manager import StateManager
from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.redis import StateManagerRedis
from reflex.middleware.middleware import Middleware
from reflex.state import (
    BaseState,
    OnLoadInternalState,
    State,
    StateUpdate,
    _initial_snapshot_cache,
    _override_base_method,
    state_snapshot_hashes,
)
from reflex.utils import telemetry
from reflex.utils import types as reflex_types
from tests.units.conftest import metric_points
from tests.units.mock_redis import mock_redis
from tests.units.token_manager_helpers import managed_tokens

# Class-level registries on State that registering a substate, or installing a
# dynamic route arg, writes into with no removal path.
_STATE_REGISTRIES = (
    "vars",
    "computed_vars",
    "_var_dependencies",
    "_potentially_dirty_states",
    "_always_dirty_computed_vars",
    "_always_dirty_substates",
    "_interval_computed_var_names",
)


def _snapshot_registry(value: Any) -> Any:
    """Copy a registry deeply enough that mutating the original cannot reach it.

    Args:
        value: The registry to copy.

    Returns:
        The copy, or the value itself when it is immutable.
    """
    if isinstance(value, dict):
        return {k: set(v) if isinstance(v, set) else v for k, v in value.items()}
    if isinstance(value, set):
        return set(value)
    return value


def _restore_registry(cls: type[BaseState], name: str, value: Any) -> None:
    """Put a registry back, in place where the container is shared by reference.

    Args:
        cls: The state class to restore on.
        name: The registry name.
        value: The snapshotted value.
    """
    current = getattr(cls, name)
    if isinstance(current, (dict, set)):
        current.clear()
        current.update(value)  # pyright: ignore[reportArgumentType]
    else:
        setattr(cls, name, value)


def _state_tree(cls: type[BaseState]) -> list[type[BaseState]]:
    """The state class and every substate registered under it.

    Args:
        cls: The root of the tree.

    Returns:
        The class followed by its substates, depth first.
    """
    return [cls, *(s for sub in cls.get_substates() for s in _state_tree(sub))]


@pytest.fixture(autouse=True)
def _isolate_state_class_registries(clean_registration_context: RegistrationContext):
    """Undo what a test leaves on state classes that outlive it.

    Defining a substate writes into ``State``'s dependency dicts, and
    ``add_page`` on a dynamic route installs the arg on ``State`` and copies it
    into the ``vars`` of every substate registered at the time -- including
    framework ones like ``OnLoadInternalState``.

    Args:
        clean_registration_context: Requested so this tears down while the
            test's substate registrations are still resolvable.

    Yields:
        None.
    """
    snapshot = {
        name: _snapshot_registry(getattr(State, name)) for name in _STATE_REGISTRIES
    }
    known_vars = set(State.computed_vars)

    yield

    for name in set(State.computed_vars) - known_vars:
        with contextlib.suppress(AttributeError):
            delattr(State, name)
        for cls in _state_tree(State):
            cls.vars.pop(name, None)
    for name, value in snapshot.items():
        _restore_registry(State, name, value)


@pytest.fixture
def _real_base_state_processor_obj() -> BaseStateEventProcessor:
    """A BaseStateEventProcessor with real (unmocked) _rehydrate.

    Returns:
        A fresh BaseStateEventProcessor instance.
    """

    def handle_backend_exception(ex: Exception) -> None:
        formatted_exc = "\n".join(traceback.format_exception(ex))
        pytest.fail(f"Event processor raised an unexpected exception:\n{formatted_exc}")

    return BaseStateEventProcessor(
        backend_exception_handler=handle_backend_exception,
        graceful_shutdown_timeout=2,
    )


@pytest.fixture
def emitted_deltas() -> list[tuple[str, Mapping[str, Mapping[str, Any]]]]:
    """List to capture emitted deltas.

    Returns:
        An empty list for collecting deltas.
    """
    return []


@pytest.fixture
def emitted_events() -> list[tuple[str, tuple[Event, ...]]]:
    """List to capture emitted events.

    Returns:
        An empty list for collecting events.
    """
    return []


@pytest_asyncio.fixture
async def processor_state_manager(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    """The state manager backing the processor.

    Defaults to the in-memory manager. Tests that care about how much of the
    state tree a manager materializes parametrize this indirectly with
    "in_process", "disk" or "redis".

    Args:
        request: pytest request object, whose optional param selects the manager.
        monkeypatch: pytest monkeypatch fixture.
        tmp_path: Per-test directory for the disk manager to persist into.

    Yields:
        The state manager.
    """
    kind = getattr(request, "param", "in_process")
    state_manager: StateManager
    if kind == "redis":
        state_manager = StateManagerRedis(redis=mock_redis())
    elif kind == "disk":
        # Resolved once in __post_init__, and the manager both purges and
        # persists there, so keep it out of the process-wide states directory.
        monkeypatch.setenv(environment.REFLEX_STATES_WORKDIR.name, str(tmp_path))
        state_manager = StateManagerDisk()
    else:
        state_manager = StateManagerMemory()

    yield state_manager

    await state_manager.close()


@pytest.fixture
def real_base_state_processor(
    _real_base_state_processor_obj: BaseStateEventProcessor,
    emitted_deltas: list,
    emitted_events: list,
    clean_registration_context: RegistrationContext,
    processor_state_manager: StateManager,
):
    """A fully wired BaseStateEventProcessor with real _rehydrate.

    Yields the processor (not yet started). The test must use ``async with processor`` to
    control the lifecycle and assert on emitted deltas after stop.

    Args:
        _real_base_state_processor_obj: The unmocked processor instance.
        emitted_deltas: List to capture emitted deltas.
        emitted_events: List to capture emitted events.
        clean_registration_context: Isolated registration context for the test.
        processor_state_manager: The state manager to back the processor.

    Returns:
        The configured but not-yet-started BaseStateEventProcessor.
    """
    clean_registration_context.register_base_state(OnLoadInternalState)
    state_manager = processor_state_manager

    async def emit_delta_impl(  # noqa: RUF029
        token: str, delta: Mapping[str, Mapping[str, Any]]
    ) -> None:
        emitted_deltas.append((token, delta))

    async def emit_event_impl(token: str, *events: Event) -> None:  # noqa: RUF029
        emitted_events.append((token, events))

    root_ctx = EventContext(
        token="",
        state_manager=state_manager,
        enqueue_impl=_real_base_state_processor_obj.enqueue_many,
        emit_delta_impl=emit_delta_impl,
        emit_event_impl=emit_event_impl,
    )
    _real_base_state_processor_obj._set_root_context(root_ctx)

    return _real_base_state_processor_obj


@pytest.fixture
def wired_app(
    app_module_mock,
    real_base_state_processor: BaseStateEventProcessor,
) -> App:
    """An App registered as the app module's app and sharing the processor's state manager.

    Args:
        app_module_mock: The mock app module fixture.
        real_base_state_processor: The unmocked BaseStateEventProcessor.

    Returns:
        The wired App instance.
    """
    app = app_module_mock.app = App()
    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    app._state_manager = root_ctx.state_manager
    # As ``configure`` does: events pass through the app's middleware.
    real_base_state_processor._set_root_context(
        dataclasses.replace(root_ctx, middleware=app)
    )
    return app


async def test_rehydrate_sets_is_hydrated_on_fresh_token(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A non-hydrate event against a fresh token triggers _rehydrate, emitting is_hydrated=True.

    When a token has never been seen before (no router_data on the state),
    and the event is not itself the hydrate event, the processor calls
    _rehydrate which runs State.hydrate. With no on_load events defined,
    hydrate sets is_hydrated=True directly.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """

    class MyState(State):
        @event
        def noop(self):
            pass

    async with real_base_state_processor as processor:
        await processor.enqueue(
            token,
            Event.from_event_type(MyState.noop())[0],
        )
        await processor.join(1)

    state_name = State.get_full_name()
    is_hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER
    hydrated_deltas = [
        d
        for _, d in emitted_deltas
        if state_name in d and d[state_name].get(is_hydrated_key) is True
    ]
    assert len(hydrated_deltas) >= 1, (
        f"Expected at least one delta with is_hydrated=True, got deltas: {emitted_deltas}"
    )


async def test_preprocess_update_routes_frontend_events_to_client(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
):
    """Frontend-only events in a middleware preprocess update reach the client.

    Regression: a blocking middleware (e.g. an auth gate) returns a
    ``StateUpdate`` whose events are frontend specs like ``rx.toast``
    (``_call_function``) or ``rx.redirect`` (``_redirect``). Those have no
    registered backend handler, so they must be emitted to the client instead
    of enqueued on the backend queue (where they raise ``KeyError``).

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture events emitted to the client.
        token: The client token.
    """

    class GatedState(State):
        @event
        def do_thing(self):
            pass

    class BlockingMiddleware(Middleware):
        async def preprocess(self, app, state, event) -> StateUpdate:
            return StateUpdate(
                events=Event.from_event_type([
                    rx.toast("Action not allowed"),
                    rx.redirect("/login"),
                ])
            )

    wired_app.add_middleware(BlockingMiddleware())

    async with real_base_state_processor as p:
        await p.enqueue(token, Event.from_event_type(GatedState.do_thing())[0])
        await p.join(1)

    client_event_names = {e.name for _, events in emitted_events for e in events}
    assert "_call_function" in client_event_names
    assert "_redirect" in client_event_names


async def test_background_event_does_not_discard_concurrent_foreground_write(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A foreground write racing a background task's completion reaches a delta.

    Regression: after dropping the state lock, the background branch passed
    ``root_state`` into ``process_event``, whose trailing ``chain_updates``
    snapshotted dirty vars, suspended (delta resolution / emit), and then ran
    ``_clean()`` -- all unlocked. On a shared state tree (opportunistic
    locking, or the in-memory manager used here) a foreground handler's write
    landing inside that snapshot->clean window was cleaned before any delta
    harvested it: the value never reached the frontend.

    Every step is gate-driven, in both worlds: pre-fix, the background
    task's trailing delta resolution (via the uncached async computed var)
    parks until the foreground handler has written, and the background
    event's future completes strictly after its trailing ``_clean()``; on
    fixed code that future completes without any trailing resolution and
    the foreground handler proceeds immediately.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """
    bg_started = asyncio.Event()
    bg_resolving = asyncio.Event()
    fg_wrote = asyncio.Event()
    hold_resolution = [False]
    bg_future_box: list = []

    class BgRaceState(State):
        victim: str = ""

        @rx.var(cache=False)
        async def window(self) -> int:
            # Uncached: recomputed in every delta. Once armed, the background
            # task's trailing delta resolution parks here until the foreground
            # handler has written -- holding the snapshot->clean window open.
            if hold_resolution[0]:
                bg_resolving.set()
                await fg_wrote.wait()
            return 0

        @event(background=True)
        async def bg(self):
            # Enter the context once so the never-entered compatibility flush
            # (which runs under the lock) stays out of this choreography; arm
            # the gate only afterwards so the context exit resolves unparked.
            async with self:
                pass
            hold_resolution[0] = True
            bg_started.set()

        @event
        async def fg(self):
            # Proceed once the background trailing resolution has taken its
            # snapshot (pre-fix code parks it on fg_wrote), or once the
            # background event has fully completed without one (fixed code).
            waiter = asyncio.ensure_future(bg_resolving.wait())
            await asyncio.wait(
                [waiter, *bg_future_box], return_when=asyncio.FIRST_COMPLETED
            )
            waiter.cancel()
            self.victim = "written"
            fg_wrote.set()
            # Pre-fix, the parked resolution now resumes, emits, and cleans;
            # the background event's future completes strictly after that
            # clean, so awaiting it guarantees the clean landed before this
            # handler's own delta snapshot. On fixed code it is already done.
            await asyncio.wait(bg_future_box)

    # Seed router_data up front so no event triggers _rehydrate (whose
    # full-dict resolution would park on the armed gate before the foreground
    # handler could run) and no event needs to carry router_data of its own.
    assert real_base_state_processor._root_context is not None
    state_manager = real_base_state_processor._root_context.state_manager
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as seed_root:
        seed_root.router_data = {"pathname": "/", "query": {}}
    try:
        async with real_base_state_processor as processor:
            bg_future_box.append(
                await processor.enqueue(
                    token, Event.from_event_type(BgRaceState.bg())[0]
                )
            )
            started = asyncio.ensure_future(bg_started.wait())
            await asyncio.wait([started], timeout=2)
            started.cancel()
            assert bg_started.is_set(), "background handler never started"
            await processor.enqueue(token, Event.from_event_type(BgRaceState.fg())[0])
            await processor.join(5)
    finally:
        # The uncached computed var registered BgRaceState as an always-dirty
        # substate on the shared State class; later tests' state trees don't
        # contain it and would KeyError in get_delta (see reload_state_module).
        State._always_dirty_substates.discard(BgRaceState.get_name())

    state_name = BgRaceState.get_full_name()
    victim_key = "victim" + FIELD_MARKER
    delivered = [
        d[state_name][victim_key]
        for _, d in emitted_deltas
        if state_name in d and d[state_name].get(victim_key) == "written"
    ]
    assert delivered, (
        "The foreground handler's write never reached any delta; it was "
        "cleaned by the background task's unlocked trailing update. Deltas: "
        f"{emitted_deltas}"
    )


def _expire_token(state_manager: StateManager, token: str) -> None:
    """Drop every state stored for a token, as its expiration would.

    Args:
        state_manager: The memory or redis state manager holding the token.
        token: The client token to expire.
    """
    if isinstance(state_manager, StateManagerMemory):
        state_manager._purge_token(BaseStateToken(ident=token, cls=State))
        return
    assert isinstance(state_manager, StateManagerRedis)
    keys = state_manager.redis._internals["keys"]  # pyright: ignore[reportAttributeAccessIssue]
    for key in [key for key in keys if key.startswith(token.encode())]:
        del keys[key]


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_background_task_rehydrates_state_tree_expired_while_unlocked(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A background task re-entering an expired tree sends the full recreated state.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """
    waiting = asyncio.Event()
    release = asyncio.Event()

    class ExpiryState(State):
        value: int = 0

        @event(background=True)
        async def bg(self):
            waiting.set()
            await release.wait()
            async with self:
                self.value = 100

    class ExpiryChildState(ExpiryState):
        child: int = 0

        @event
        def set_child(self):
            self.child = 13

    router_data = {
        RouteVar.PATH: "/post/[pid]",
        RouteVar.ORIGIN: "/post/abc",
        RouteVar.QUERY: {"pid": "abc"},
        RouteVar.CLIENT_TOKEN: token,
    }

    set_child, bg = (
        Event.from_event_type(spec, router_data=router_data)[0]
        for spec in (ExpiryChildState.set_child(), ExpiryState.bg())
    )
    assert real_base_state_processor._root_context is not None
    state_manager = real_base_state_processor._root_context.state_manager
    if isinstance(state_manager, StateManagerRedis):
        # Oplock keeps the tree cached in the process, so deleting keys does not expire it.
        state_manager._oplock_enabled = False
    async with real_base_state_processor as processor:
        await (await processor.enqueue(token, set_child))
        await processor.enqueue(token, bg)
        await asyncio.wait_for(waiting.wait(), timeout=2)
        _expire_token(state_manager, token)
        emitted_deltas.clear()
        release.set()
        await processor.join(5)

    root_name = State.get_full_name()
    child_name = ExpiryChildState.get_full_name()
    is_hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER
    snapshots = [d for _, d in emitted_deltas if child_name in d]
    assert snapshots, f"The expired child state was never resent: {emitted_deltas}"
    snapshot = snapshots[0]
    # Not hydrated, so the browser does not overwrite its client storage.
    assert snapshot[root_name][is_hydrated_key] is False
    assert snapshot[child_name]["child" + FIELD_MARKER] == 0
    # Routeless: the client's next event sets its current page.
    page = snapshot[root_name][constants.ROUTER_PAGE + FIELD_MARKER]
    assert page.raw_path == ""
    assert emitted_deltas[-1][1][ExpiryState.get_full_name()] == {
        "value" + FIELD_MARKER: 100
    }


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_background_rehydrate_does_not_load_the_route_the_client_left(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A tree that expires during a background task does not reload the task's old page.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    waiting = asyncio.Event()
    release = asyncio.Event()

    class LeftPageState(State):
        loaded: list[str] = []

        @event
        def load_a(self):
            self.loaded = [*self.loaded, "a"]

        @event
        def load_b(self):
            self.loaded = [*self.loaded, "b"]

        @event
        def ping(self):
            pass

        @event(background=True)
        async def bg(self):
            waiting.set()
            await release.wait()
            async with self:
                pass

    wired_app.add_page(
        lambda: rx.text("a"), route="/page-a", on_load=LeftPageState.load_a
    )
    wired_app.add_page(
        lambda: rx.text("b"), route="/page-b", on_load=LeftPageState.load_b
    )
    assert real_base_state_processor._root_context is not None
    state_manager = real_base_state_processor._root_context.state_manager
    if isinstance(state_manager, StateManagerRedis):
        # Oplock keeps the tree cached in the process, so deleting keys does not expire it.
        state_manager._oplock_enabled = False

    async with real_base_state_processor as processor:
        await processor.enqueue(
            token, _client_event(LeftPageState.bg(), _view("/page-a"))
        )
        await asyncio.wait_for(waiting.wait(), timeout=2)
        # The client moves to /page-b, then the tree expires.
        await _send(
            processor, token, _client_event(LeftPageState.ping(), _view("/page-b"))
        )
        _expire_token(state_manager, token)
        release.set()
        await processor.join(5)
        # The client's next event on /page-b.
        await _send(
            processor, token, _client_event(LeftPageState.ping(), _view("/page-b"))
        )

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(LeftPageState)).loaded == ["b"], (
            "the background rehydrate loaded the route the client had left"
        )
        assert root.router.url.path == "/page-b"


async def test_background_yield_inside_context_flushes_delta_before_event(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A yield inside ``async with self`` emits the delta before the event.

    A background generator suspended at a yield inside its proxy context
    still holds the state lock, so flushing the delta there is safe and
    preserves the documented ordering: frontend events are processed with
    the latest state. Only yields outside the context (no lock) must skip
    the flush.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    timeline: list[tuple[str, Any]] = []
    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None

    async def record_delta(tok: str, delta: Mapping[str, Mapping[str, Any]]) -> None:  # noqa: RUF029
        timeline.append(("delta", delta))

    async def record_event(tok: str, *events: Event) -> None:  # noqa: RUF029
        timeline.append(("event", tuple(ev.name for ev in events)))

    real_base_state_processor._set_root_context(
        dataclasses.replace(
            root_ctx, emit_delta_impl=record_delta, emit_event_impl=record_event
        )
    )

    class BgYieldOrderState(State):
        marker: str = ""

        @event(background=True)
        async def bg_yield(self):
            async with self:
                self.marker = "set"
                yield rx.call_script("void 0")

    state_manager = root_ctx.state_manager
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as seed_root:
        seed_root.router_data = {"pathname": "/", "query": {}}

    async with real_base_state_processor as processor:
        await processor.enqueue(
            token, Event.from_event_type(BgYieldOrderState.bg_yield())[0]
        )
        await processor.join(5)

    state_name = BgYieldOrderState.get_full_name()
    marker_key = "marker" + FIELD_MARKER
    delta_index = next(
        (
            index
            for index, (kind, payload) in enumerate(timeline)
            if kind == "delta" and payload.get(state_name, {}).get(marker_key) == "set"
        ),
        None,
    )
    event_index = next(
        (
            index
            for index, (kind, payload) in enumerate(timeline)
            if kind == "event" and "_call_script" in payload
        ),
        None,
    )
    assert delta_index is not None, f"marker delta never emitted: {timeline}"
    assert event_index is not None, f"yielded event never emitted: {timeline}"
    assert delta_index < event_index, (
        "The yielded frontend event was emitted before the delta for the "
        f"mutation made in the same proxy context: {timeline}"
    )


async def test_background_event_without_context_still_flushes_a_delta(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A background handler with no ``async with self`` still flushes a delta.

    Backward compatibility: before the unlocked trailing flush was removed,
    every background event emitted a delta, which is what refreshed uncached
    computed vars for apps driving re-renders off a bare background tick.
    That flush now runs under the state lock instead of disappearing.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """

    class NoContextBgState(State):
        @rx.var(cache=False)
        def beat(self) -> int:
            return 7

        @event(background=True)
        async def bg(self):
            pass

    assert real_base_state_processor._root_context is not None
    state_manager = real_base_state_processor._root_context.state_manager
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as seed_root:
        seed_root.router_data = {"pathname": "/", "query": {}}

    try:
        async with real_base_state_processor as processor:
            await processor.enqueue(
                token, Event.from_event_type(NoContextBgState.bg())[0]
            )
            await processor.join(5)
    finally:
        State._always_dirty_substates.discard(NoContextBgState.get_name())

    state_name = NoContextBgState.get_full_name()
    beat_key = "beat" + FIELD_MARKER
    assert any(d.get(state_name, {}).get(beat_key) == 7 for _, d in emitted_deltas), (
        f"no delta refreshed the uncached var: {emitted_deltas}"
    )


@pytest.mark.parametrize("mode", ["dropped", "replaced"])
@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "disk"], indirect=True
)
async def test_filtered_async_var_is_delivered_after_release(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    mode: str,
    monkeypatch: pytest.MonkeyPatch,
    recwarn: pytest.WarningsRecorder,
):
    """Events can withhold an async var then deliver it without leaking coroutines.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked event processor.
        emitted_deltas: Deltas emitted by the event processor.
        token: The client token.
        mode: Whether the filter drops the value or replaces it with a placeholder.
        monkeypatch: Pytest monkeypatch fixture.
        recwarn: Fixture capturing warnings from withheld coroutines.
    """

    class FilteredAsyncState(State):
        n: int = 0
        _withhold: bool = True

        @rx.var(cache=False)
        async def secret(self) -> str:
            """Return the current secret.

            Returns:
                The secret derived from the current state.
            """
            await asyncio.sleep(0)
            return f"secret-{self.n}"

        @event
        def update(self, n: int, withhold: bool):
            """Set the value and whether its computed secret may be delivered.

            Args:
                n: The new value.
                withhold: Whether to filter out the secret.
            """
            self.n = n
            self._withhold = withhold

    state_name = FilteredAsyncState.get_full_name()
    key = "secret" + FIELD_MARKER
    original_get_delta = BaseState.get_delta

    def filtered_get_delta(self: FilteredAsyncState) -> rx.state.Delta:
        """Filter a secret before the processor resolves its coroutine.

        Args:
            self: The state whose delta is being filtered.

        Returns:
            The filtered delta.
        """
        delta = original_get_delta(self)
        if self._withhold and key in delta.get(state_name, {}):
            value = delta[state_name].pop(key)
            assert inspect.iscoroutine(value)
            value.close()
            if mode == "replaced":
                delta[state_name][key] = "anon"
        return delta

    monkeypatch.setattr(FilteredAsyncState, "get_delta", filtered_get_delta)
    async with _read_back(real_base_state_processor, token) as root:
        root.router_data = {"pathname": "/", "query": {}}

    async with real_base_state_processor as processor:
        for n, withhold, expected in [
            (1, True, ["anon"] if mode == "replaced" else []),
            (1, False, ["secret-1"]),
            (1, False, []),
            (2, True, ["anon"] if mode == "replaced" else []),
            (1, False, ["secret-1"] if mode == "replaced" else []),
        ]:
            emitted_deltas.clear()
            await _send(
                processor,
                token,
                Event.from_event_type(FilteredAsyncState.update(n, withhold))[0],
            )
            assert [
                delta[state_name][key]
                for _, delta in emitted_deltas
                if key in delta.get(state_name, {})
            ] == expected

    gc.collect()
    assert not [warning for warning in recwarn if warning.category is RuntimeWarning]


async def test_background_event_raising_without_context_still_flushes_a_delta(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A background handler that raises before ``async with self`` still flushes.

    Regression: the compatibility flush for handlers that never enter their
    proxy context ran only after a normal return, so a raising handler
    propagated the exception before the flush and no delta was emitted --
    unlike every non-raising no-context background handler. The flush now
    runs in a finally, and the exception still reaches the backend
    exception handler afterwards.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """
    handled: list[Exception] = []

    class RaisingBgState(State):
        @rx.var(cache=False)
        def beat(self) -> int:
            return 11

        @event(background=True)
        async def bg_raises(self):
            msg = "boom"
            raise RuntimeError(msg)

    real_base_state_processor.backend_exception_handler = handled.append

    assert real_base_state_processor._root_context is not None
    state_manager = real_base_state_processor._root_context.state_manager
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as seed_root:
        seed_root.router_data = {"pathname": "/", "query": {}}

    try:
        async with real_base_state_processor as processor:
            await processor.enqueue(
                token, Event.from_event_type(RaisingBgState.bg_raises())[0]
            )
            await processor.join(5)
    finally:
        State._always_dirty_substates.discard(RaisingBgState.get_name())

    state_name = RaisingBgState.get_full_name()
    beat_key = "beat" + FIELD_MARKER
    assert any(d.get(state_name, {}).get(beat_key) == 11 for _, d in emitted_deltas), (
        f"no delta refreshed the uncached var after the handler raised: {emitted_deltas}"
    )
    assert [type(ex) for ex in handled] == [RuntimeError], (
        f"the handler's exception did not reach the backend handler: {handled}"
    )


async def test_background_event_failing_to_enter_still_flushes_a_delta(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """A background handler whose ``async with self`` fails to reload still flushes.

    Regression: the lock taken to enter counted as entered before the tree
    was reloaded, so when reloading failed, the fallback flush was skipped
    although the handler never entered.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """
    entering: list[bool] = []
    handled: list[Exception] = []

    class FailedEnterBgState(State):
        @rx.var(cache=False)
        def beat(self) -> int:
            return 13

        @event(background=True)
        async def bg(self):
            entering.append(True)
            async with self:
                pass

    original_get_state = BaseState.get_state

    async def get_state_failing_to_enter(self, state_cls):
        if entering and len(entering) == 1:
            entering.append(False)
            msg = "reload failed"
            raise RuntimeError(msg)
        return await original_get_state(self, state_cls)

    monkeypatch.setattr(BaseState, "get_state", get_state_failing_to_enter)
    real_base_state_processor.backend_exception_handler = handled.append

    assert real_base_state_processor._root_context is not None
    state_manager = real_base_state_processor._root_context.state_manager
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as seed_root:
        seed_root.router_data = {"pathname": "/", "query": {}}

    try:
        async with real_base_state_processor as processor:
            await processor.enqueue(
                token, Event.from_event_type(FailedEnterBgState.bg())[0]
            )
            await processor.join(5)
    finally:
        State._always_dirty_substates.discard(FailedEnterBgState.get_name())

    assert [type(ex) for ex in handled] == [RuntimeError]
    state_name = FailedEnterBgState.get_full_name()
    beat_key = "beat" + FIELD_MARKER
    assert any(d.get(state_name, {}).get(beat_key) == 13 for _, d in emitted_deltas), (
        f"no delta refreshed the uncached var after entering failed: {emitted_deltas}"
    )


async def test_background_flush_failure_does_not_mask_handler_exception(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    caplog: pytest.LogCaptureFixture,
):
    """A failing compat flush must not replace a raised handler's exception.

    Regression: with the flush running after the handler raised, a flush
    failure (e.g. an uncached computed var throwing during delta
    resolution) replaced the handler's exception, so the backend exception
    handler received the flush error instead of the actionable application
    error. The flush failure is now logged and the handler's exception
    still propagates.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        caplog: Fixture capturing log records.
    """
    handled: list[Exception] = []
    handler_ran: list[bool] = []

    class MaskingBgState(State):
        @rx.var(cache=False)
        def beat(self) -> int:
            if handler_ran:
                msg = "flush boom"
                raise ValueError(msg)
            return 13

        @event(background=True)
        async def bg_raises(self):
            handler_ran.append(True)
            msg = "boom"
            raise RuntimeError(msg)

    real_base_state_processor.backend_exception_handler = handled.append

    assert real_base_state_processor._root_context is not None
    state_manager = real_base_state_processor._root_context.state_manager
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as seed_root:
        seed_root.router_data = {"pathname": "/", "query": {}}

    try:
        async with real_base_state_processor as processor:
            await processor.enqueue(
                token, Event.from_event_type(MaskingBgState.bg_raises())[0]
            )
            with caplog.at_level(
                logging.ERROR, logger="reflex_base.event.processor.base_state_processor"
            ):
                await processor.join(5)
    finally:
        State._always_dirty_substates.discard(MaskingBgState.get_name())

    assert [type(ex) for ex in handled] == [RuntimeError], (
        f"the flush failure masked the handler's exception: {handled}"
    )
    assert any(
        record.exc_info and record.exc_info[0] is ValueError
        for record in caplog.records
    ), f"the flush failure was not logged: {caplog.records}"


@pytest.mark.parametrize("processor_state_manager", ["redis"], indirect=True)
async def test_background_event_releases_the_dispatch_state_tree(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A suspended background handler does not keep the dispatch-time tree alive.

    Regression: after dropping the state lock, ``_execute_event`` kept the
    tree it loaded under that lock referenced from its frame locals for as
    long as the background handler ran. With a manager that loads a fresh
    tree for every lock, like redis, each running background task pinned an
    extra copy of the session's state. Once the handler has entered
    ``async with self``, its state belongs to the tree loaded there, and nothing
    should reference the dispatch-time one anymore.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    dispatch_root: list[weakref.ref[BaseState]] = []
    ticked = asyncio.Event()
    resume = asyncio.Event()

    class RetainingBgState(State):
        @event(background=True)
        async def bg(self):
            dispatch_root.append(weakref.ref(self._get_root_state()))
            async with self:
                pass
            ticked.set()
            await resume.wait()

    assert real_base_state_processor._root_context is not None
    state_manager = real_base_state_processor._root_context.state_manager
    assert isinstance(state_manager, StateManagerRedis)
    # Oplock serves every lock from one cached tree, so there is no second tree.
    state_manager._oplock_enabled = False
    async with state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as seed_root:
        seed_root.router_data = {"pathname": "/", "query": {}}

    async with real_base_state_processor as processor:
        await processor.enqueue(token, Event.from_event_type(RetainingBgState.bg())[0])
        await asyncio.wait_for(ticked.wait(), timeout=5)
        gc.collect()
        retained = dispatch_root[0]() is not None
        resume.set()
        await processor.join(5)

    assert not retained, (
        "the dispatch-time state tree stayed referenced while the background "
        "handler was suspended outside `async with self`"
    )


async def test_chained_event_keeps_originating_router_data(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A yielded event resolves route args against the view that produced it.

    Regression: chained events were created with no ``router_data``, and the
    processor only refreshes ``state.router`` when an event carries some. A
    chained event therefore read whichever router the last client-sent event
    happened to leave on the root state. A loader that yields the real loader
    (a common on_load shape) could see another page's route, and a route arg
    would read as "" on a page whose URL clearly names one.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    item_view = {
        "pathname": "/item/[item_id]",
        "asPath": "/item/abc",
        "query": {"item_id": "abc"},
    }
    other_view = {"pathname": "/other", "asPath": "/other", "query": {}}

    # Ordered by a barrier, not sleeps: were `touch` to land second, `note`
    # would read the view it wanted anyway and the test would prove nothing.
    router_moved = asyncio.Event()

    class RouterState(State):
        seen: list[str] = []

        @event
        def note(self):
            item_id = self.router._page.params.get("item_id", "")
            self.seen = [*self.seen, f"{self.router.url.path}|{item_id}"]

        @event
        def touch(self):
            """A client-sent event on another page; it moves the shared router.

            The processor assigns `state.router` before the handler body runs,
            so by here the move has happened.
            """
            router_moved.set()

        @event(background=True)
        async def outer(self):
            async with asyncio.timeout(5):
                await router_moved.wait()
            yield RouterState.note

    def client_event(spec, router_data: dict[str, Any]) -> Event:
        return dataclasses.replace(
            Event.from_event_type(spec)[0], router_data=router_data
        )

    async with real_base_state_processor as processor:
        await processor.enqueue(token, client_event(RouterState.outer(), item_view))
        await processor.enqueue(token, client_event(RouterState.touch(), other_view))
        await processor.join(10)

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(RouterState)).seen == ["/item/abc|abc"]


async def test_handler_chains_a_tuple_of_events(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A handler can return or yield its chained events as a tuple.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class TupleState(State):
        log: list[str] = []

        @event
        def add(self, tag: str):
            self.log = [*self.log, tag]

        @event
        def returns(self):
            return TupleState.add("r1"), TupleState.add("r2")

        @event
        def yields(self):
            yield TupleState.add("y1"), TupleState.add("y2")

    async with real_base_state_processor as processor:
        await processor.enqueue(token, Event.from_event_type(TupleState.returns())[0])
        await processor.join(5)
        await processor.enqueue(token, Event.from_event_type(TupleState.yields())[0])
        await processor.join(5)

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(TupleState)).log == ["r1", "r2", "y1", "y2"]


async def test_ensure_locked_returns_a_root_only_while_the_lock_is_held(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """ensure_locked passes a locked root through and refuses everything else.

    Foreground callers hand in the root they locked, and a background handler
    inside ``async with self`` holds the lock through its event context; a
    state outside of the lock has nothing safe to flush.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    from reflex_base.event.processor.base_state_processor import ensure_locked

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    ctx = root_ctx.fork(token=token)
    EventContext.set(ctx)
    state_token = BaseStateToken(ident=token, cls=OnLoadInternalState)
    root = await root_ctx.state_manager.get_state(state_token)
    substate = await root.get_state(OnLoadInternalState)

    assert ensure_locked(substate, root) is root
    assert ensure_locked(substate, None) is None
    async with ctx.modify_state(state_token) as locked_root:
        locked_substate = await locked_root.get_state(OnLoadInternalState)
        assert ensure_locked(locked_substate, None) is locked_root
    assert ensure_locked(locked_substate, None) is None


async def test_failed_context_enter_does_not_mark_the_state_entered(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A background state whose enter failed still gets the compatibility flush.

    The entered flag means "a context opened whose exit will flush". If
    ``__aenter__`` raises before that and the handler swallows it, the
    processor must still run the locked fallback flush, or preamble dirty
    vars like router_data would never reach a delta.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    ctx = root_ctx.fork(token=token)
    EventContext.set(ctx)
    root = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    # As loaded by an event whose lock was released since.
    root._event_context = ctx
    substate = await root.get_state(OnLoadInternalState)

    def raise_on_modify(*args, **kwargs):
        msg = "state manager unavailable"
        raise RuntimeError(msg)

    original = root_ctx.state_manager.modify_state_with_links
    object.__setattr__(
        root_ctx.state_manager, "modify_state_with_links", raise_on_modify
    )
    try:
        with pytest.raises(RuntimeError, match="state manager unavailable"):
            async with substate:
                pass
    finally:
        object.__setattr__(root_ctx.state_manager, "modify_state_with_links", original)

    assert not ctx.state_locks.entered
    assert not ctx.state_locks.entered_states


def _client_event(spec: Any, router_data: dict[str, Any]) -> Event:
    """Build an event the way the socket layer delivers one: carrying router_data.

    Args:
        spec: The event spec to build the event from.
        router_data: The router data the client sent the event with.

    Returns:
        The event.
    """
    return dataclasses.replace(Event.from_event_type(spec)[0], router_data=router_data)


def _view(path: str, as_path: str | None = None, **query: str) -> dict[str, Any]:
    """The router_data the socket layer builds for a page view.

    ``pathname`` is the matched route (``/item/[item_id]``) and ``asPath`` the
    URL the client is actually on (``/item/abc``); see
    ``EventNamespace.on_event``.

    Args:
        path: The matched route.
        as_path: The client's URL, defaulting to the matched route.
        query: The route and query params for the view.

    Returns:
        A router_data dict.
    """
    return {
        RouteVar.PATH: path,
        RouteVar.ORIGIN: as_path if as_path is not None else path,
        RouteVar.QUERY: query,
    }


@contextlib.asynccontextmanager
async def _read_back(processor: BaseStateEventProcessor, token: str):
    """Read the token's final state through the lock.

    ``StateManagerRedis.get_state`` goes straight to redis, which under
    opportunistic locking has not yet seen the writes still held in the
    lease's cached copy.

    Args:
        processor: The processor whose state manager holds the token.
        token: The client token.

    Yields:
        The root state.
    """
    root_ctx = processor._root_context
    assert root_ctx is not None
    async with root_ctx.state_manager.modify_state(
        BaseStateToken(ident=token, cls=State)
    ) as root:
        yield root


async def _send(
    processor: BaseStateEventProcessor, token: str, ev: Event, timeout: float = 10
) -> None:
    """Enqueue an event and wait for it and everything it chains.

    ``processor.join()`` only drains the queue, which can empty between an
    event finishing and the events it chained being put on it, so the on_load
    chain these tests are about is not covered by it.

    Args:
        processor: The processor to enqueue against.
        token: The client token.
        ev: The event to enqueue.
        timeout: Seconds to wait for the chain to finish.
    """
    future = await processor.enqueue(token, ev)
    await asyncio.wait_for(future.wait_all(), timeout=timeout)


def _held_for_hydrate(
    monkeypatch: pytest.MonkeyPatch, processor: BaseStateEventProcessor, count: int
) -> asyncio.Event:
    """Signal once a number of client events wait for their client's hydrate.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        processor: The processor holding the events.
        count: The number of waiting events to signal at.

    Returns:
        An event set once ``count`` events wait.
    """
    held = asyncio.Event()
    await_client_hydrate = processor._await_client_hydrate

    waiting_ids: set[str] = set()

    async def counting(
        entry: EventQueueEntry, registered_handler: RegisteredEventHandler
    ) -> bool:
        if (
            entry.ctx.token in processor._connected_clients
            and entry.ctx.txid in waiting_ids
        ):
            assert entry._from_client
        waits = await await_client_hydrate(entry, registered_handler)
        if waits:
            waiting_ids.add(entry.ctx.txid)
        if sum(map(len, processor._awaiting_hydrate.values())) >= count:
            held.set()
        return waits

    monkeypatch.setattr(processor, "_await_client_hydrate", counting)
    return held


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "disk", "redis"], indirect=True
)
async def test_rehydrate_runs_on_load_for_the_incoming_events_route(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """The compatibility rehydrate loads the page the event came from.

    Once a token's state has expired, the next event arrives against a fresh
    tree with no ``router_data`` and the processor rehydrates it before running
    the handler. ``on_load`` is page dependent, so that rehydrate has to
    resolve the route from the event that triggered it: anything else runs
    another page's loader, or the 404 loader, against a client that is plainly
    somewhere else.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class RouteLoadState(State):
        loaded: list[str] = []

        @event
        def load_a(self):
            self.loaded = [*self.loaded, "a"]

        @event
        def load_b(self):
            self.loaded = [*self.loaded, "b"]

        @event
        def load_404(self):
            self.loaded = [*self.loaded, "404"]

        @event
        def ping(self):
            pass

    wired_app.add_page(
        lambda: rx.text("a"), route="/page-a", on_load=RouteLoadState.load_a
    )
    wired_app.add_page(
        lambda: rx.text("b"), route="/page-b", on_load=RouteLoadState.load_b
    )
    wired_app.add_page(
        lambda: rx.text("404"), route="/404", on_load=RouteLoadState.load_404
    )

    async with real_base_state_processor as processor:
        await _send(
            processor, token, _client_event(RouteLoadState.ping(), _view("/page-b"))
        )

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(RouteLoadState)).loaded == ["b"], (
            "the rehydrate ran a loader for a page the event did not come from"
        )
        assert root.router.url.path == "/page-b"
        assert (await root.get_state(State)).is_hydrated is True


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_superseded_handler_preserves_yielded_state(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    processor_state_manager: StateManager,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A replacement handler keeps writes already yielded by its cancelled predecessor.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked event processor.
        processor_state_manager: The state manager backing the processor.
        emitted_deltas: The deltas sent by the processor.
        token: The client token.
    """
    if isinstance(processor_state_manager, StateManagerRedis):
        processor_state_manager._oplock_enabled = False
    started = asyncio.Event()

    class RefreshState(State):
        """Track writes from superseding foreground handlers."""

        entries: list[str] = []

        @event(supersedes=True)
        async def refresh(self, tag: str):
            """Record work before yielding and after completion or cancellation.

            Args:
                tag: The invocation to record.

            Yields:
                The state update before waiting.
            """
            self.entries = [*self.entries, f"{tag}:start"]
            yield
            if tag == "A":
                started.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    self.entries = [*self.entries, f"{tag}:cancelled"]
                    raise
            self.entries = [*self.entries, f"{tag}:done"]

    wired_app.add_page(lambda: rx.text("refresh"), route="/")
    async with real_base_state_processor as processor:
        first = await processor.enqueue(
            token, _client_event(RefreshState.refresh("A"), _view("/"))
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        await _send(
            processor, token, _client_event(RefreshState.refresh("B"), _view("/"))
        )
        assert first.done()

    expected = ["A:start", "A:cancelled", "B:start", "B:done"]
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(RefreshState)).entries == expected
    entry_deltas = [
        fields["entries" + FIELD_MARKER]
        for _, delta in emitted_deltas
        if "entries" + FIELD_MARKER
        in (fields := delta.get(RefreshState.get_full_name(), {}))
    ]
    assert ["A:start"] in entry_deltas
    assert entry_deltas[-1] == expected


@pytest.mark.parametrize("outcome", ["cancelled", "raised"])
@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "disk", "redis"], indirect=True
)
async def test_failed_handler_emits_writes_after_last_yield(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    processor_state_manager: StateManager,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    outcome: str,
):
    """A cancelled or failing handler sends the writes it made after its last yield.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked event processor.
        processor_state_manager: The state manager backing the processor.
        emitted_deltas: The deltas sent by the processor.
        token: The client token.
        outcome: Whether the handler is cancelled or raises.
    """
    started = asyncio.Event()

    class CleanupState(State):
        """Write a var only after the handler's last yield."""

        cleanup: str = ""

        @event
        async def run(self):
            """Yield, then write in cleanup when cancelled or failing.

            Yields:
                The state update before waiting.

            Raises:
                RuntimeError: When the handler is set to fail.
            """
            yield
            if outcome == "raised":
                self.cleanup = "raised"
                msg = "handler failed"
                raise RuntimeError(msg)
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.cleanup = "cancelled"
                raise

    handled: list[Exception] = []
    real_base_state_processor.backend_exception_handler = handled.append
    wired_app.add_page(lambda: rx.text("cleanup"), route="/")
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, _client_event(CleanupState.run(), _view("/"))
        )
        if outcome == "cancelled":
            await asyncio.wait_for(started.wait(), timeout=5)
            future.cancel()
        with contextlib.suppress(BaseException):
            await asyncio.wait_for(future.wait_all(), timeout=5)

    field = "cleanup" + FIELD_MARKER
    sent = [
        fields[field]
        for _, delta in emitted_deltas
        if field in (fields := delta.get(CleanupState.get_full_name(), {}))
    ]
    assert sent[-1] == outcome
    # The handler's own exception is reported, not one from the flush.
    assert [str(ex) for ex in handled] == (
        ["handler failed"] if outcome == "raised" else []
    )


async def test_failed_handler_flush_error_keeps_handler_exception(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    caplog: pytest.LogCaptureFixture,
):
    """A failing flush is logged and the handler's own exception is reported.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked event processor.
        token: The client token.
        caplog: The pytest log capture fixture.
    """

    class FlushErrorState(State):
        """Fail the delta computation once the handler wrote its cleanup."""

        cleanup: str = ""

        @rx.var
        def checked(self) -> str:
            """Raise once cleanup is set.

            Returns:
                The cleanup value.

            Raises:
                ValueError: When cleanup is set.
            """
            if self.cleanup:
                msg = "delta failed"
                raise ValueError(msg)
            return self.cleanup

        @event
        def run(self):
            """Write cleanup, then fail.

            Raises:
                RuntimeError: Always.
            """
            self.cleanup = "raised"
            msg = "handler failed"
            raise RuntimeError(msg)

    handled: list[Exception] = []
    real_base_state_processor.backend_exception_handler = handled.append
    wired_app.add_page(lambda: rx.text("flush"), route="/")
    with caplog.at_level(logging.ERROR):
        async with real_base_state_processor as processor:
            future = await processor.enqueue(
                token, _client_event(FlushErrorState.run(), _view("/"))
            )
            with contextlib.suppress(RuntimeError):
                await asyncio.wait_for(future.wait_all(), timeout=5)

    assert [str(ex) for ex in handled] == ["handler failed"]
    assert any(
        "Error flushing delta after handler" in record.getMessage()
        and "delta failed" in (record.exc_text or "")
        for record in caplog.records
    )


async def test_failed_delta_is_not_flushed_again(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    caplog: pytest.LogCaptureFixture,
):
    """A handler whose own delta fails reports that error once, without a flush.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked event processor.
        token: The client token.
        caplog: The pytest log capture fixture.
    """

    class DeltaErrorState(State):
        """Fail every delta once tripped, through an uncached var."""

        trip: bool = False

        @rx.var(cache=False)
        def boom(self) -> str:
            """Raise once tripped.

            Returns:
                A constant while not tripped.

            Raises:
                ValueError: When tripped.
            """
            if self.trip:
                msg = "delta failed"
                raise ValueError(msg)
            return "ok"

        @event
        def run(self):
            """Trip the var, so the handler's own delta fails."""
            self.trip = True

    handled: list[Exception] = []
    real_base_state_processor.backend_exception_handler = handled.append
    wired_app.add_page(lambda: rx.text("delta"), route="/")
    with caplog.at_level(logging.ERROR):
        async with real_base_state_processor as processor:
            future = await processor.enqueue(
                token, _client_event(DeltaErrorState.run(), _view("/"))
            )
            with contextlib.suppress(ValueError):
                await asyncio.wait_for(future.wait_all(), timeout=5)

    assert [str(ex) for ex in handled] == ["delta failed"]
    assert not [
        record
        for record in caplog.records
        if "Error flushing delta after handler" in record.getMessage()
    ]


async def test_rehydrate_after_expiry_does_not_reload_the_previous_route(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A state that expired on one page rehydrates against the client's new page.

    The client navigates from ``/page-a`` to ``/page-b`` while the backend
    drops the token's state. The next event carries the ``/page-b`` view, so
    the rehydrate it triggers must not resurrect ``/page-a``'s loader from
    whatever the previous event left behind.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class ExpiredLoadState(State):
        loaded: list[str] = []

        @event
        def load_a(self):
            self.loaded = [*self.loaded, "a"]

        @event
        def load_b(self):
            self.loaded = [*self.loaded, "b"]

        @event
        def ping(self):
            pass

    wired_app.add_page(
        lambda: rx.text("a"), route="/page-a", on_load=ExpiredLoadState.load_a
    )
    wired_app.add_page(
        lambda: rx.text("b"), route="/page-b", on_load=ExpiredLoadState.load_b
    )

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state_manager = root_ctx.state_manager

    async with real_base_state_processor as processor:
        # A first event settles the state on /page-a.
        await _send(
            processor, token, _client_event(ExpiredLoadState.ping(), _view("/page-a"))
        )
        # The token's state expires out from under the still-connected client.
        # Only the in-memory manager is driven here; expiry is a manager
        # concern, and what it leaves the processor with -- a fresh tree for a
        # known token -- is what the other managers are exercised on above.
        assert isinstance(state_manager, StateManagerMemory)
        state_manager.states.pop(token)
        # The client, now on /page-b, sends the next event.
        await _send(
            processor, token, _client_event(ExpiredLoadState.ping(), _view("/page-b"))
        )

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(ExpiredLoadState)).loaded == ["b"], (
            "the post-expiry rehydrate loaded the route the client had left"
        )
        assert root.router.url.path == "/page-b"


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "disk", "redis"], indirect=True
)
async def test_rehydrate_resolves_dynamic_route_args_of_the_incoming_event(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A rehydrated dynamic page loads with the event's own route args.

    The loader for ``/item/[item_id]`` is useless without ``item_id``: the
    rehydrate has to seed ``router`` from the incoming event before chaining
    ``on_load``, or the loader reads an empty arg on a URL that plainly names
    one.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class DynamicLoadState(State):
        seen: list[str] = []

        @event
        def load_item(self):
            item_id = self.item_id  # pyright: ignore[reportAttributeAccessIssue]
            self.seen = [*self.seen, f"{self.router.url.path}|{item_id}"]

        @event
        def ping(self):
            pass

    wired_app.add_page(
        lambda: rx.text("item"),
        route="/item/[item_id]",
        on_load=DynamicLoadState.load_item,
    )
    wired_app.add_page(
        lambda: rx.text("other"), route="/other", on_load=DynamicLoadState.load_item
    )

    async with real_base_state_processor as processor:
        await _send(
            processor,
            token,
            _client_event(
                DynamicLoadState.ping(),
                _view("/item/[item_id]", "/item/abc", item_id="abc"),
            ),
        )

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(DynamicLoadState)).seen == ["/item/abc|abc"]


@pytest.mark.parametrize(
    "router_data",
    [{}, {RouteVar.BACKEND_URL: "https://app.example.com/"}],
    ids=["backend-initiated", "upload"],
)
async def test_event_without_router_data_hydrates_once_without_loaders(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    router_data: dict[str, str],
):
    """A backend-initiated event hydrates an expired state, but only once.

    Regression: the rehydrate ran ``on_load_internal`` against the empty
    route, whose loaders (the 404 ones) chained events that carried no
    ``router_data`` either and rehydrated again, fanning out until the queue
    was shut down. Nothing sets ``router_data`` on this path, so the rehydrate
    also has to stop repeating itself. An upload's event carries the backend
    url but no page either, so it is just as routeless.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
        router_data: The event's router data, without a page.
    """

    class BackendPushState(State):
        loaded: list[str] = []

        @event
        def load_index(self):
            self.loaded = [*self.loaded, "index"]

        @event
        def load_404(self):
            self.loaded = [*self.loaded, "404"]

        @event
        def ping(self):
            pass

    wired_app.add_page(
        lambda: rx.text("i"), route="/", on_load=BackendPushState.load_index
    )
    wired_app.add_page(
        lambda: rx.text("404"), route="/404", on_load=BackendPushState.load_404
    )

    async with real_base_state_processor as processor:
        # join, not the event's future: pre-fix the fan-out outruns wait_all.
        for _ in range(2):
            await processor.enqueue(
                token,
                Event.from_event_type(BackendPushState.ping(), router_data=router_data)[
                    0
                ],
            )
            await processor.join(1)

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(BackendPushState)).loaded == []
        assert (await root.get_state(State)).is_hydrated is True

    state_name = State.get_full_name()
    is_hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER
    hydrate_deltas = [
        d
        for _, d in emitted_deltas
        if d.get(state_name, {}).get(is_hydrated_key) is False
    ]
    assert len(hydrate_deltas) == 1, "the second event hydrated the state again"


@pytest.mark.parametrize(
    "router_data",
    [{}, {RouteVar.BACKEND_URL: "https://app.example.com/"}],
    ids=["backend-initiated", "upload"],
)
async def test_routed_event_after_a_routeless_rehydrate_loads_its_page(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    router_data: dict[str, str],
):
    """Hydrating without a route does not consume the page's on_load.

    A backend-initiated event, or an upload's, leaves the state hydrated but
    still routeless, so the first event that does carry a route still owes it
    its loaders.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        router_data: The first event's router data, without a page.
    """

    class MixedOriginState(State):
        loaded: list[str] = []

        @event
        def load_a(self):
            self.loaded = [*self.loaded, "a"]

        @event
        def load_b(self):
            self.loaded = [*self.loaded, "b"]

        @event
        def ping(self):
            pass

    wired_app.add_page(
        lambda: rx.text("a"), route="/page-a", on_load=MixedOriginState.load_a
    )
    wired_app.add_page(
        lambda: rx.text("b"), route="/page-b", on_load=MixedOriginState.load_b
    )

    async with real_base_state_processor as processor:
        await _send(
            processor,
            token,
            Event.from_event_type(MixedOriginState.ping(), router_data=router_data)[0],
        )
        await _send(
            processor, token, _client_event(MixedOriginState.ping(), _view("/page-b"))
        )

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(MixedOriginState)).loaded == ["b"]


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "disk", "redis"], indirect=True
)
async def test_client_events_on_a_new_state_wait_for_the_clients_hydrate(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """Client events that find a new state run once, in order, after the client hydrated it.

    A hydrate on the backend resets the browser storage vars, which only the
    client has. The client is asked once to send its hydrate event, the events
    it sent before that wait for it, ahead of the events it sends after it, and
    the hydrate itself runs at once.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture emitted events.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class WaitingStorageState(State):
        stored: str = rx.LocalStorage()
        seen: list[str] = []

        @event
        def record(self, label: str):
            self.seen = [*self.seen, f"{label}:{self.stored}"]

    wired_app.add_page(lambda: rx.text("index"), route="/")
    stored_key = f"{WaitingStorageState.get_full_name()}.stored{FIELD_MARKER}"

    real_base_state_processor._connected_clients.add(token)
    held = _held_for_hydrate(monkeypatch, real_base_state_processor, 2)
    async with real_base_state_processor as processor:
        futures = [
            await processor.enqueue(
                token,
                _client_event(WaitingStorageState.record(label), _view("/")),
                _from_client=True,
            )
            for label in ("first", "second")
        ]
        await asyncio.wait_for(held.wait(), timeout=5)
        assert not any(future.done() for future in futures)
        hydrate = await processor.enqueue(
            token,
            _client_event(
                State.hydrate_and_load(vars={stored_key: "browser"}),  # pyright: ignore[reportCallIssue]
                _view("/"),
            ),
            _from_client=True,
        )
        futures.append(
            await processor.enqueue(
                token,
                _client_event(WaitingStorageState.record("third"), _view("/")),
                _from_client=True,
            )
        )
        await asyncio.wait_for(hydrate.wait_all(), timeout=5)
        assert await asyncio.wait_for(asyncio.gather(*futures), timeout=5) == [
            None,
            None,
            None,
        ]

    assert emitted_events == [(token, (Event(name=CompileVars.REHYDRATE),))]
    assert not real_base_state_processor._awaiting_hydrate
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(WaitingStorageState)).seen == [
            "first:browser",
            "second:browser",
            "third:browser",
        ]


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_client_event_waits_behind_held_ones_after_a_backend_event_routed_the_state(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """A client event does not overtake the held ones once a backend event routed the new state.

    A background task that outlived the state yields an event, which inherits
    the task's route and runs at once: no client hydrates for it. The client's
    next event finds that route, but still waits for its client's hydrate,
    behind the event the client sent before it.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture emitted events.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """
    started = asyncio.Event()
    release = asyncio.Event()

    class OvertakeState(State):
        stored: str = rx.LocalStorage("default")
        seen: list[str] = []

        @event
        def record(self, label: str):
            self.seen = [*self.seen, f"{label}:{self.stored}"]

        @event(background=True)
        async def outlive(self):
            started.set()
            await release.wait()
            yield OvertakeState.record("backend")

    wired_app.add_page(lambda: rx.text("index"), route="/")
    stored_key = f"{OvertakeState.get_full_name()}.stored{FIELD_MARKER}"
    hydrate = _client_event(
        State.hydrate_and_load(vars={stored_key: "browser"}),  # pyright: ignore[reportCallIssue]
        _view("/"),
    )
    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state_manager = root_ctx.state_manager
    if isinstance(state_manager, StateManagerRedis):
        # Oplock keeps the tree cached in the process, so deleting keys does not expire it.
        state_manager._oplock_enabled = False
    held = _held_for_hydrate(monkeypatch, real_base_state_processor, 1)

    async with real_base_state_processor as processor:
        await (await processor.enqueue(token, hydrate, _from_client=True)).wait_all()
        background = await processor.enqueue(
            token,
            _client_event(OvertakeState.outlive(), _view("/")),
            _from_client=True,
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        _expire_token(state_manager, token)
        first = await processor.enqueue(
            token,
            _client_event(OvertakeState.record("first"), _view("/")),
            _from_client=True,
        )
        await asyncio.wait_for(held.wait(), timeout=5)
        release.set()
        await asyncio.wait_for(background.wait_all(), timeout=5)
        second = await processor.enqueue(
            token,
            _client_event(OvertakeState.record("second"), _view("/")),
            _from_client=True,
        )
        await processor.enqueue(token, hydrate, _from_client=True)
        await asyncio.wait_for(asyncio.gather(first, second), timeout=5)

    assert emitted_events == [(token, (Event(name=CompileVars.REHYDRATE),))]
    assert not real_base_state_processor._awaiting_hydrate
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(OvertakeState)).seen == [
            "backend:default",
            "first:browser",
            "second:browser",
        ]


@pytest.mark.parametrize("from_client", [False, True])
async def test_event_without_a_client_to_ask_rehydrates_a_new_state_at_once(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    from_client: bool,
):
    """An event no client can hydrate for runs at once after a backend rehydrate.

    That is an event the backend enqueued, or a client event when the
    processor has no channel to its client.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture emitted events.
        token: The client token.
        from_client: Whether the event comes from the client.
    """

    class InlineStorageState(State):
        stored: str = rx.LocalStorage("default")
        seen: list[str] = []

        @event
        def record(self):
            self.seen = [*self.seen, self.stored]

    wired_app.add_page(lambda: rx.text("index"), route="/")
    if from_client:
        real_base_state_processor._connected_clients.add(token)
        root_ctx = real_base_state_processor._root_context
        assert root_ctx is not None
        real_base_state_processor._set_root_context(
            dataclasses.replace(root_ctx, emit_event_impl=None)
        )

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token,
            _client_event(InlineStorageState.record(), _view("/")),
            _from_client=from_client,
        )
        await asyncio.wait_for(future.wait_all(), timeout=5)

    assert emitted_events == []
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(InlineStorageState)).seen == ["default"]
        assert root.router.url.path == "/"


async def test_client_event_waits_for_a_hydrate_only_once(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """An event that still finds a new state after its client hydrated is rehydrated on the backend.

    A hydrate that leaves no route behind, like one without router data, must
    not make the client hydrate again and again.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture emitted events.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class WaitOnceState(State):
        runs: int = 0

        @event
        def bump(self):
            self.runs += 1

    wired_app.add_page(lambda: rx.text("index"), route="/")

    real_base_state_processor._connected_clients.add(token)
    held = _held_for_hydrate(monkeypatch, real_base_state_processor, 1)
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, _client_event(WaitOnceState.bump(), _view("/")), _from_client=True
        )
        await asyncio.wait_for(held.wait(), timeout=5)
        await processor.enqueue(
            token,
            Event.from_event_type(State.hydrate_and_load())[0],  # pyright: ignore[reportCallIssue]
            _from_client=True,
        )
        await asyncio.wait_for(future, timeout=5)

    assert emitted_events == [(token, (Event(name=CompileVars.REHYDRATE),))]
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(WaitOnceState)).runs == 1
        assert root.router.url.path == "/"


async def test_client_that_sends_the_rehydrate_request_back_gets_its_events_run(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """A frontend that does not know the rehydrate request echoes it, and its events run after a backend rehydrate.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class EchoedRequestState(State):
        runs: int = 0

        @event
        def bump(self):
            self.runs += 1

    wired_app.add_page(lambda: rx.text("index"), route="/")

    real_base_state_processor._connected_clients.add(token)
    held = _held_for_hydrate(monkeypatch, real_base_state_processor, 1)
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token,
            _client_event(EchoedRequestState.bump(), _view("/")),
            _from_client=True,
        )
        await asyncio.wait_for(held.wait(), timeout=5)
        echoed = await processor.enqueue(
            token, Event(name=CompileVars.REHYDRATE), _from_client=True
        )
        assert echoed.result() is None
        await asyncio.wait_for(future, timeout=5)

    assert not real_base_state_processor._awaiting_hydrate
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(EchoedRequestState)).runs == 1
        assert root.router.url.path == "/"


async def test_disconnect_runs_the_events_waiting_for_the_clients_hydrate(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """Events waiting for a client's hydrate are not lost when the client disconnects.

    No hydrate comes from the closed connection, so they run after a backend
    rehydrate.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class DisconnectWaitState(State):
        runs: int = 0

        @event
        def bump(self):
            self.runs += 1

    wired_app.add_page(lambda: rx.text("index"), route="/")

    real_base_state_processor._connected_clients.add(token)
    held = _held_for_hydrate(monkeypatch, real_base_state_processor, 1)
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token,
            _client_event(DisconnectWaitState.bump(), _view("/")),
            _from_client=True,
        )
        await asyncio.wait_for(held.wait(), timeout=5)
        processor._on_disconnect(token)
        await asyncio.wait_for(future, timeout=5)

    assert not real_base_state_processor._awaiting_hydrate
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(DisconnectWaitState)).runs == 1


@pytest.mark.parametrize("sent_after_disconnect", [False, True])
async def test_client_event_running_after_its_client_disconnected_rehydrates_at_once(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    sent_after_disconnect: bool,
):
    """A client event that finds a new state after its client disconnected does not wait for a hydrate.

    The event was still queued when the client disconnected, or its socket
    delivered it after the disconnect. No hydrate will come for it.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture emitted events.
        token: The client token.
        sent_after_disconnect: Whether the event arrives after the disconnect.
    """

    class LateStorageState(State):
        stored: str = rx.LocalStorage("default")
        seen: list[str] = []

        @event
        def record(self):
            self.seen = [*self.seen, self.stored]

    wired_app.add_page(lambda: rx.text("index"), route="/")
    real_base_state_processor._connected_clients.add(token)

    async with real_base_state_processor as processor:
        if sent_after_disconnect:
            processor._on_disconnect(token)
        future = await processor.enqueue(
            token,
            _client_event(LateStorageState.record(), _view("/")),
            _from_client=True,
        )
        if not sent_after_disconnect:
            processor._on_disconnect(token)
        await asyncio.wait_for(future.wait_all(), timeout=5)

    assert emitted_events == []
    assert not real_base_state_processor._awaiting_hydrate
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(LateStorageState)).seen == ["default"]


async def test_superseding_during_hydrate_request_retries_for_next_event(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """Cancelling an unsent hydrate request must not strand later client events.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture emitted events.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class SearchState(State):
        queries: list[str] = []

        @event(supersedes=True)
        def search(self, query: str):
            self.queries = [*self.queries, query]

    wired_app.add_page(lambda: rx.text("index"), route="/")
    processor = real_base_state_processor
    processor._connected_clients.add(token)
    root_ctx = processor._root_context
    assert root_ctx is not None
    emit = root_ctx.emit_event_impl
    assert emit is not None
    started = asyncio.Event()

    async def block_first_request(client_token: str, *events: Event) -> None:
        if not started.is_set():
            started.set()
            await asyncio.Event().wait()
        await emit(client_token, *events)

    processor._set_root_context(
        dataclasses.replace(root_ctx, emit_event_impl=block_first_request)
    )
    held = _held_for_hydrate(monkeypatch, processor, 1)
    async with processor:
        first = await processor.enqueue(
            token, _client_event(SearchState.search("a"), _view("/")), _from_client=True
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        second = await processor.enqueue(
            token,
            _client_event(SearchState.search("ab"), _view("/")),
            _from_client=True,
        )
        await asyncio.wait_for(held.wait(), timeout=5)
        assert first.cancelled()
        assert emitted_events == [(token, (Event(name=CompileVars.REHYDRATE),))]
        hydrate = await processor.enqueue(
            token,
            _client_event(State.hydrate_and_load(vars={}), _view("/")),  # pyright: ignore[reportCallIssue]
            _from_client=True,
        )
        await asyncio.wait_for(hydrate.wait_all(), timeout=5)
        await asyncio.wait_for(second.wait_all(), timeout=5)

    async with _read_back(processor, token) as root:
        assert (await root.get_state(SearchState)).queries == ["ab"]


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
@pytest.mark.parametrize(
    "cancelled",
    [pytest.param(False, id="load_fails"), pytest.param(True, id="cancelled")],
)
async def test_events_waiting_for_a_hydrate_that_fails_to_load_the_state_ask_again(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    processor_state_manager: StateManager,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    cancelled: bool,
):
    """Client events waiting for a hydrate whose state failed to load ask the client for its hydrate again.

    The failed hydrate resumes none of them, and the client sends no other
    unless asked: its later events would wait with them until it reconnects.
    The same holds for a hydrate cancelled while it loads the state.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        processor_state_manager: The state manager backing the processor.
        emitted_events: List to capture emitted events.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
        cancelled: Whether the first hydrate is cancelled instead of failing.
    """

    class FailedHydrateState(State):
        stored: str = rx.LocalStorage()
        seen: list[str] = []

        @event
        def record(self, label: str):
            self.seen = [*self.seen, f"{label}:{self.stored}"]

    wired_app.add_page(lambda: rx.text("index"), route="/")
    stored_key = f"{FailedHydrateState.get_full_name()}.stored{FIELD_MARKER}"
    hydrate = _client_event(
        State.hydrate_and_load(vars={stored_key: "browser"}),  # pyright: ignore[reportCallIssue]
        _view("/"),
    )
    request = (token, (Event(name=CompileVars.REHYDRATE),))
    load_error = ConnectionError("Redis is unavailable")
    modify_state_with_links = processor_state_manager.modify_state_with_links
    hydrate_loads = 0
    first_hydrate_loading = asyncio.Event()

    @contextlib.asynccontextmanager
    async def fail_the_first_hydrate_load(state_token: BaseStateToken, **context: Any):
        nonlocal hydrate_loads
        loading = context.get("event")
        if loading is not None and loading.name == hydrate.name:
            hydrate_loads += 1
            if hydrate_loads == 1:
                first_hydrate_loading.set()
                if cancelled:
                    await asyncio.Event().wait()
                raise load_error
        async with modify_state_with_links(state_token, **context) as root:
            yield root

    monkeypatch.setattr(
        processor_state_manager,
        "modify_state_with_links",
        fail_the_first_hydrate_load,
    )
    handled: list[Exception] = []
    real_base_state_processor.backend_exception_handler = handled.append
    real_base_state_processor._connected_clients.add(token)
    held = _held_for_hydrate(monkeypatch, real_base_state_processor, 1)
    async with real_base_state_processor as processor:
        first = await processor.enqueue(
            token,
            _client_event(FailedHydrateState.record("first"), _view("/")),
            _from_client=True,
        )
        await asyncio.wait_for(held.wait(), timeout=5)
        held.clear()
        failed = await processor.enqueue(token, hydrate, _from_client=True)
        await asyncio.wait_for(first_hydrate_loading.wait(), timeout=5)
        if cancelled:
            failed.cancel()
        with pytest.raises(asyncio.CancelledError if cancelled else ConnectionError):
            await asyncio.wait_for(failed, timeout=5)
        await asyncio.wait_for(held.wait(), timeout=5)
        assert emitted_events == [request, request]
        second = await processor.enqueue(
            token,
            _client_event(FailedHydrateState.record("second"), _view("/")),
            _from_client=True,
        )
        await processor.enqueue(token, hydrate, _from_client=True)
        await asyncio.wait_for(asyncio.gather(first, second), timeout=5)

    assert handled == ([] if cancelled else [load_error])
    assert emitted_events == [request, request]
    assert not real_base_state_processor._awaiting_hydrate
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(FailedHydrateState)).seen == [
            "first:browser",
            "second:browser",
        ]


@pytest.mark.parametrize("background", [False, True])
async def test_disconnect_while_asking_for_the_hydrate_runs_the_event_once(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    background: bool,
):
    """An event whose client disconnects while it asks for the hydrate runs once, as a task the processor can cancel.

    The disconnect resumes the event while the task that set it aside is still
    finishing, and both share the event's txid.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture emitted events.
        token: The client token.
        background: Whether the event's handler is a background task.
    """
    started = asyncio.Event()
    release = asyncio.Event()

    class GatedState(State):
        runs: int = 0

        @event
        async def bump(self):
            started.set()
            await release.wait()
            self.runs += 1

        @event(background=True)
        async def bump_in_background(self):
            started.set()
            await release.wait()
            async with self:
                self.runs += 1

    wired_app.add_page(lambda: rx.text("index"), route="/")
    processor = real_base_state_processor
    processor._connected_clients.add(token)
    root_ctx = processor._root_context
    assert root_ctx is not None
    emit_event_impl = root_ctx.emit_event_impl
    assert emit_event_impl is not None
    holding_tasks: list[asyncio.Task] = []

    async def disconnecting_emit_event(client_token: str, *events: Event) -> None:
        task = asyncio.current_task()
        assert task is not None
        holding_tasks.append(task)
        await emit_event_impl(client_token, *events)
        processor._on_disconnect(client_token)

    processor._set_root_context(
        dataclasses.replace(root_ctx, emit_event_impl=disconnecting_emit_event)
    )
    handler = GatedState.bump_in_background if background else GatedState.bump

    async with processor:
        future = await processor.enqueue(
            token, _client_event(handler(), _view("/")), _from_client=True
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        [holding] = holding_tasks
        await asyncio.wait_for(holding, timeout=5)
        resumed = processor._tasks.get(future.txid)
        assert resumed is not None
        assert resumed is not holding
        assert not resumed.done()
        release.set()
        await asyncio.wait_for(future, timeout=5)

    assert emitted_events == [(token, (Event(name=CompileVars.REHYDRATE),))]
    assert not processor._awaiting_hydrate
    async with _read_back(processor, token) as root:
        assert (await root.get_state(GatedState)).runs == 1


async def test_request_waiting_for_the_clients_hydrate_completes_once_its_event_ran(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """The frontend awaiting an event that waits for its hydrate gets the value the event returns once it ran.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        emitted_events: List to capture emitted events.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class HeldRequestState(State):
        @event
        def answer(self):
            return "answered"

    wired_app.add_page(lambda: rx.text("index"), route="/")
    real_base_state_processor._connected_clients.add(token)
    held = _held_for_hydrate(monkeypatch, real_base_state_processor, 1)
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token,
            _client_event(HeldRequestState.answer(), _view("/")),
            request_id="held",
            _from_client=True,
        )
        await asyncio.wait_for(held.wait(), timeout=5)
        assert _records(wire_log, "held") == []
        await processor.enqueue(
            token,
            _client_event(State.hydrate_and_load(), _view("/")),  # pyright: ignore[reportCallIssue]
            _from_client=True,
        )
        assert await asyncio.wait_for(future, timeout=5) == "answered"
        await processor.join(5)

    assert emitted_events == [(token, (Event(name=CompileVars.REHYDRATE),))]
    assert _records(wire_log, "held") == [
        {"id": "held", "value": "answered", "done": True}
    ]


async def test_backend_exception_handler_events_parent_under_failed_span(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    otel_exporter,
):
    """Events returned by the backend exception handler are children of the failed span.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        otel_exporter: In-memory span exporter with tracing enabled.
    """

    class RecoverState(State):
        @event
        def fail(self):
            msg = "boom"
            raise RuntimeError(msg)

        @event
        def recover(self):
            pass

    def recover_from(_ex: Exception) -> EventSpec:
        return cast("EventSpec", RecoverState.recover())

    real_base_state_processor.backend_exception_handler = recover_from
    async with real_base_state_processor as processor:
        await processor.enqueue(token, Event.from_event_type(RecoverState.fail())[0])
        await processor.join(5)

    spans = {s.name.rsplit(".", 1)[-1]: s for s in otel_exporter.get_finished_spans()}
    failed, recovery = spans["fail"], spans["recover"]
    assert failed.status.status_code == StatusCode.ERROR
    assert recovery.parent is not None
    assert recovery.parent.span_id == failed.context.span_id
    assert recovery.kind == SpanKind.INTERNAL
    assert failed.attributes is not None
    assert recovery.attributes is not None
    assert (
        recovery.attributes[otel.ATTR_EVENT_PARENT_TXID]
        == failed.attributes[otel.ATTR_EVENT_TXID]
    )


async def test_execute_event_records_state_acquire_duration(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    otel_metrics,
):
    """Executing an event records how long acquiring the session state took.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        otel_metrics: In-memory metric reader with metrics enabled.
    """

    class AcquireState(State):
        @event
        def noop(self):
            pass

    async with real_base_state_processor as processor:
        await processor.enqueue(token, Event.from_event_type(AcquireState.noop())[0])
        await processor.join(1)

    names = {
        p.attributes[otel.ATTR_EVENT_NAME]
        for p in metric_points(otel_metrics, otel.METRIC_STATE_ACQUIRE_DURATION)
    }
    assert Event.from_event_type(AcquireState.noop())[0].name in names


async def test_unannotated_handler_reuses_its_resolved_type_hints(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """A handler without annotations does not resolve its type hints again per event.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """

    class UnannotatedState(State):
        count: int = 0

        @event
        def bump(self):
            self.count += 1

    # Resolved at registration, to an empty mapping.
    assert UnannotatedState.event_handlers["bump"]._type_hints == {}
    resolved: list[Any] = []
    get_type_hints = reflex_types.get_type_hints

    def recording_get_type_hints(obj: Any) -> dict[str, Any]:
        resolved.append(obj)
        return get_type_hints(obj)

    # The module the processor resolves type hints through.
    monkeypatch.setattr(reflex_types, "get_type_hints", recording_get_type_hints)
    async with real_base_state_processor as processor:
        for _ in range(2):
            await processor.enqueue(
                token, Event.from_event_type(UnannotatedState.bump())[0]
            )
        await processor.join(1)

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(UnannotatedState)).count == 2
    assert resolved == []


async def test_no_op_partial_router_data_leaves_the_state_untouched(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    token: str,
):
    """A payload that merges to what is already there must not touch the state.

    A partial router_data (only the navigation keys, as `fix_events` produces)
    is never equal to the full dict the state holds, so it reaches the merge.
    If it merges to the same thing, nothing moved: assigning it anyway would
    dirty router_data, mark the state touched, and persist it for an event
    that changed nothing.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List of deltas captured from the processor.
        token: The client token.
    """

    class NoOpRouterState(State):
        n: int = 0

        @event
        def bump(self):
            self.n += 1

    full_view = {
        "pathname": "/a",
        "asPath": "/a",
        "query": {},
        "token": token,
        "sid": "sid1",
        "ip": "127.0.0.1",
        "headers": {"origin": "http://localhost:3000"},
    }
    # Same navigation, but carrying only the keys a chained event keeps.
    navigation_only = {"pathname": "/a", "asPath": "/a", "query": {}}

    def client_event(router_data: dict[str, Any]) -> Event:
        return dataclasses.replace(
            Event.from_event_type(NoOpRouterState.bump())[0], router_data=router_data
        )

    async with real_base_state_processor as processor:
        await processor.enqueue(token, client_event(full_view))
        await processor.join(10)

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    state._was_touched = False
    emitted_deltas.clear()

    async with real_base_state_processor as processor:
        await processor.enqueue(token, client_event(navigation_only))
        await processor.join(10)

    # The connection-scoped data survived the partial payload...
    assert state.router_data["headers"] == full_view["headers"]
    assert state.rx_router_session.client_token == token
    # ...and nothing about the router was re-sent or marked dirty.
    assert not any(
        key.removesuffix(FIELD_MARKER) in constants.ROUTER_VARS
        for _token, delta in emitted_deltas
        for key in delta.get(State.get_full_name(), {})
    )
    assert not state._was_touched


async def test_navigation_delta_elides_connection_scoped_router_vars(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    token: str,
):
    """A navigation only re-sends the navigation-scoped router vars.

    Session and headers cannot change without going through a reconnect, so
    re-shipping them in the delta of every client event is pure overhead.
    The router is stored in per-field base vars precisely so that a
    navigation marks only page/url/route_id dirty; a reconnect (new sid)
    marks only the session dirty.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List of deltas captured from the processor.
        token: The client token.
    """

    class NavState(State):
        n: int = 0

        @event
        def bump(self):
            self.n += 1

    headers = {"origin": "http://localhost:3000", "user-agent": "test-agent"}

    def view(path: str, sid: str = "sid1") -> dict[str, Any]:
        return {
            "pathname": path,
            "asPath": path,
            "query": {},
            "token": token,
            "sid": sid,
            "ip": "127.0.0.1",
            "headers": headers,
        }

    def client_event(router_data: dict[str, Any]) -> Event:
        return dataclasses.replace(
            Event.from_event_type(NavState.bump())[0], router_data=router_data
        )

    def router_vars_in_deltas() -> set[str]:
        return {
            key.removesuffix(FIELD_MARKER)
            for _token, delta in emitted_deltas
            for key in delta.get(State.get_full_name(), {})
            if key.removesuffix(FIELD_MARKER) in constants.ROUTER_VARS
        }

    async def run_event(router_data: dict[str, Any]) -> None:
        emitted_deltas.clear()
        async with real_base_state_processor as processor:
            await processor.enqueue(token, client_event(router_data))
            await processor.join(10)

    # First event on the connection populates every router var.
    await run_event(view("/a"))
    assert router_vars_in_deltas() == {
        "rx_router_session",
        "rx_router_headers",
        "rx_router_page",
        "rx_router_url",
        "rx_router_route_id",
    }

    # A navigation only re-sends the navigation-scoped vars.
    await run_event(view("/b"))
    assert router_vars_in_deltas() == {
        "rx_router_page",
        "rx_router_url",
        "rx_router_route_id",
    }

    # An event without a route change re-sends no router vars at all.
    await run_event(view("/b"))
    assert router_vars_in_deltas() == set()

    # A reconnect (new sid, same headers) re-sends only the session.
    await run_event(view("/b", sid="sid2"))
    assert router_vars_in_deltas() == {"rx_router_session"}


_FORM_DATA_ENTRIES = [["tag", "a"], ["name", "x"], ["tag", "b"]]


@dataclasses.dataclass
class _TagsRecord:
    tag: str
    name: str


@dataclasses.dataclass(frozen=True)
class _Point:
    x: int
    y: int


@pytest.mark.parametrize(
    ("value", "hint", "expected"),
    [
        (["c", "d", "c"], set[str], {"c", "d"}),
        (["c", "d"], frozenset[str], frozenset({"c", "d"})),
        (["c", "d"], frozenset, frozenset({"c", "d"})),
        (["c", "d"], set[str] | None, {"c", "d"}),
        (None, set[str] | None, None),
        ([[1, 2], [1, 2], [3, 4]], set[tuple[int, int]], {(1, 2), (3, 4)}),
        ([{"x": 1, "y": 2}], frozenset[_Point], frozenset({_Point(1, 2)})),
        ([["a"], ["b", "a"]], set[frozenset[str]], {frozenset("a"), frozenset("ab")}),
        ([1, 2], tuple[int, int], (1, 2)),
        ([1, 2, 3], tuple[int, ...], (1, 2, 3)),
        ([1, 2, 3], tuple[int], (1, 2, 3)),
        ([1, "a", "b"], tuple[int, *tuple[str, ...]], (1, "a", "b")),
        ([[1, 2]], set[Any], [[1, 2]]),
        ([[1, 2]], set, [[1, 2]]),
        (["c", "d"], list[str], ["c", "d"]),
    ],
)
def test_transform_event_arg_collections(value: Any, hint: Any, expected: Any):
    """A JSON array becomes the set, frozenset or tuple its annotation names.

    Unhashable elements are converted by the element annotation; when that
    still leaves them unhashable, the array arrives unchanged.

    Args:
        value: The received argument.
        hint: The handler's annotation for the argument.
        expected: The transformed argument.
    """
    result = _transform_event_arg(value, hint)
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    ("value", "hint", "expected"),
    [
        (19.9, Decimal, Decimal("19.9")),
        (0.1, Decimal, Decimal("0.1")),
        (-2.5, Decimal, Decimal("-2.5")),
        (1e-7, Decimal, Decimal("1E-7")),
        (3, Decimal, Decimal(3)),
        (2**70, Decimal, Decimal(2**70)),
        ("19.90", Decimal, Decimal("19.90")),
        (19.9, Decimal | None, Decimal("19.9")),
        (None, Decimal | None, None),
        (True, Decimal, True),
        (19.9, float, 19.9),
        ("2:00:00", datetime.timedelta, datetime.timedelta(hours=2)),
        ("0:00:00", datetime.timedelta, datetime.timedelta()),
        (
            "1 day, 2:03:04.000005",
            datetime.timedelta,
            datetime.timedelta(days=1, hours=2, minutes=3, seconds=4, microseconds=5),
        ),
        (
            "-1 day, 23:59:59.500000",
            datetime.timedelta,
            datetime.timedelta(seconds=-0.5),
        ),
        (str(datetime.timedelta.max), datetime.timedelta, datetime.timedelta.max),
        (str(datetime.timedelta.min), datetime.timedelta, datetime.timedelta.min),
        (
            "2:00:00",
            datetime.timedelta | None,
            datetime.timedelta(hours=2),
        ),
        ("2:00:00", str, "2:00:00"),
        ("data/report.csv", Path, Path("data/report.csv")),
    ],
)
def test_transform_event_arg_serialized_scalars(value: Any, hint: Any, expected: Any):
    """A serialized Decimal, timedelta or Path becomes the annotated type again.

    A Decimal is sent to the browser as a number, a timedelta and a Path as
    strings; values of other types are left alone.

    Args:
        value: The received argument.
        hint: The handler's annotation for the argument.
        expected: The transformed argument.
    """
    result = _transform_event_arg(value, hint)
    assert result == expected
    assert type(result) is type(expected)


@pytest.mark.parametrize(
    ("value", "hint", "message"),
    [
        (
            "abc",
            Decimal,
            "Received a string value (abc) but expected a <class 'decimal.Decimal'>",
        ),
        (
            "2 hours",
            datetime.timedelta,
            "Received a string value (2 hours) but expected a <class 'datetime.timedelta'>",
        ),
        (
            "1000000000 days, 0:00:00",
            datetime.timedelta,
            "Received a string value (1000000000 days, 0:00:00) but expected a <class 'datetime.timedelta'>",
        ),
        (
            "2:00:00 ",
            datetime.timedelta,
            "Received a string value (2:00:00 ) but expected a <class 'datetime.timedelta'>",
        ),
    ],
)
def test_transform_event_arg_invalid_serialized_scalar(
    value: str, hint: Any, message: str
):
    """A string that is not the serialized form of its annotation is rejected.

    Args:
        value: The received argument.
        hint: The handler's annotation for the argument.
        message: The complete error message.
    """
    with pytest.raises(ValueError) as exc_info:
        _transform_event_arg(value, hint)
    assert str(exc_info.value) == message


def test_transform_event_payload_unhashable_set_keeps_other_args():
    """An array that cannot become a set leaves the other arguments coerced."""
    payload = _transform_event_payload(
        {"tags": [[1, 2]], "names": ["a"]}, {"tags": set, "names": frozenset[str]}
    )
    assert payload == {"tags": [[1, 2]], "names": frozenset({"a"})}


def test_transform_event_payload_decodes_unannotated_form_data():
    """Form data reaches an unannotated handler arg as a dict."""
    payload = _transform_event_payload(
        {"form_data": {FORM_DATA_ENTRIES_KEY: _FORM_DATA_ENTRIES}}, {}
    )
    assert payload == {"form_data": {"tag": "b", "name": "x"}}


def test_transform_event_payload_form_data_to_dataclass():
    """Decoded form entries still feed structured annotations."""
    payload = _transform_event_payload(
        {"form_data": {FORM_DATA_ENTRIES_KEY: _FORM_DATA_ENTRIES}},
        {"form_data": _TagsRecord},
    )
    assert payload["form_data"] == _TagsRecord(tag="b", name="x")


@pytest.mark.parametrize(
    ("hint", "expected"),
    [(_TagsRecord, _TagsRecord(tag="b", name="x")), (dict, {"tag": "b", "name": "x"})],
)
def test_transform_event_payload_passes_form_data_on_as_dict(hint, expected):
    """A FormData passed on to another handler is built like submitted form data."""
    payload = _transform_event_payload(
        {"data": FormData([("tag", "a"), ("name", "x"), ("tag", "b")])},
        {"data": hint},
    )
    assert payload["data"] == expected
    assert type(payload["data"]) is type(expected)


def test_transform_event_arg_model_drops_non_fields_without_deprecation():
    """Filtering a Model payload to its fields emits no Pydantic deprecation."""
    pydantic_warnings = pytest.importorskip("pydantic.warnings")
    pytest.importorskip("sqlmodel")

    class Post(rx.Model):
        title: str
        likes: int = 0

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        post = _transform_event_arg(
            {"title": "hi", "likes": 2, "extra": 1, "other": 2}, Post
        )

    assert [
        w
        for w in caught
        if issubclass(w.category, pydantic_warnings.PydanticDeprecatedSince20)
    ] == []
    assert isinstance(post, Post)
    assert (post.title, post.likes) == ("hi", 2)
    assert not post.model_extra


class _TagsDict(TypedDict):
    tag: str
    name: str


@pytest.mark.parametrize(
    ("hint", "expected"),
    [
        (dict, {"tag": "b", "name": "x"}),
        (_TagsDict, {"tag": "b", "name": "x"}),
        (_TagsRecord, _TagsRecord(tag="b", name="x")),
    ],
)
def test_transform_event_arg_dict_does_not_import_the_model_module(
    monkeypatch: pytest.MonkeyPatch, hint: type, expected: Any
):
    """A dict payload is transformed without importing reflex.model.

    With the db extra, importing reflex.model loads SQLAlchemy inside the event.
    No class can subclass rx.Model while the module is not loaded.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        hint: The handler's annotation for the argument.
        expected: The transformed argument.
    """
    # A None entry makes any import of reflex.model raise ImportError.
    monkeypatch.setitem(sys.modules, "reflex.model", None)
    assert _transform_event_arg({"tag": "b", "name": "x"}, hint) == expected


class _SlowModelImport(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Stand in for reflex.model with an import as slow as loading SQLAlchemy."""

    def __init__(self, seconds: float):
        """Create the finder.

        Args:
            seconds: How long executing the module blocks.
        """
        self.seconds = seconds
        self.imported = False

    def find_spec(self, fullname: str, path: Any, target: Any = None):
        """Find reflex.model only.

        Args:
            fullname: The module name.
            path: The parent package path.
            target: The module being reloaded, if any.

        Returns:
            The spec of the slow module, or None for any other module.
        """
        if fullname != "reflex.model":
            return None
        return importlib.util.spec_from_loader(fullname, self)

    def create_module(self, spec: Any) -> None:
        """Use the default module creation.

        Args:
            spec: The module spec.
        """

    def exec_module(self, module: ModuleType) -> None:
        """Block like a heavy import, then define Model.

        Args:
            module: The module to execute.
        """
        self.imported = True
        time.sleep(self.seconds)
        module.Model = type("Model", (), {})  # pyright: ignore[reportAttributeAccessIssue]


async def test_dict_arg_handler_first_event_does_not_block_on_the_model_import(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """The first event of a handler taking a dict is not reported as blocking.

    Reflex used to import reflex.model, and with it SQLAlchemy, while it
    transformed the payload, so the dev monitor blamed the handler.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    slow_import = _SlowModelImport(seconds=0.3)
    # Record the current entries first, so teardown restores (or removes) them.
    for namespace, key in ((sys.modules, "reflex.model"), (vars(rx), "model")):
        monkeypatch.setitem(namespace, key, None)
        monkeypatch.delitem(namespace, key)
    monkeypatch.setattr(sys, "meta_path", [slow_import, *sys.meta_path])
    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.DEV.value)
    real_base_state_processor.event_loop_blocking_threshold = 0.05
    caplog.set_level(logging.WARNING, logger="reflex_base.event.processor.blocking")

    class ProgressState(State):
        progress: dict[str, int] = {}

        @event
        def on_progress(self, prog: dict):
            self.progress = prog

    async with real_base_state_processor as processor:
        await processor.enqueue(
            token,
            Event(
                name=f"{ProgressState.get_full_name()}.on_progress",
                payload={"prog": {"loaded": 5, "total": 10}},
                router_data={"pathname": "/", "asPath": "/", "query": {}},
            ),
        )
        await processor.join(2)

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(ProgressState)).progress == {
            "loaded": 5,
            "total": 10,
        }
    assert not slow_import.imported
    assert "is blocking the event loop" not in caplog.text


def test_prepare_event_payload_transforms_form_data():
    """A payload is transformed for the handler's annotations."""

    def handler(self, form_data: FormData[str, str], count: int):
        pass

    payload = _prepare_event_payload(
        EventHandler(fn=handler),
        {"form_data": {FORM_DATA_ENTRIES_KEY: _FORM_DATA_ENTRIES}, "count": "3"},
    )
    assert payload["form_data"].getlist("tag") == ["a", "b"]
    assert payload["count"] == 3


def test_prepare_event_payload_restores_only_registered_callback_arguments(caplog):
    """Callback objects resolve through the event registry only on typed arguments."""

    class CallbackState(BaseState):
        @event
        def save(self, prefix: str, result: str):
            """Accept a prefix and the eventual callback result.

            Args:
                prefix: The bound prefix.
                result: The response from the browser.
            """

    def relay(callback: rx.event.EventCallback[str], data: dict[str, Any]):
        """Receive a callback and an ordinary payload argument.

        Args:
            callback: The callback to restore.
            data: The payload to leave alone.
        """

    save = CallbackState.event_handlers["save"]
    name = format_event_handler(save)
    callback_data = {
        "name": name,
        "payload": {"prefix": "from browser"},
        "event_actions": {"preventDefault": True},
    }
    relay_handler = EventHandler(fn=relay)
    args = _prepare_event_payload(
        relay_handler, {"callback": callback_data, "data": callback_data}
    )
    callback = args["callback"]
    assert isinstance(callback, EventSpec)
    assert callback.handler is save
    assert callable(callback)
    assert not _is_event_callback_hint(EventHandler)
    assert callback("r")._to_event().payload == {
        "prefix": "from browser",
        "result": "r",
    }
    assert callback._to_event().payload == {"prefix": "from browser"}
    assert callback.event_actions == {"preventDefault": True}
    assert args["data"] is callback_data

    unbound = _transform_event_arg({"name": name}, rx.event.EventCallback[str, str])
    assert unbound("first")("second")._to_event().payload == {
        "prefix": "first",
        "result": "second",
    }

    bound_by_name = _transform_event_arg(
        {"name": name, "payload": {"result": "already bound"}}, EventSpec
    )
    assert bound_by_name.add_args(
        LiteralVar.create("new prefix")
    )._to_event().payload == {
        "result": "already bound",
        "prefix": "new prefix",
    }

    for invalid, message in (
        (
            {"name": "missing"},
            "An event callback argument must refer to a registered state event handler.",
        ),
        (
            {"name": name, "handler": "frontend-only"},
            "An event callback argument must refer to a registered state event handler.",
        ),
        (
            {"name": name, "event_actions": {"debounce": "oops"}},
            f"Invalid payload or event actions for callback {name!r}.",
        ),
        (
            {"name": name, "payload": {"missing": "value"}},
            f"Invalid bound arguments for event callback {name!r}.",
        ),
    ):
        with pytest.raises(ValueError) as error:
            _transform_event_arg(invalid, EventSpec)
        assert error.value.args == (message,)

        # Like any argument that fails its annotation, the payload arrives as sent.
        caplog.clear()
        payload = {"callback": invalid, "data": callback_data}
        with caplog.at_level(logging.WARNING):
            assert _prepare_event_payload(relay_handler, payload) == payload
        assert [record.getMessage() for record in caplog.records] == [
            (
                f"Error transforming event payload for handler {relay.__qualname__}: "
                f"Error transforming event argument 'callback' with value '{invalid}' "
                f"and type hint '{rx.event.EventCallback[str]}'"
            )
        ]


def test_event_callback_binds_browser_strings_as_data():
    """A string bound by the browser stays data and is never parsed as Var markup."""

    class MarkupState(BaseState):
        @event
        def save(self, prefix: str, result: str):
            """Accept a prefix and the eventual callback result.

            Args:
                prefix: The bound prefix.
                result: The response from the browser.
            """

    name = format_event_handler(MarkupState.event_handlers["save"])
    markup = "<reflex.Var>hello</reflex.Var>"
    callback = _transform_event_arg(
        {"name": name, "payload": {"prefix": markup}}, EventSpec
    )
    assert callback._to_event().payload == {"prefix": markup}
    script_args = dict(rx.call_script("1", callback=callback)._to_event().payload)
    assert script_args["callback"] == (
        f'(_result) => {{addEvents([ReflexEvent("{name}", '
        '{prefix:"\\u003creflex.Var>hello\\u003c/reflex.Var>",result:_result})])}'
    )


def test_event_callback_preserves_nested_dictionary_keys():
    """Forwarding a callback preserves JSON keys in both Python and JavaScript."""

    class DataState(BaseState):
        @event
        def save(self, data: list[dict], result: str):
            """Receive the bound data and script result.

            Args:
                data: Bound browser data.
                result: The script result.
            """

    name = format_event_handler(DataState.event_handlers["save"])
    data = [{"__proto__": {"value": 1}, "label": "<test>"}]
    callback = _transform_event_arg(
        {"name": name, "payload": {"data": data}}, EventSpec
    )
    assert callback._to_event().payload == {"data": data}
    script = rx.call_script("1", callback=callback)._to_event().payload["callback"]
    encoded = json.dumps(json.dumps(data)).replace("<", "\\u003c")
    assert script == (
        f'(_result) => {{addEvents([ReflexEvent("{name}", '
        f"{{data:JSON.parse({encoded}),result:_result}})])}}"
    )


def test_prepare_event_payload_falls_back_to_form_data_dict(caplog):
    """When an arg cannot be transformed, form data still arrives as a dict."""

    def handler(self, form_data: _TagsRecord, count: int):
        pass

    with caplog.at_level(logging.WARNING):
        payload = _prepare_event_payload(
            EventHandler(fn=handler),
            {
                "form_data": {
                    FORM_DATA_ENTRIES_KEY: [*_FORM_DATA_ENTRIES, ["extra", "y"]]
                },
                "count": "3",
            },
        )
    assert payload == {
        "form_data": {"tag": "b", "name": "x", "extra": "y"},
        "count": "3",
    }
    assert "Error transforming event payload" in caplog.text


def test_prepare_event_payload_falls_back_when_hints_do_not_resolve():
    """Unresolvable annotations still never expose the wrapped form entries."""

    def handler(self, form_data: "_UndefinedFormData"):  # noqa: F821 # pyright: ignore[reportUndefinedVariable]
        pass

    payload = _prepare_event_payload(
        EventHandler(fn=handler),
        {"form_data": {FORM_DATA_ENTRIES_KEY: _FORM_DATA_ENTRIES}},
    )
    assert payload == {"form_data": {"tag": "b", "name": "x"}}


def _boot_event(name: str, payload: dict[str, Any]) -> Event:
    return Event(
        name=name,
        payload=payload,
        router_data={"pathname": "/", "asPath": "/", "query": {}},
    )


async def test_hydrate_and_load_single_lock_cycle(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """One hydrate_and_load event resets/applies client storage, snapshots, and queues on_load.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """

    class CookieState(State):
        flavor: str = rx.Cookie("plain")
        loads: int = 0

        @event
        def on_load_handler(self):
            self.loads += 1

    wired_app.add_page(
        lambda: rx.text(CookieState.flavor),
        route="/",
        on_load=CookieState.on_load_handler,
    )
    wired_app._compile_page("index")
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]
    cookie_key = f"{CookieState.get_full_name()}.flavor{FIELD_MARKER}"
    state_name = State.get_full_name()
    hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, _boot_event(boot_name, {"vars": {cookie_key: "chocolate"}})
        )
        await future.wait_all()

    # Snapshot (not hydrated, browser cookie applied), the browser cookie
    # through get_delta (as update_vars_internal sends it), the on_load chain,
    # hydrated.
    snapshot = emitted_deltas[0][1]
    assert snapshot[state_name][hydrated_key] is False
    assert snapshot[CookieState.get_full_name()]["flavor" + FIELD_MARKER] == "chocolate"
    assert snapshot[CookieState.get_full_name()]["loads" + FIELD_MARKER] == 0
    assert [d for _, d in emitted_deltas[1:]] == [
        {CookieState.get_full_name(): {"flavor" + FIELD_MARKER: "chocolate"}},
        {state_name: {hydrated_key: False}},
        {CookieState.get_full_name(): {"loads" + FIELD_MARKER: 1}},
        {state_name: {hydrated_key: True}},
    ]

    # The next hydrate resets the cookie var when the browser no longer sends
    # it, and the on_load chain runs again.
    emitted_deltas.clear()
    async with real_base_state_processor as processor:
        future = await processor.enqueue(token, _boot_event(boot_name, {}))
        await future.wait_all()
    snapshot = emitted_deltas[0][1]
    assert snapshot[CookieState.get_full_name()]["flavor" + FIELD_MARKER] == "plain"
    assert emitted_deltas[2][1] == {
        CookieState.get_full_name(): {"loads" + FIELD_MARKER: 2}
    }


async def test_hydrate_and_load_survives_raising_computed_vars(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
):
    """A computed var that raises does not stop hydration of the rest of the tree.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        emitted_events: List to capture emitted events.
        token: The client token.
    """

    class BrokenState(State):
        msg: str = "page a"
        _data: dict[str, str] = {"user": "default"}

        @event
        def expire(self):
            self._data = {}

        @rx.var
        def user(self) -> str:
            return self._data["user"]

        @rx.var
        async def async_user(self) -> str:
            return self._data["user"]

        @rx.var
        def greeting(self) -> str:
            return f"hi {self.user}"

    class PageState(State):
        loads: int = 0

        @event
        def on_load_handler(self):
            self.loads += 1

    wired_app.add_page(
        lambda: rx.text(PageState.loads),
        route="/",
        on_load=PageState.on_load_handler,
    )
    wired_app._compile_page("index")
    errors: list[Exception] = []

    def recover(ex: Exception) -> EventSpec:
        errors.append(ex)
        return rx.redirect("/login")

    # As in an app: the processor reports through the app's handler.
    real_base_state_processor.backend_exception_handler = recover
    wired_app.backend_exception_handler = recover
    boot = _boot_event(
        Event.from_event_type(State.hydrate_and_load())[0].name,  # pyright: ignore[reportCallIssue]
        {},
    )
    async with real_base_state_processor as processor:
        await _send(processor, token, boot)
        await processor.enqueue(token, Event.from_event_type(BrokenState.expire())[0])
    assert [(type(e), e.args) for e in errors] == [(KeyError, ("user",))]
    errors.clear()
    emitted_deltas.clear()
    emitted_events.clear()
    async with real_base_state_processor as processor:
        await _send(processor, token, boot)

    # Three vars raise for one cause, which is reported once.
    assert [(type(e), e.args) for e in errors] == [(KeyError, ("user",))]
    state_name = State.get_full_name()
    hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER
    snapshot = dict(emitted_deltas[0][1])
    assert snapshot.pop(BrokenState.get_full_name()) == {"msg" + FIELD_MARKER: "page a"}
    assert snapshot.pop(PageState.get_full_name()) == {"loads" + FIELD_MARKER: 1}
    assert snapshot[state_name][hydrated_key] is False
    assert [d for _, d in emitted_deltas[1:]] == [
        {state_name: {hydrated_key: False}},
        {PageState.get_full_name(): {"loads" + FIELD_MARKER: 2}},
        {state_name: {hydrated_key: True}},
    ]
    # The error is reported ahead of the on_load chain.
    redirect = Event.from_event_type(rx.redirect("/login"))[0]
    assert [[(e.name, e.payload) for e in events] for _, events in emitted_events] == [
        [(redirect.name, redirect.payload)]
    ]


async def test_hydrate_and_load_survives_raising_cookie_dependent_var(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
):
    """A var depending on a browser cookie is left out of the client storage delta too.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        emitted_events: List to capture emitted events.
        token: The client token.
    """

    class AuthState(State):
        auth: str = rx.Cookie("ok")
        loads: int = 0

        @event
        def on_load_handler(self):
            self.loads += 1

        @rx.var
        def user(self) -> str:
            return {"ok": "alice"}[self.auth]

    wired_app.add_page(
        lambda: rx.text(AuthState.loads),
        route="/",
        on_load=AuthState.on_load_handler,
    )
    wired_app._compile_page("index")
    errors: list[Exception] = []

    def recover(ex: Exception) -> EventSpec:
        errors.append(ex)
        return rx.redirect("/login")

    real_base_state_processor.backend_exception_handler = recover
    wired_app.backend_exception_handler = recover
    cookie_key = f"{AuthState.get_full_name()}.auth{FIELD_MARKER}"
    boot = _boot_event(
        Event.from_event_type(State.hydrate_and_load())[0].name,  # pyright: ignore[reportCallIssue]
        {"vars": {cookie_key: "expired"}},
    )
    async with real_base_state_processor as processor:
        await _send(processor, token, boot)

    state_name = State.get_full_name()
    hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER
    snapshot = dict(emitted_deltas[0][1])
    assert snapshot.pop(AuthState.get_full_name()) == {
        "auth" + FIELD_MARKER: "expired",
        "loads" + FIELD_MARKER: 0,
    }
    assert snapshot[state_name][hydrated_key] is False
    assert [d for _, d in emitted_deltas[1:]] == [
        {AuthState.get_full_name(): {"auth" + FIELD_MARKER: "expired"}},
        {state_name: {hydrated_key: False}},
        {AuthState.get_full_name(): {"loads" + FIELD_MARKER: 1}},
        {state_name: {hydrated_key: True}},
    ]
    assert [(type(e), e.args) for e in errors] == [(KeyError, ("expired",))]
    redirect = Event.from_event_type(rx.redirect("/login"))[0]
    assert [[(e.name, e.payload) for e in events] for _, events in emitted_events] == [
        [(redirect.name, redirect.payload)]
    ]


@pytest.mark.parametrize(
    ("handler_raises", "expected_logs"),
    [
        (False, []),
        (
            True,
            [
                (
                    "reflex.state",
                    logging.ERROR,
                    (
                        "The backend exception handler raised while reporting a "
                        "computed var that hydration left out:"
                    ),
                    "RuntimeError('handler broke')",
                )
            ],
        ),
    ],
    ids=["handler_returns_none", "handler_raises"],
)
async def test_hydrate_and_load_reports_raising_var_like_an_event_error(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    handler_raises: bool,
    expected_logs: list[tuple[str, int, str, str]],
):
    """A raising var goes to telemetry and the handler, and a page without on_load still hydrates.

    As for an event that raises, a backend exception handler that raises is
    logged instead of stopping the page load.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        emitted_events: List to capture emitted events.
        token: The client token.
        caplog: The pytest log capture fixture.
        monkeypatch: The pytest monkeypatch fixture.
        handler_raises: Whether the backend exception handler raises.
        expected_logs: The error records expected in the log.
    """

    class AuthState(State):
        auth: str = rx.Cookie("ok")

        @rx.var
        def user(self) -> str:
            return {"ok": "alice"}[self.auth]

    wired_app.add_page(lambda: rx.text(AuthState.user), route="/")
    wired_app._compile_page("index")
    sent: list[tuple[type, tuple, str]] = []
    monkeypatch.setattr(
        telemetry,
        "send_error",
        lambda error, context: sent.append((type(error), error.args, context)),
    )
    handled: list[Exception] = []

    def handler(ex: Exception) -> None:
        handled.append(ex)
        if handler_raises:
            msg = "handler broke"
            raise RuntimeError(msg)

    real_base_state_processor.backend_exception_handler = handler
    wired_app.backend_exception_handler = handler
    cookie_key = f"{AuthState.get_full_name()}.auth{FIELD_MARKER}"
    boot = _boot_event(
        Event.from_event_type(State.hydrate_and_load())[0].name,  # pyright: ignore[reportCallIssue]
        {"vars": {cookie_key: "expired"}},
    )
    with caplog.at_level(logging.ERROR):
        async with real_base_state_processor as processor:
            await _send(processor, token, boot)

    assert [(type(e), e.args) for e in handled] == [(KeyError, ("expired",))]
    assert sent == [(KeyError, ("expired",), "backend")]
    assert [
        (r.name, r.levelno, r.getMessage(), repr(r.exc_info and r.exc_info[1]))
        for r in caplog.records
    ] == expected_logs
    state_name = State.get_full_name()
    hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER
    snapshot = dict(emitted_deltas[0][1])
    assert snapshot.pop(AuthState.get_full_name()) == {"auth" + FIELD_MARKER: "expired"}
    assert snapshot[state_name][hydrated_key] is False
    assert [d for _, d in emitted_deltas[1:]] == [
        {AuthState.get_full_name(): {"auth" + FIELD_MARKER: "expired"}},
        {state_name: {hydrated_key: True}},
    ]
    assert emitted_events == []


async def test_hydrate_and_load_diffs_against_compiled_defaults(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """With matching initialState hashes only vars that differ from the defaults are sent.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """

    class CookieState(State):
        flavor: str = rx.Cookie("plain")
        loads: int = 0
        ratio: float = 1.0
        ordered: dict[str, int] = {"alpha": 1, "beta": 2}

        @event
        def set_python_equal_values(self):
            # Python-equal to the defaults, but JSON-distinct: key order is
            # observable, e.g. in rx.foreach.
            self.ratio = 1
            self.ordered = {"beta": 2, "alpha": 1}

    wired_app.add_page(lambda: rx.text(CookieState.flavor), route="/")
    wired_app._compile_page("index")
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]
    cookie_key = f"{CookieState.get_full_name()}.flavor{FIELD_MARKER}"
    state_name = State.get_full_name()
    compiled = compile_state(State)
    hashes = state_snapshot_hashes(compiled)

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token,
            _boot_event(
                boot_name, {"vars": {cookie_key: "chocolate"}, "hashes": hashes}
            ),
        )
        await future.wait_all()

    snapshot = emitted_deltas[0][1]
    # Only the navigation router vars and the changed cookie var differ from
    # the compiled defaults.
    assert set(snapshot) == {state_name, CookieState.get_full_name()}
    assert set(snapshot[state_name]) == {
        var + FIELD_MARKER
        for var in (
            "rx_router_page",
            "rx_router_url",
            "rx_router_route_id",
            CompileVars.IS_HYDRATED,
        )
    }
    assert snapshot[CookieState.get_full_name()] == {
        "flavor" + FIELD_MARKER: "chocolate"
    }

    # Values that are Python-equal but serialize differently are still sent.
    emitted_deltas.clear()
    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(
                token, Event.from_event_type(CookieState.set_python_equal_values())[0]
            )
        ).wait_all()
        emitted_deltas.clear()
        future = await processor.enqueue(
            token, _boot_event(boot_name, {"hashes": hashes})
        )
        await future.wait_all()
    snapshot = emitted_deltas[0][1]
    assert snapshot[CookieState.get_full_name()]["ratio" + FIELD_MARKER] == 1
    assert list(snapshot[CookieState.get_full_name()]["ordered" + FIELD_MARKER]) == [
        "beta",
        "alpha",
    ]

    # Hashes compiled against a different set of states (a different names
    # digest) fall back to the full snapshot.
    emitted_deltas.clear()
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, _boot_event(boot_name, {"hashes": ["0" * 16, *hashes[1:]]})
        )
        await future.wait_all()
    snapshot = emitted_deltas[0][1]
    assert "loads" + FIELD_MARKER in snapshot[CookieState.get_full_name()]

    # A matching names digest with a truncated hash list is malformed and
    # also falls back to the full snapshot instead of failing the event.
    emitted_deltas.clear()
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, _boot_event(boot_name, {"hashes": hashes[:-1]})
        )
        await future.wait_all()
    snapshot = emitted_deltas[0][1]
    assert "loads" + FIELD_MARKER in snapshot[CookieState.get_full_name()]


async def test_hydrate_and_load_survives_var_raising_on_uncached_defaults(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """A var raising while a backend that did not compile computes the defaults does not stop hydration.

    The full snapshot is sent instead of a diff, and the defaults are computed
    again on the next hydrate.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        emitted_events: List to capture emitted events.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """
    service = {"up": True}

    class ServiceState(State):
        loads: int = 0

        @event
        def on_load_handler(self):
            self.loads += 1

        @rx.var
        def status(self) -> str:
            if not service["up"]:
                msg = "service down"
                raise ConnectionError(msg)
            return "up"

    wired_app.add_page(
        lambda: rx.text(ServiceState.loads),
        route="/",
        on_load=ServiceState.on_load_handler,
    )
    wired_app._compile_page("index")
    hashes = state_snapshot_hashes(compile_state(State))
    # The backend runs in a process that did not compile the frontend.
    monkeypatch.delitem(_initial_snapshot_cache, State)
    errors: list[Exception] = []
    real_base_state_processor.backend_exception_handler = errors.append
    wired_app.backend_exception_handler = errors.append
    boot = _boot_event(
        Event.from_event_type(State.hydrate_and_load())[0].name,  # pyright: ignore[reportCallIssue]
        {"hashes": hashes},
    )
    service["up"] = False
    async with real_base_state_processor as processor:
        await _send(processor, token, boot)

    assert [(type(e), e.args) for e in errors] == [(ConnectionError, ("service down",))]
    state_name = State.get_full_name()
    hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER
    snapshot = emitted_deltas[0][1]
    # Sent in full: without the defaults nothing can be left out.
    assert snapshot[ServiceState.get_full_name()] == {"loads" + FIELD_MARKER: 0}
    assert snapshot[state_name][hydrated_key] is False
    assert [d for _, d in emitted_deltas[1:]] == [
        {state_name: {hydrated_key: False}},
        {ServiceState.get_full_name(): {"loads" + FIELD_MARKER: 1}},
        {state_name: {hydrated_key: True}},
    ]
    assert emitted_events == []
    assert State not in _initial_snapshot_cache

    service["up"] = True
    errors.clear()
    emitted_deltas.clear()
    async with real_base_state_processor as processor:
        await _send(processor, token, boot)

    assert errors == []
    # The defaults are computed now, so only what differs from them is sent.
    assert emitted_deltas[0][1][ServiceState.get_full_name()] == {
        "loads" + FIELD_MARKER: 1
    }
    assert _initial_snapshot_cache[State].hashes == dict(
        zip(sorted(compile_state(State)), hashes[1:], strict=True)
    )


async def test_hydrate_keeps_storage_write_guard_for_mismatched_substate(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A full substate snapshot must not persist its client-storage defaults.

    Args:
        wired_app: The app wired to the state manager.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured deltas.
        token: The client token.
    """

    class StorageState(State):
        local: str = rx.LocalStorage("local-default")
        session: str = rx.SessionStorage("session-default")
        cookie: str = rx.Cookie("cookie-default")

    wired_app.add_page(lambda: rx.text(StorageState.local), route="/")
    wired_app._compile_page("index")
    compiled = compile_state(State)
    hashes = state_snapshot_hashes(compiled)
    hashes[sorted(compiled).index(StorageState.get_full_name()) + 1] = "mismatch"
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]

    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(token, _boot_event(boot_name, {"hashes": hashes}))
        ).wait_all()

    snapshot = emitted_deltas[0][1]
    assert (
        snapshot[State.get_full_name()][CompileVars.IS_HYDRATED + FIELD_MARKER] is False
    )
    assert snapshot[StorageState.get_full_name()] == {
        "local" + FIELD_MARKER: "local-default",
        "session" + FIELD_MARKER: "session-default",
        "cookie" + FIELD_MARKER: "cookie-default",
    }


@pytest.mark.parametrize("storage", [rx.LocalStorage, rx.SessionStorage, rx.Cookie])
@pytest.mark.parametrize("cached", [True, False])
@pytest.mark.parametrize("asynchronous", [True, False])
@pytest.mark.parametrize("with_load", [True, False])
@pytest.mark.parametrize("with_hashes", [True, False])
@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_hydrate_delivers_computed_var_mutations(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    storage: type[rx.LocalStorage] | type[rx.SessionStorage] | type[rx.Cookie],
    cached: bool,
    asynchronous: bool,
    with_load: bool,
    with_hashes: bool,
):
    """Snapshot evaluation preserves storage and plain-var writes for delivery.

    Args:
        wired_app: The app wired to the state manager.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured deltas.
        token: The client token.
        storage: The client-storage type.
        cached: Whether to cache the computed var.
        asynchronous: Whether its evaluation is asynchronous.
        with_load: Whether the page has an on-load handler.
        with_hashes: Whether this is the first boot or a reconnect.
    """

    class StorageState(State):
        value: str = storage("")
        status: str = "initial"
        loaded_value: str = "initial"

        @rx.var
        def before_validation(self) -> str:
            """Expose values captured before the validating computed var runs.

            Returns:
                The status and storage value.
            """
            return f"{self.status}:{self.value}"

        def _sanitize(self) -> str:
            """Clear rejected storage and update a plain var.

            Returns:
                The current storage value.
            """
            if self.value == "bad":
                self.value = ""
                self.status = "cleared"
            return self.value

        if asynchronous:

            @rx.var(cache=cached)
            async def checked(self) -> str:  # pyright: ignore[reportRedeclaration]
                """Validate storage asynchronously.

                Returns:
                    The current storage value.
                """
                await asyncio.sleep(0)
                return self._sanitize()

        else:

            @rx.var(cache=cached)
            def checked(self) -> str:
                """Validate storage.

                Returns:
                    The current storage value.
                """
                return self._sanitize()

        @event
        def load(self):
            """Record the normalized value seen by on-load handlers."""
            self.loaded_value = self.value

    wired_app.add_page(
        lambda: rx.text(StorageState.checked, StorageState.before_validation),
        route="/",
        on_load=StorageState.load if with_load else None,
    )
    wired_app._compile_page("index")
    hashes = state_snapshot_hashes(compile_state(State))
    name = StorageState.get_full_name()
    key = "value" + FIELD_MARKER
    payload: dict[str, Any] = {"vars": {f"{name}.{key}": "bad"}}
    if with_hashes:
        payload["hashes"] = hashes
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]

    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(token, _boot_event(boot_name, payload))
        ).wait_all()

    snapshot = emitted_deltas[0][1]
    assert snapshot.get(name, {}).get(key, "") == ""
    assert snapshot[name]["status" + FIELD_MARKER] == "cleared"
    assert snapshot[name]["before_validation" + FIELD_MARKER] == "cleared:"
    assert any(
        delta.get(name, {}).get(key) == ""
        and delta.get(State.get_full_name(), {}).get(
            CompileVars.IS_HYDRATED + FIELD_MARKER
        )
        is not False
        for _, delta in emitted_deltas[1:]
    )
    if with_load:
        assert any(
            delta.get(name, {}).get("loaded_value" + FIELD_MARKER) == ""
            for _, delta in emitted_deltas[1:]
        )
    async with _read_back(real_base_state_processor, token) as root:
        stored = await root.get_state(StorageState)
        assert stored.value == ""
        assert stored.status == "cleared"
        assert stored.loaded_value == ("" if with_load else "initial")


@pytest.mark.parametrize("with_load", [True, False])
@pytest.mark.parametrize("with_hashes", [True, False])
@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_hydrate_passes_client_storage_through_get_delta(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    with_load: bool,
    with_hashes: bool,
):
    """A get_delta override sees the browser's client storage at boot, once.

    Overrides reconcile client storage there (reflex-enterprise checks its
    OIDC token hash), so the boot values must reach them as
    update_vars_internal's did, in a delta the browser may persist, without
    writing back the defaults of values the browser does not hold.

    Args:
        wired_app: The app wired to the state manager.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured deltas.
        token: The client token.
        with_load: Whether the page has an on-load handler.
        with_hashes: Whether this is the first boot or a reconnect.
    """
    key = "token_hash" + FIELD_MARKER
    seen: list[str] = []

    class ReconcileState(State):
        token_hash: str = rx.LocalStorage("")
        unset: str = rx.Cookie("unset-default")

        @_override_base_method
        def get_delta(self) -> Delta:
            """Record the token hash passing through and replace a stale one.

            Returns:
                The delta, with a stale token hash reconciled.
            """
            delta = super().get_delta()
            subdelta = delta.get(self.get_full_name(), {})
            if (value := subdelta.get(key)) is not None:
                seen.append(value)
                if value == "stale":
                    subdelta[key] = "fresh"
            return delta

        @event
        def load(self):
            """Provide an on-load event."""

    wired_app.add_page(
        lambda: rx.text(ReconcileState.token_hash, ReconcileState.unset),
        route="/",
        on_load=ReconcileState.load if with_load else None,
    )
    wired_app._compile_page("index")
    name = ReconcileState.get_full_name()
    payload: dict[str, Any] = {"vars": {f"{name}.{key}": "stale"}}
    if with_hashes:
        payload["hashes"] = state_snapshot_hashes(compile_state(State))
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]

    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(token, _boot_event(boot_name, payload))
        ).wait_all()

    assert seen == ["stale"]
    hydrated_key = CompileVars.IS_HYDRATED + FIELD_MARKER
    assert emitted_deltas[0][1][State.get_full_name()][hydrated_key] is False
    persisted = [
        delta[name]
        for _, delta in emitted_deltas[1:]
        if name in delta
        and delta.get(State.get_full_name(), {}).get(hydrated_key) is not False
    ]
    assert any(subdelta.get(key) == "fresh" for subdelta in persisted)
    assert not any("unset" + FIELD_MARKER in subdelta for subdelta in persisted)


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_hydrate_computes_client_storage_dependents_once(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """Computed vars depending on browser storage are evaluated once per hydrate.

    The snapshot already computes them from the browser's values, so passing
    those values through get_delta again must not recompute them.

    Args:
        wired_app: The app wired to the state manager.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured deltas.
        token: The client token.
    """
    calls: collections.Counter[str] = collections.Counter()

    class StorageState(State):
        value: str = rx.LocalStorage("")

        @rx.var(cache=True)
        def upper(self) -> str:
            calls["upper"] += 1
            return self.value.upper()

        @rx.var(cache=False)
        def length(self) -> int:
            calls["length"] += 1
            return len(self.value)

    class DependentState(State):
        @rx.var(cache=True)
        async def copy(self) -> str:
            calls["copy"] += 1
            return (await self.get_state(StorageState)).value

    wired_app.add_page(
        lambda: rx.text(StorageState.upper, StorageState.length, DependentState.copy),
        route="/",
    )
    wired_app._compile_page("index")
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]
    payload = {"vars": {f"{StorageState.get_full_name()}.value{FIELD_MARKER}": "abc"}}

    async def hydrate(payload: dict[str, Any]) -> collections.Counter[str]:
        """Hydrate and count the computed var evaluations.

        Args:
            payload: The boot event payload.

        Returns:
            The evaluations per computed var.
        """
        calls.clear()
        async with real_base_state_processor as processor:
            await (
                await processor.enqueue(token, _boot_event(boot_name, payload))
            ).wait_all()
        return calls.copy()

    without_storage = await hydrate({})
    with_storage = await hydrate(payload)

    assert with_storage["upper"] == 1
    assert with_storage["copy"] == 1
    assert with_storage["length"] == without_storage["length"]
    sent = {
        key: value
        for _, delta in emitted_deltas
        for key, value in {
            **delta.get(StorageState.get_full_name(), {}),
            **delta.get(DependentState.get_full_name(), {}),
        }.items()
    }
    assert sent["upper" + FIELD_MARKER] == "ABC"
    assert sent["copy" + FIELD_MARKER] == "abc"


async def test_hydrate_cleans_client_storage_when_get_delta_raises(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A get_delta override raising on browser storage leaves no dirty fields behind.

    Args:
        wired_app: The app wired to the state manager.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured deltas.
        token: The client token.
    """
    key = "value" + FIELD_MARKER
    seen: list[str] = []
    handled: list[Exception] = []

    class StorageState(State):
        value: str = rx.LocalStorage("")

        @_override_base_method
        def get_delta(self) -> Delta:
            """Raise the first time the browser's value passes through.

            Returns:
                The delta.

            Raises:
                RuntimeError: On the first browser value.
            """
            delta = super().get_delta()
            if (value := delta.get(self.get_full_name(), {}).get(key)) is not None:
                seen.append(value)
                if len(seen) == 1:
                    msg = "boom"
                    raise RuntimeError(msg)
            return delta

        @event
        def noop(self):
            """Change nothing."""

    real_base_state_processor.backend_exception_handler = handled.append
    wired_app.add_page(lambda: rx.text(StorageState.value), route="/")
    wired_app._compile_page("index")
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]
    payload = {"vars": {f"{StorageState.get_full_name()}.{key}": "abc"}}

    async with real_base_state_processor as processor:
        await processor.enqueue(token, _boot_event(boot_name, payload))
        await processor.join(5)
        emitted_deltas.clear()
        await _send(processor, token, Event.from_event_type(StorageState.noop())[0])

    assert [type(ex) for ex in handled] == [RuntimeError]
    assert seen == ["abc"]
    assert not any(
        key in delta.get(StorageState.get_full_name(), {})
        for _, delta in emitted_deltas
    )


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_navigation_does_not_cancel_the_hydrate_snapshot(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A navigation queued while hydrate_and_load waits for the lock still gets the snapshot.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """

    class CounterState(State):
        count: int = 0
        loads: list[str] = []

        @event
        def increment(self):
            self.count += 1

        @event
        def load_a(self):
            self.loads = [*self.loads, "a"]

        @event
        def load_b(self):
            self.loads = [*self.loads, "b"]

    wired_app.add_page(lambda: rx.text("a"), route="/", on_load=CounterState.load_a)
    wired_app.add_page(
        lambda: rx.text("b"), route="/page-b", on_load=CounterState.load_b
    )
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]
    count_key = "count" + FIELD_MARKER
    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None

    async with real_base_state_processor as processor:
        await _send(
            processor, token, _client_event(CounterState.increment(), _view("/"))
        )
        emitted_deltas.clear()

        # Hold the lock so the navigation is queued before the hydrate runs.
        async with root_ctx.state_manager.modify_state(
            BaseStateToken(ident=token, cls=State)
        ):
            hydrate = await processor.enqueue(token, _boot_event(boot_name, {}))
            navigation = await processor.enqueue(
                token,
                _client_event(OnLoadInternalState.on_load_internal(), _view("/page-b")),
            )
        await asyncio.wait_for(navigation.wait_all(), timeout=10)
        await asyncio.wait_for(hydrate.wait_all(), timeout=10)

    assert any(
        delta.get(CounterState.get_full_name(), {}).get(count_key) == 1
        for _, delta in emitted_deltas
    ), "the hydrate snapshot carrying the persisted count was never sent"
    async with _read_back(real_base_state_processor, token) as root:
        # "a" is from the first event's rehydrate; the reload's stale on_load
        # work is dropped in favor of the navigation.
        assert (await root.get_state(CounterState)).loads == ["a", "b"]
        assert (await root.get_state(State)).is_hydrated is True


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_reconnect_cancels_stale_on_load_without_load_events(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A reconnect on a page without on_load handlers still cancels the stale on_load chain.

    Reloading onto a page with no on_load handlers while the previous page's
    on_load chain is still running must cancel that chain, as a navigation
    does, so its stale work cannot change the session after the reload is
    hydrated.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    started = asyncio.Event()
    cancelled = asyncio.Event()

    class SlowLoadState(State):
        seen: str = ""

        @event
        async def slow_load(self):
            self.seen = "started"
            yield
            # The state lock stays held through the sleep, so the reconnect's
            # hydrate can only get past it by cancelling this chain on enqueue.
            started.set()
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                cancelled.set()
                raise
            self.seen = "stale-finished"

    wired_app.add_page(
        lambda: rx.text("slow"), route="/", on_load=SlowLoadState.slow_load
    )
    wired_app.add_page(lambda: rx.text("plain"), route="/plain")
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name  # pyright: ignore[reportCallIssue]

    async with real_base_state_processor as processor:
        stale = await processor.enqueue(
            token, _client_event(OnLoadInternalState.on_load_internal(), _view("/"))
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        reconnect = await processor.enqueue(
            token, Event(name=boot_name, payload={}, router_data=_view("/plain"))
        )
        await asyncio.wait_for(cancelled.wait(), timeout=5)
        await asyncio.wait_for(reconnect.wait_all(), timeout=10)
        assert stale.done()

    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(SlowLoadState)).seen != "stale-finished"
        assert (await root.get_state(State)).is_hydrated is True


@pytest.fixture
async def namespace(wired_app: App, token: str):
    """Connect a client and release the token manager's Redis subscriptions.

    Args:
        wired_app: The app sharing the processor's state manager.
        token: The client token.

    Yields:
        The connected event namespace.
    """
    namespace = EventNamespace("/_event", wired_app)
    async with managed_tokens(namespace._token_manager):
        await namespace._token_manager.link_token_to_sid(token, "sid")
        yield namespace


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
@pytest.mark.parametrize("self_chain", [False, True])
@pytest.mark.parametrize("rehydrate", [False, True])
@pytest.mark.parametrize("supersedes", [False, True])
async def test_disconnect_cancels_page_load_chain(
    wired_app: App,
    namespace: EventNamespace,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    self_chain: bool,
    rehydrate: bool,
    supersedes: bool,
):
    """Disconnect cancels a running load even after its root handler has returned.

    Args:
        wired_app: The app sharing the processor's state manager.
        namespace: The connected event namespace.
        real_base_state_processor: The real event processor.
        token: The client token.
        self_chain: Whether to reach the suspended handler through a self-chain.
        rehydrate: Whether an ordinary routed event triggers the page load.
        supersedes: Whether the user's load handler also supersedes earlier calls.
    """
    started = asyncio.Event()
    cancelled = asyncio.Event()
    invocations = 0

    class DisconnectState(State):
        @event
        def ordinary(self):
            """Trigger compatibility hydration on a fresh client state."""

        @event(supersedes=supersedes)
        async def load(self):
            """Suspend a load or its self-chained successor until cancellation.

            Yields:
                A successor event or an empty update before suspending.
            """
            nonlocal invocations
            invocations += 1
            if self_chain and invocations == 1:
                yield DisconnectState.load
                return
            yield
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

    wired_app.add_page(lambda: rx.text("load"), route="/", on_load=DisconnectState.load)
    wired_app._event_processor = real_base_state_processor

    async with real_base_state_processor as processor:
        stale = await processor.enqueue(
            token,
            _client_event(
                DisconnectState.ordinary()
                if rehydrate
                else OnLoadInternalState.on_load_internal(),
                _view("/"),
            ),
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        cleanup = namespace.on_disconnect("sid")
        assert cleanup is not None
        await cleanup
        await asyncio.wait_for(cancelled.wait(), timeout=1)
        await asyncio.wait_for(stale.wait_all(), timeout=5)
        assert invocations == (2 if self_chain else 1)
        # Cancellation releases the lock so a later connection can use the state.
        async with _read_back(processor, token) as root:
            assert await root.get_state(DisconnectState) is not None
        await asyncio.sleep(0)
        assert not processor._superseded


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
@pytest.mark.parametrize("disconnect", [False, True])
async def test_disconnect_during_inline_hydration(
    wired_app: App,
    namespace: EventNamespace,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    disconnect: bool,
):
    """A disconnect during the hydration emit prevents late page-load work.

    Args:
        wired_app: The app sharing the processor's state manager.
        namespace: The connected event namespace.
        real_base_state_processor: The real event processor.
        token: The client token.
        disconnect: Whether to disconnect while sending the hydration update.
    """
    sending = asyncio.Event()
    release = asyncio.Event()
    invocations = []

    class InlineHydrationState(State):
        @event
        def ordinary(self):
            """Record that independent work still runs after hydration."""
            invocations.append("ordinary")

        @event
        def load(self):
            """Record whether the page load ran."""
            invocations.append("load")

    async def pause_emit(token: str, delta: Mapping[str, Mapping[str, Any]]) -> None:
        """Pause sending the hydration snapshot.

        Args:
            token: The client token.
            delta: The state update.
        """
        sending.set()
        await release.wait()

    processor = real_base_state_processor
    assert processor._root_context is not None
    processor._set_root_context(
        dataclasses.replace(processor._root_context, emit_delta_impl=pause_emit)
    )
    wired_app.add_page(
        lambda: rx.text("load"), route="/", on_load=InlineHydrationState.load
    )
    wired_app._event_processor = processor

    async with processor:
        ordinary = await processor.enqueue(
            token, _client_event(InlineHydrationState.ordinary(), _view("/"))
        )
        try:
            await asyncio.wait_for(sending.wait(), timeout=5)
            if disconnect:
                cleanup = namespace.on_disconnect("sid")
                assert cleanup is not None
                await cleanup
                await namespace._token_manager.link_token_to_sid(token, "new-sid")
        finally:
            release.set()
        await asyncio.wait_for(ordinary.wait_all(), timeout=5)
        await asyncio.sleep(0)
        assert not processor._pending_hydrates
        assert not processor._superseded

    assert invocations == (["ordinary"] if disconnect else ["ordinary", "load"])


@pytest.mark.parametrize("disconnect", [False, True])
async def test_disconnect_cancels_queued_hydrate(
    wired_app: App,
    namespace: EventNamespace,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    disconnect: bool,
):
    """A disconnect before hydration starts must not launch a page-load chain.

    Args:
        wired_app: The app sharing the processor's state manager.
        namespace: The connected event namespace.
        real_base_state_processor: The real event processor.
        token: The client token.
        disconnect: Whether the client disconnects before hydration runs.
    """
    loads = []

    class DisconnectState(State):
        @event
        def load(self):
            """Record that the page-load handler ran."""
            loads.append("loaded")

    wired_app.add_page(lambda: rx.text("load"), route="/", on_load=DisconnectState.load)
    wired_app._event_processor = real_base_state_processor
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, _client_event(State.hydrate_and_load(), _view("/"))
        )
        if disconnect:
            cleanup = namespace.on_disconnect("sid")
            assert cleanup is not None
            await cleanup
            assert future.cancelled()
        else:
            await asyncio.wait_for(future.wait_all(), timeout=5)
    assert loads == ([] if disconnect else ["loaded"])
    assert not processor._pending_hydrates


@pytest.mark.parametrize("routed", [False, True])
async def test_disconnect_preserves_independent_events(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    routed: bool,
):
    """Independent foreground and background work survives another chain's disconnect.

    Args:
        wired_app: The app sharing the processor's state manager.
        real_base_state_processor: The real event processor.
        token: The client token.
        routed: Whether the foreground event also schedules compatibility page loads.
    """
    started = {name: asyncio.Event() for name in ("foreground", "background", "other")}
    release = asyncio.Event()
    finished = []
    loads = []

    class IndependentState(State):
        @event
        def load(self):
            """Record whether the disconnected page-load work ran."""
            loads.append("loaded")

        @event
        async def foreground(self, name: str):
            """Wait for release and record the named foreground invocation.

            Args:
                name: The invocation to record.
            """
            started[name].set()
            await release.wait()
            finished.append(name)

        @event(background=True)
        async def background(self):
            """Wait for release independently of the page-load lifecycle."""
            started["background"].set()
            await release.wait()
            finished.append("background")

    wired_app.add_page(
        lambda: rx.text("load"), route="/", on_load=IndependentState.load
    )
    async with real_base_state_processor as processor:
        # Start the background event before the foreground handler holds the lock.
        background = await processor.enqueue(
            token, Event.from_event_type(IndependentState.background())[0]
        )
        await asyncio.wait_for(started["background"].wait(), timeout=5)
        foreground = await processor.enqueue(
            token,
            _client_event(IndependentState.foreground("foreground"), _view("/"))
            if routed
            else Event.from_event_type(IndependentState.foreground("foreground"))[0],
        )
        other = await processor.enqueue(
            "other-token",
            Event.from_event_type(IndependentState.foreground("other"))[0],
        )
        await asyncio.wait_for(
            asyncio.gather(*(signal.wait() for signal in started.values())), timeout=5
        )
        processor._on_disconnect(token)
        assert not any(future.cancelled() for future in (background, foreground, other))
        release.set()
        await asyncio.wait_for(
            asyncio.gather(
                *(future.wait_all() for future in (background, foreground, other))
            ),
            timeout=5,
        )
    assert sorted(finished) == ["background", "foreground", "other"]
    assert not loads


@pytest.mark.parametrize("storage", [rx.LocalStorage, rx.SessionStorage, rx.Cookie])
@pytest.mark.parametrize("assignment", ["before", "after", "after_output"])
@pytest.mark.parametrize("with_load", [True, False])
@pytest.mark.parametrize("with_hashes", [True, False])
@pytest.mark.parametrize("client_value", ["stale", "fresh"])
@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_hydrate_delivers_storage_override_assignments(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    storage: type[rx.LocalStorage] | type[rx.SessionStorage] | type[rx.Cookie],
    assignment: str,
    with_load: bool,
    with_hashes: bool,
    client_value: str,
):
    """Deliver real storage assignments and their cached dependents during hydration.

    Args:
        wired_app: The configured app.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured client updates.
        token: The client token.
        storage: The storage implementation.
        assignment: Whether the assignment precedes or follows delta creation.
        with_load: Whether the page has an on-load handler.
        with_hashes: Whether compiled defaults accompany hydration.
        client_value: The browser value.
    """
    calls = collections.Counter()

    class StorageState(State):
        value: str = storage("")
        unset: str = rx.Cookie("unset-default")
        _reconciled: bool = False

        @_override_base_method
        def get_delta(self) -> Delta:
            """Normalize a stale value once, before or after the base traversal.

            Returns:
                The unmodified base delta.
            """
            correct = (
                "value" in self.dirty_vars
                and self.value == "stale"
                and not self._reconciled
            )
            if correct and assignment == "before":
                self.value = "fresh"
                self._reconciled = True
            delta = super().get_delta()
            if correct and assignment != "before":
                self.value = "fresh"
                self._reconciled = True
                if assignment == "after_output":
                    delta[self.get_full_name()]["value" + FIELD_MARKER] = self.value
            return delta

        @rx.var(cache=True)
        def same_state(self) -> str:
            """Read the normalized storage value in the same state.

            Returns:
                The current backend storage value.
            """
            calls["same"] += 1
            return self.value

        @event
        def load(self):
            """Provide an on-load handler."""

    class DependentState(State):
        @rx.var(cache=True, auto_deps=False)
        async def sibling(self) -> str:
            """Read the normalized storage value from another branch.

            Returns:
                The current backend storage value.
            """
            calls["sibling"] += 1
            return (await self.get_state(StorageState)).value

    DependentState.computed_vars["sibling"].add_dependency(
        DependentState,
        StorageState.value,  # pyright: ignore[reportArgumentType]
    )
    wired_app.add_page(
        lambda: rx.text(
            StorageState.value, StorageState.same_state, DependentState.sibling
        ),
        route="/",
        on_load=StorageState.load if with_load else None,
    )
    wired_app._compile_page("index")
    name = StorageState.get_full_name()
    key = "value" + FIELD_MARKER
    payload: dict[str, Any] = {"vars": {f"{name}.{key}": client_value}}
    if with_hashes:
        payload["hashes"] = state_snapshot_hashes(compile_state(State))
    calls.clear()
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name
    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(token, _boot_event(boot_name, payload))
        ).wait_all()

    # Preserve the public return contract: a synchronous value collected before
    # an after-super assignment is not rewritten after the override returns.
    for state_name, var_name in (
        (name, "value"),
        (name, "same_state"),
        (DependentState.get_full_name(), "sibling"),
    ):
        values = [
            delta[state_name][var_name + FIELD_MARKER]
            for _, delta in emitted_deltas
            if var_name + FIELD_MARKER in delta.get(state_name, {})
        ]
        expected = (
            "stale"
            if client_value == "stale"
            and (
                (var_name == "value" and assignment == "after")
                or (var_name == "same_state" and assignment != "before")
            )
            else "fresh"
        )
        assert values[-1] == expected
    assert not any(
        "unset" + FIELD_MARKER in delta.get(name, {}) for _, delta in emitted_deltas[1:]
    )
    if client_value == "fresh":
        assert calls == {"same": 1, "sibling": 1}
    async with _read_back(real_base_state_processor, token) as root:
        stored = await root.get_state(StorageState)
        dependent = await root.get_state(DependentState)
        assert stored.value == stored.same_state == "fresh"
        assert await dependent.sibling == "fresh"


@pytest.mark.parametrize("mode", ["rewrite", "drop_key", "drop_state"])
@pytest.mark.parametrize("mutate", [False, True])
async def test_hydrate_keeps_override_output_filters(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    mode: str,
    mutate: bool,
):
    """Keep outgoing filters separate from actual backend assignments.

    Args:
        wired_app: The configured app.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured client updates.
        token: The client token.
        mode: How the override filters the output.
        mutate: Whether the override also assigns a backend field.
    """
    seen = []
    key = "value" + FIELD_MARKER

    class StorageState(State):
        value: str = rx.LocalStorage("")

        @_override_base_method
        def get_delta(self) -> Delta:
            """Filter a storage value without copying the filtered value into state.

            Returns:
                The filtered delta.
            """
            filter_output = "value" in self.dirty_vars and self.value == "stale"
            if mutate and filter_output:
                self.value = "fresh"
            delta = super().get_delta()
            subdelta = delta.get(self.get_full_name(), {})
            if key in subdelta:
                seen.append(subdelta[key])
            if key in subdelta and filter_output:
                if mode == "rewrite":
                    subdelta[key] = "public-placeholder"
                elif mode == "drop_key":
                    subdelta.pop(key)
                else:
                    delta.pop(self.get_full_name())
            return delta

    wired_app.add_page(lambda: rx.text(StorageState.value), route="/")
    wired_app._compile_page("index")
    name = StorageState.get_full_name()
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name
    payload = {"vars": {f"{name}.{key}": "stale"}}
    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(token, _boot_event(boot_name, payload))
        ).wait_all()
    outgoing = [
        delta[name][key]
        for _, delta in emitted_deltas[1:]
        if key in delta.get(name, {})
    ]
    assert outgoing == (["public-placeholder"] if mode == "rewrite" else [])
    if not mutate:
        assert seen == ["stale"]
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(StorageState)).value == (
            "fresh" if mutate else "stale"
        )


async def test_hydrate_cleans_storage_when_correction_emit_fails(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A failed correction send leaves no synthetic dirtiness on the next event.

    Args:
        wired_app: The configured app.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured client updates.
        token: The client token.
    """
    seen = []
    handled = []
    key = "value" + FIELD_MARKER

    class StorageState(State):
        value: str = rx.LocalStorage("")

        @_override_base_method
        def get_delta(self) -> Delta:
            """Record storage-bearing deltas.

            Returns:
                The base delta.
            """
            delta = super().get_delta()
            if key in delta.get(self.get_full_name(), {}):
                seen.append(self.value)
            return delta

        @event
        def noop(self):
            """Leave the state unchanged."""

    name = StorageState.get_full_name()
    failed = False

    async def failing_emit(  # noqa: RUF029
        client_token: str, delta: Mapping[str, Mapping[str, Any]]
    ) -> None:
        """Fail the first persist-eligible storage delta.

        Args:
            client_token: The receiving client.
            delta: The outgoing update.

        Raises:
            RuntimeError: On the first storage correction.
        """
        nonlocal failed
        guarded = (
            delta.get(State.get_full_name(), {}).get("is_hydrated" + FIELD_MARKER)
            is False
        )
        if not failed and not guarded and key in delta.get(name, {}):
            failed = True
            message = "correction send failed"
            raise RuntimeError(message)
        emitted_deltas.append((client_token, delta))

    assert real_base_state_processor._root_context is not None
    real_base_state_processor._set_root_context(
        dataclasses.replace(
            real_base_state_processor._root_context, emit_delta_impl=failing_emit
        )
    )
    real_base_state_processor.backend_exception_handler = handled.append
    wired_app.add_page(lambda: rx.text(StorageState.value), route="/")
    wired_app._compile_page("index")
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name
    async with real_base_state_processor as processor:
        await processor.enqueue(
            token, _boot_event(boot_name, {"vars": {f"{name}.{key}": "browser"}})
        )
        await processor.join(5)
        emitted_deltas.clear()
        await _send(processor, token, Event.from_event_type(StorageState.noop())[0])
    assert failed
    assert [type(error) for error in handled] == [RuntimeError]
    assert seen == ["browser"]
    assert not any(key in delta.get(name, {}) for _, delta in emitted_deltas)


@pytest.mark.parametrize("hide_status", [False, True])
async def test_hydrate_replays_override_side_effects_once(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
    hide_status: bool,
):
    """Preserve one-shot effects and omissions for fields assigned during replay.

    Args:
        wired_app: The configured app.
        real_base_state_processor: The event processor.
        emitted_deltas: Captured client updates.
        token: The client token.
        hide_status: Whether the override omits its newly assigned status.
    """

    class StorageState(State):
        value: str = rx.LocalStorage("")
        revision: int = 0
        status: str = "initial"

        @rx.var(cache=True)
        def upper(self) -> str:
            """Return the cached normalized value.

            Returns:
                The uppercase storage value.
            """
            return self.value.upper()

        @_override_base_method
        def get_delta(self) -> Delta:
            """Normalize storage and retain the override's field filter.

            Returns:
                The filtered delta.
            """
            dirty = "value" in self.dirty_vars
            changed = dirty and self.value != self.value.strip()
            if dirty:
                self.value = self.value.strip()
                self.revision += 1
            if changed:
                self.status = "normalized"
            delta = super().get_delta()
            if hide_status and changed:
                delta.get(self.get_full_name(), {}).pop("status" + FIELD_MARKER, None)
                delta.get(self.get_full_name(), {}).pop("upper" + FIELD_MARKER, None)
            return delta

    wired_app.add_page(
        lambda: rx.text(StorageState.value, StorageState.revision, StorageState.upper),
        route="/",
    )
    wired_app._compile_page("index")
    name = StorageState.get_full_name()
    boot_name = Event.from_event_type(State.hydrate_and_load())[0].name
    payload = {"vars": {f"{name}.value{FIELD_MARKER}": " browser "}}
    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(token, _boot_event(boot_name, payload))
        ).wait_all()
    corrections = [delta.get(name, {}) for _, delta in emitted_deltas[1:]]
    assert [
        d["revision" + FIELD_MARKER]
        for d in corrections
        if "revision" + FIELD_MARKER in d
    ] == [1]
    if hide_status:
        assert not any("status" + FIELD_MARKER in d for d in corrections)
        assert not any("upper" + FIELD_MARKER in d for d in corrections)
    async with _read_back(real_base_state_processor, token) as root:
        state = await root.get_state(StorageState)
        assert state.value == "browser"
        assert state.revision == 1


async def test_handler_return_value_resolves_future(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A non-event return value resolves the event's future after the delta.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """

    class ReturnState(State):
        n: int = 0

        @event
        def compute(self, x: int) -> int:
            self.n = x
            return x * 2

        @event
        async def compute_async(self, x: int) -> dict[str, int]:
            self.n = x
            return {"doubled": x * 2}

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(ReturnState.compute(21))[0]
        )
        assert await future == 42
        assert any(
            delta.get(ReturnState.get_full_name(), {}).get(f"n{FIELD_MARKER}") == 21
            for _, delta in emitted_deltas
        )
        future = await processor.enqueue(
            token, Event.from_event_type(ReturnState.compute_async(4))[0]
        )
        assert await future == {"doubled": 8}


async def test_generator_return_value_resolves_future(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """A generator handler's ``return`` value resolves the future; a returned event chains.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """

    class GenReturnState(State):
        n: int = 0
        log: list[str] = []

        @event
        def steps(self):
            self.n = 1
            yield
            self.n = 2
            return "done"  # noqa: B901

        @event
        def add(self, tag: str):
            self.log = [*self.log, tag]

        @event
        def chains(self):
            yield
            return GenReturnState.add("chained")  # noqa: B901

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(GenReturnState.steps())[0]
        )
        assert await future == "done"
        n_values = [
            delta[GenReturnState.get_full_name()].get(f"n{FIELD_MARKER}")
            for _, delta in emitted_deltas
            if GenReturnState.get_full_name() in delta
        ]
        # The hydration snapshot carries the default before the two yields.
        assert n_values[-2:] == [1, 2]
        future = await processor.enqueue(
            token, Event.from_event_type(GenReturnState.chains())[0]
        )
        assert await future.wait_all() is None
        await processor.join(5)

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(GenReturnState)).log == ["chained"]


@pytest.fixture
def forgotten_work() -> Iterator[Callable[[], Coroutine[Any, Any, int]]]:
    """Make coroutines for a handler to return unawaited, closed after the test.

    Nothing awaits them, and one left to the garbage collector warns that it was
    never awaited in whichever later test happens to collect it.

    Yields:
        A function making one such coroutine per call.
    """
    made: list[Coroutine[Any, Any, int]] = []

    async def work() -> int:  # noqa: RUF029
        return 1

    def make() -> Coroutine[Any, Any, int]:
        """Make a coroutine and keep it to close after the test.

        Returns:
            The coroutine, not started.
        """
        made.append(coroutine := work())
        return coroutine

    yield make
    for coroutine in made:
        coroutine.close()


async def test_returned_coroutine_still_raises_type_error(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    forgotten_work: Callable[[], Coroutine[Any, Any, int]],
):
    """A handler returning a coroutine it forgot to await is an error, not a result.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        forgotten_work: Makes the coroutines the handler returns.
    """

    class ForgotAwaitState(State):
        @event
        def handler(self):
            return forgotten_work()

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(ForgotAwaitState.handler())[0]
        )
        with pytest.raises(TypeError, match="must only return/yield"):
            await future
    assert len(captured) == 1


async def test_returned_list_mixing_events_and_values_raises_type_error(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A returned sequence that holds an event next to a plain value is still an error.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class MixedReturnState(State):
        log: list[str] = []

        @event
        def add(self):
            self.log = [*self.log, "add"]

        @event
        def handler(self):
            return [MixedReturnState.add(), "x"]

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(MixedReturnState.handler())[0]
        )
        with pytest.raises(TypeError, match="must only return/yield"):
            await future
    assert len(captured) == 1


async def test_returned_list_of_coroutines_raises_type_error(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    forgotten_work: Callable[[], Coroutine[Any, Any, int]],
):
    """A returned list of coroutines that were never awaited is an error, not a result.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        forgotten_work: Makes the coroutines the handler returns.
    """

    class ForgotAwaitListState(State):
        @event
        def handler(self):
            return [forgotten_work(), forgotten_work()]

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(ForgotAwaitListState.handler())[0]
        )
        with pytest.raises(TypeError, match="must only return/yield"):
            await future
    assert len(captured) == 1


async def test_invalid_return_value_still_flushes_the_delta_first(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    token: str,
    forgotten_work: Callable[[], Coroutine[Any, Any, int]],
):
    """A handler's state changes reach the frontend before an invalid return value raises.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: Deltas emitted to the frontend, in order.
        token: The client token.
        forgotten_work: Makes the coroutines the handler returns.
    """

    class FlushThenRaiseState(State):
        value: str = "old"

        @event
        def handler(self):
            self.value = "new"
            return forgotten_work()

    deltas_before_error: list[int] = []
    real_base_state_processor.backend_exception_handler = lambda _ex: (
        deltas_before_error.append(len(emitted_deltas))
    )
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(FlushThenRaiseState.handler())[0]
        )
        with pytest.raises(TypeError, match="must only return/yield"):
            await future
    flushed = [
        delta
        for _, delta in emitted_deltas[: deltas_before_error[0]]
        if delta.get(FlushThenRaiseState.get_full_name(), {}).get(
            "value" + FIELD_MARKER
        )
        == "new"
    ]
    assert flushed, "the change was not emitted before the error was handled"


async def test_handler_returning_an_empty_list_resolves_to_the_list(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """An empty list is a result, not an empty event chain, so awaiters get it back.

    Yielding an empty list is still a no-op, as before.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class EmptyResultState(State):
        @event
        def search(self) -> list[str]:
            return []

        @event
        def yields_nothing(self):
            yield []

    async with real_base_state_processor as processor:
        assert (
            await (
                await processor.enqueue(
                    token, Event.from_event_type(EmptyResultState.search())[0]
                )
            )
            == []
        )
        assert (
            await (
                await processor.enqueue(
                    token, Event.from_event_type(EmptyResultState.yields_nothing())[0]
                )
            )
            is None
        )


def test_check_valid_yield_closes_the_coroutines_it_rejects():
    """Coroutines a handler forgot to await are closed, without touching the warning filters."""

    async def _work() -> int:  # noqa: RUF029
        return 1

    single, first, second = _work(), _work(), _work()
    filters = list(warnings.filters)
    message = (
        "Your handler State.handler must only return/yield: None, Events or other"
        " EventHandlers referenced by their class (i.e. using `type(self)` or other"
        " class references), or a result value; not events mixed with other values,"
        " nor coroutines it did not await. Returned events of types {}."
    )

    with pytest.raises(TypeError) as single_error:
        _check_valid_yield(single, handler_name="State.handler")
    with pytest.raises(TypeError) as list_error:
        _check_valid_yield([first, second], handler_name="State.handler")

    assert str(single_error.value) == message.format("<class 'coroutine'>")
    assert str(list_error.value) == message.format(
        "<class 'coroutine'>, <class 'coroutine'>"
    )
    assert [inspect.getcoroutinestate(c) for c in (single, first, second)] == [
        inspect.CORO_CLOSED
    ] * 3
    assert warnings.filters == filters


async def test_background_handler_return_value_resolves_future(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A background handler's return value resolves its future too.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class BgReturnState(State):
        n: int = 0

        @event(background=True)
        async def compute(self, x: int) -> int:
            async with self:
                self.n = x
            return x + 1

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(BgReturnState.compute(1))[0]
        )
        assert await future == 2


def _go_home() -> EventSpec:
    """An app's own event creator, wrapping a reflex one.

    Returns:
        A redirect to the index page.
    """
    return rx.redirect("/")


def _mistaken_return_state():
    """Define a state whose handlers return or yield mistaken and valid events.

    Returns:
        The state class, registered in the test's registration context.
    """

    class MistakenReturnState(State):
        """Handlers that return or yield something only mistakable for an event."""

        target_runs: int = 0

        @event
        def target(self):
            self.target_runs += 1

        @event(background=True)
        async def bg_target(self):
            async with self:
                self.target_runs += 1

        def _helper(self) -> int:
            return self.target_runs

        @event
        def returns_bound_handler(self):
            return self.target

        @event
        async def async_returns_bound_handler(self):
            return self.target

        @event
        def generator_returns_bound_handler(self):
            yield
            return self.target  # noqa: B901

        @event
        def returns_bound_background_handler(self):
            return self.bg_target

        @event(background=True)
        async def background_returns_bound_handler(self):
            return self.target

        @event
        def returns_uncalled_redirect(self):
            return rx.redirect

        @event
        def returns_uncalled_toast(self):
            return rx.toast

        @event
        def returns_uncalled_app_creator(self):
            return _go_home

        @event
        def returns_uncalled_toast_success(self):
            return rx.toast.success

        @event
        def returns_list_holding_bound_handler(self):
            return [self.target]

        @event
        def returns_tuple_holding_uncalled_call_script(self):
            return (rx.call_script,)

        @event
        def returns_list_holding_uncalled_creators(self):
            return [rx.redirect, rx.toast]

        @event
        def yields_bound_handler(self):
            yield self.target

        @event
        async def async_yields_bound_handler(self):
            yield self.target

        @event
        def yields_uncalled_redirect(self):
            yield rx.redirect

        @event
        async def awaits_bound_handler_return(self):
            await type(self).returns_bound_handler()

        @event
        def returns_bound_helper(self):
            return self._helper

        @event
        def returns_plain_function(self):
            return len

        @event
        def returns_partial(self):
            return functools.partial(len)

        @event
        def returns_permissive_callable(self):
            # Answers every attribute lookup, so a marker check must not be hasattr.
            return unittest.mock.Mock()

        @event
        def returns_class_reference(self):
            return type(self).target

        @event
        def returns_called_redirect(self):
            return rx.redirect("/x")

        @event
        def returns_list_of_class_references(self):
            return [type(self).target, type(self).target]

    return MistakenReturnState


@pytest.mark.parametrize(
    ("handler_name", "hint"),
    [
        ("returns_bound_handler", None),
        ("async_returns_bound_handler", None),
        ("generator_returns_bound_handler", None),
        ("returns_bound_background_handler", None),
        ("background_returns_bound_handler", None),
        ("returns_uncalled_redirect", "Did you mean to call it: rx.redirect(...)?"),
        ("returns_uncalled_toast", "Did you mean to call it?"),
        ("returns_uncalled_app_creator", "Did you mean to call it: _go_home(...)?"),
        (
            "returns_uncalled_toast_success",
            "Did you mean to call it?",
        ),
        ("returns_list_holding_bound_handler", None),
        (
            "returns_tuple_holding_uncalled_call_script",
            "Did you mean to call it: rx.call_script(...)?",
        ),
        (
            "returns_list_holding_uncalled_creators",
            "Did you mean to call them?",
        ),
        ("yields_bound_handler", None),
        ("async_yields_bound_handler", None),
        ("yields_uncalled_redirect", "Did you mean to call it: rx.redirect(...)?"),
        ("awaits_bound_handler_return", None),
    ],
)
async def test_returned_mistaken_event_raises_type_error(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    handler_name: str,
    hint: str | None,
):
    """A bound handler or an uncalled event creator is a mistaken event, never a result.

    ``return self.target`` (for ``type(self).target``) and ``return rx.redirect``
    (for ``rx.redirect(...)``) raise the error naming the handler, as they did
    before return values became results, instead of silently doing nothing. An
    uncalled event creator adds a hint naming it.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        handler_name: The MistakenReturnState handler to run.
        hint: The hint that ends the message, or None when there is none.
    """
    MistakenReturnState = _mistaken_return_state()
    handler = getattr(MistakenReturnState, handler_name)
    raising = (
        "returns_bound_handler"
        if handler_name == "awaits_bound_handler_return"
        else handler_name
    )
    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(token, Event.from_event_type(handler())[0])
        with pytest.raises(
            TypeError,
            match=rf"Your handler \S*MistakenReturnState\.{raising} must only return/yield",
        ) as exc_info:
            await future
        await processor.join(5)
    assert len(captured) == 1
    message = str(exc_info.value)
    if hint is None:
        assert "Did you mean" not in message
    else:
        assert message.endswith(f". {hint}")
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(MistakenReturnState)).target_runs == 0


@pytest.mark.parametrize(
    ("handler_name", "is_expected"),
    [
        ("returns_bound_helper", lambda result, cls: result.__func__ is cls._helper),
        ("returns_plain_function", lambda result, cls: result is len),
        (
            "returns_partial",
            lambda result, cls: isinstance(result, functools.partial),
        ),
        (
            "returns_permissive_callable",
            lambda result, cls: isinstance(result, unittest.mock.Mock),
        ),
    ],
)
async def test_returned_callable_that_is_not_an_event_resolves_future(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    handler_name: str,
    is_expected: Callable[[Any, Any], bool],
):
    """A callable that is not a handler or an event creator is still a result.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        handler_name: The MistakenReturnState handler to run.
        is_expected: Whether the future resolved to the value returned.
    """
    MistakenReturnState = _mistaken_return_state()
    handler = getattr(MistakenReturnState, handler_name)
    async with real_base_state_processor as processor:
        result = await (
            await processor.enqueue(token, Event.from_event_type(handler())[0])
        )
    assert is_expected(result, MistakenReturnState)


@pytest.mark.parametrize(
    ("handler_name", "target_runs", "client_event"),
    [
        ("returns_class_reference", 1, None),
        ("returns_list_of_class_references", 2, None),
        ("returns_called_redirect", 0, "_redirect"),
    ],
)
async def test_returned_event_reference_still_chains(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    handler_name: str,
    target_runs: int,
    client_event: str | None,
):
    """A class reference to a handler, or a called event creator, chains as before.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture events emitted to the client.
        token: The client token.
        handler_name: The MistakenReturnState handler to run.
        target_runs: How many times the chained ``target`` runs.
        client_event: The frontend event the handler emits, if any.
    """
    MistakenReturnState = _mistaken_return_state()
    handler = getattr(MistakenReturnState, handler_name)
    async with real_base_state_processor as processor:
        future = await processor.enqueue(token, Event.from_event_type(handler())[0])
        assert await future.wait_all() is None
        await processor.join(5)
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(MistakenReturnState)).target_runs == target_runs
    if client_event is not None:
        assert client_event in {e.name for _, events in emitted_events for e in events}


async def test_locked_root_is_set_only_while_the_lock_is_held(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """The context names the locked root during a handler, and None otherwise.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    seen: dict[str, Any] = {}

    class LockState(State):
        @event
        def foreground(self):
            ctx = EventContext.get()
            seen["fg"] = ctx.locked_root is self._get_root_state()
            seen["fg_ctx"] = ctx

        @event(background=True)
        async def background(self):
            ctx = EventContext.get()
            seen["bg_outside"] = ctx.locked_root
            async with self:
                seen["bg_inside"] = ctx.locked_root is self._get_root_state()
            seen["bg_after"] = ctx.locked_root

        @event
        def raises(self):
            seen["raises_ctx"] = EventContext.get()
            msg = "boom"
            raise ValueError(msg)

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        await processor.enqueue(token, Event.from_event_type(LockState.foreground())[0])
        await processor.enqueue(token, Event.from_event_type(LockState.background())[0])
        future = await processor.enqueue(
            token, Event.from_event_type(LockState.raises())[0]
        )
        with pytest.raises(ValueError, match="boom"):
            await future
        await processor.join(5)
        await asyncio.sleep(0)

    assert seen["fg"] is True
    assert seen["fg_ctx"].locked_root is None
    assert seen["bg_outside"] is None
    assert seen["bg_inside"] is True
    assert seen["bg_after"] is None
    assert seen["raises_ctx"].locked_root is None
    assert len(captured) == 1


async def test_await_handler_inline_returns_value_and_chains_its_yields(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    token: str,
):
    """Awaiting a handler runs it under the caller's lock; its yields chain under the caller.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: List to capture emitted deltas.
        token: The client token.
    """

    class AwaitState(State):
        log: list[str] = []
        n: int = 0

        @event
        def add(self, tag: str):
            self.log = [*self.log, tag]

        @event
        def callee(self, x: int):
            self.log = [*self.log, f"callee:{x}"]
            self.n = x
            yield AwaitState.add("from_callee")
            return x * 2  # noqa: B901

        @event
        async def caller(self):
            self.log = [*self.log, "caller:0"]
            value = await AwaitState.callee(21)
            self.log = [*self.log, f"caller:{value}"]
            await asyncio.gather(AwaitState.add("g1"), AwaitState.add("g2"))
            yield AwaitState.add("after_await")

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(AwaitState.caller())[0]
        )
        # The chained events are children of the caller's future, so waiting
        # on the tree is enough: no processor.join needed.
        await future.wait_all()

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(AwaitState)).log == [
        "caller:0",
        "callee:21",
        "caller:42",
        "g1",
        "g2",
        "from_callee",
        "after_await",
    ]
    # The callee's yield flushed a delta with its change before the caller went on.
    n_values = [
        delta[AwaitState.get_full_name()][f"n{FIELD_MARKER}"]
        for _, delta in emitted_deltas
        if f"n{FIELD_MARKER}" in delta.get(AwaitState.get_full_name(), {})
    ]
    assert 21 in n_values


async def test_awaited_handler_passes_through_middleware_preprocess(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
):
    """An awaited handler runs the whole middleware chain like a queued event.

    Regression: awaiting a handler inline skipped ``preprocess``, so a handler
    an auth middleware blocks ran when a handler it allows awaited it. The gate
    sits second in the chain, behind a middleware that lets everything pass.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_events: List to capture events emitted to the client.
        token: The client token.
    """

    class GateState(State):
        log: list[str] = []

        @event
        def allowed(self) -> str:
            self.log = [*self.log, "allowed"]
            return "ok"

        @event
        def blocked(self) -> str:
            self.log = [*self.log, "blocked"]
            return "leaked"

        @event
        async def caller(self):
            first = await GateState.allowed()
            second = await GateState.blocked()
            self.log = [*self.log, f"caller:{first}:{second}"]

    seen: list[str] = []

    class RecordingMiddleware(Middleware):
        def preprocess(self, app, state, event) -> None:
            seen.append(event.name.rpartition(".")[2])

    class GateMiddleware(Middleware):
        async def preprocess(self, app, state, event) -> StateUpdate | None:
            if event.name.endswith(".blocked"):
                return StateUpdate(events=Event.from_event_type(rx.redirect("/login")))
            return None

    wired_app.add_middleware(RecordingMiddleware())
    wired_app.add_middleware(GateMiddleware())

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(GateState.caller())[0]
        )
        await future.wait_all()

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert seen == ["caller", "allowed", "blocked"]
    assert (await state.get_state(GateState)).log == ["allowed", "caller:ok:None"]
    client_event_names = {e.name for _, events in emitted_events for e in events}
    assert "_redirect" in client_event_names


async def test_streamed_event_passes_through_middleware_preprocess(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """An event run through ``enqueue_stream_delta`` (an upload) is gated by middleware.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class StreamGateState(State):
        ran: bool = False

        @event
        def blocked(self):
            self.ran = True

    class GateMiddleware(Middleware):
        def preprocess(self, app, state, event) -> StateUpdate | None:
            if event.name.endswith(".blocked"):
                return StateUpdate()
            return None

    wired_app.add_middleware(GateMiddleware())

    async with real_base_state_processor as processor:
        async for _ in processor.enqueue_stream_delta(
            token, Event.from_event_type(StreamGateState.blocked())[0]
        ):
            pass

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(StreamGateState)).ran is False


async def test_detached_inline_task_holds_the_lock_while_middleware_preprocesses(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A detached awaited handler paused in middleware keeps the lock held.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    release = asyncio.Event()

    class SlowGateState(State):
        log: list[str] = []

        @event
        def child(self):
            self.log = [*self.log, "child"]

        @event
        async def parent(self):
            asyncio.ensure_future(SlowGateState.child())  # noqa: RUF006
            # Let the child start under the lock before returning.
            await asyncio.sleep(0)
            self.log = [*self.log, "parent"]

        @event
        def next_event(self):
            self.log = [*self.log, "next"]

    class SlowMiddleware(Middleware):
        async def preprocess(self, app, state, event) -> None:
            if event.name.endswith(".child"):
                await release.wait()

    wired_app.add_middleware(SlowMiddleware())

    async with real_base_state_processor as processor:
        parent_future = await processor.enqueue(
            token, Event.from_event_type(SlowGateState.parent())[0]
        )
        next_future = await processor.enqueue(
            token, Event.from_event_type(SlowGateState.next_event())[0]
        )
        await asyncio.sleep(0.05)
        assert not parent_future.done()
        assert not next_future.done()
        release.set()
        await asyncio.wait_for(next_future, 5)

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(SlowGateState)).log == ["parent", "child", "next"]


async def test_await_from_substate_targets_sibling_state(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A handler can await a handler of another state in the same tree.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class SiblingA(State):
        total: int = 0

        @event
        async def run(self):
            self.total = await SiblingB.compute(5)

    class SiblingB(State):
        seen: int = 0

        @event
        def compute(self, x: int) -> int:
            self.seen = x
            return x + 1

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(SiblingA.run())[0]
        )
        await future

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(SiblingA)).total == 6
    assert (await state.get_state(SiblingB)).seen == 5


async def test_await_background_handler_from_locked_context_raises(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """Awaiting a background handler under the state lock is refused (it would deadlock).

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    from reflex_base.utils.exceptions import EventHandlerTypeError

    class BgAwaitState(State):
        @event(background=True)
        async def work(self):
            pass

        @event
        async def caller(self):
            await BgAwaitState.work()

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(BgAwaitState.caller())[0]
        )
        with pytest.raises(EventHandlerTypeError, match="yield it instead"):
            await future


async def test_await_from_background_enqueues_outside_and_runs_inline_inside(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A background handler awaits through the queue, or inline inside ``async with self``.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    results: list[int] = []

    class BgCallerState(State):
        counter: int = 0

        @event
        def increment(self) -> int:
            self.counter += 1
            return self.counter

        @event(background=True)
        async def run(self):
            # No lock held: each await enqueues the event and waits for it.
            results.append(await BgCallerState.increment())
            results.append(await BgCallerState.increment())
            async with self:
                # Lock held: runs inline on the locked tree.
                results.append(await BgCallerState.increment())
                assert self.counter == 3

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(BgCallerState.run())[0]
        )
        await future.wait_all()

    assert results == [1, 2, 3]


async def test_await_without_event_context_raises():
    """Awaiting a handler outside any EventContext is an error."""
    from reflex_base.utils.exceptions import EventHandlerTypeError

    class NoCtxState(State):
        @event
        def handle(self):
            pass

    with pytest.raises(EventHandlerTypeError, match="can only be awaited"):
        await NoCtxState.handle()
    with pytest.raises(EventHandlerTypeError, match="can only be awaited"):
        await NoCtxState.handle


async def test_await_from_a_request_outside_any_event_raises(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
):
    """Awaiting a handler in a request handler, outside ``app.modify_state``, is an error.

    Every request to the app carries the event processor's root context, which
    belongs to no client (its token is empty). Running the handler there would
    share one state between every caller of the route.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
    """
    from reflex_base.utils.exceptions import EventHandlerTypeError

    class RouteState(State):
        n: int = 0

        @event
        def add(self, amount: int) -> int:
            self.n += amount
            return self.n

    wired_app._event_processor = real_base_state_processor
    raised: list[BaseException] = []

    async def route(scope: Scope, receive: Receive, send: Send) -> None:
        assert not EventContext.get().token
        try:
            await RouteState.add(1)
        except EventHandlerTypeError as ex:
            raised.append(ex)

    async with real_base_state_processor:
        await _RootMiddleware(route, wired_app, contextlib.nullcontext)(
            {"type": "http"}, unittest.mock.AsyncMock(), unittest.mock.AsyncMock()
        )
    (error,) = raised
    assert "can only be awaited from an event handler or inside" in str(error)
    async with _read_back(real_base_state_processor, "") as root:
        assert (await root.get_state(RouteState)).n == 0


async def test_await_inside_app_modify_state_runs_on_that_token(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """Inside ``app.modify_state`` an awaited handler runs on the token being modified.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class ModifyState(State):
        n: int = 0

        @event
        def add(self, amount: int) -> int:
            self.n += amount
            return self.n

    wired_app._event_processor = real_base_state_processor
    async with (
        real_base_state_processor,
        wired_app.modify_state(BaseStateToken(ident=token, cls=ModifyState)),
    ):
        assert await ModifyState.add(2) == 2
        assert await ModifyState.add(3) == 5
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(ModifyState)).n == 5


async def test_await_frontend_only_and_upload_specs_raise(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """Frontend-only events and upload events cannot be awaited.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    from reflex_base.utils.exceptions import EventHandlerTypeError

    errors: dict[str, str] = {}

    class FrontendAwaitState(State):
        @event
        async def handle_upload(self, files: list[rx.UploadFile]):
            pass

        @event
        async def caller(self):
            try:
                await rx.redirect("/")
            except EventHandlerTypeError as ex:
                errors["redirect"] = str(ex)
            try:
                await FrontendAwaitState.handle_upload(rx.upload_files(upload_id="u"))
            except EventHandlerTypeError as ex:
                errors["upload"] = str(ex)

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(FrontendAwaitState.caller())[0]
        )
        await future

    assert "frontend-only" in errors["redirect"]
    assert "cannot be awaited" in errors["upload"]


async def test_await_same_spec_twice_executes_twice(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A spec describes an event, so each await runs it again.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class TwiceState(State):
        log: list[str] = []

        @event
        def add(self, tag: str):
            self.log = [*self.log, tag]

        @event
        async def caller(self):
            spec = TwiceState.add("x")
            await spec
            await spec

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(TwiceState.caller())[0]
        )
        await future

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(TwiceState)).log == ["x", "x"]


async def test_await_payload_decodes_vars_and_detaches_proxies(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """Args bound to an awaited handler arrive as plain values, detached from the state.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    received: list[Any] = []

    class PayloadState(State):
        items: list[int] = [1, 2]

        @event
        def take(self, values: list[int]) -> int:
            received.append(values)
            values.append(99)
            return len(values)

        @event(background=True)
        async def run(self):
            async with self:
                assert await PayloadState.take(self.items) == 3
                assert self.items == [1, 2]
            assert await PayloadState.take(self.items) == 3

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(PayloadState.run())[0]
        )
        await future.wait_all()

    assert [type(v) for v in received] == [list, list]
    assert received == [[1, 2, 99], [1, 2, 99]]


async def test_gathered_inline_handlers_keep_each_others_changes(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    token: str,
):
    """A change made while another gathered handler's delta resolves still reaches the frontend.

    Resolving a delta suspends on an async computed var. A gathered handler
    that changes state meanwhile, and only flushes after the first one has
    cleaned, must not have its change cleaned away unsent.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: Deltas emitted to the frontend, in order.
        token: The client token.
    """
    resolving = asyncio.Event()

    class GatheredState(State):
        a: int = 0
        b: int = 0

        @rx.var(cache=False)
        async def slow(self) -> int:
            # Resolving set_a's delta: let set_b write now, after the snapshot.
            if self.a == 1:
                resolving.set()
            await asyncio.sleep(0)
            return self.a

        @event
        async def set_a(self):
            self.a = 1

        @event
        async def set_b(self):
            await resolving.wait()
            self.b = 2
            # Stay out of the flush until set_a has emitted and cleaned.
            for _ in range(10):
                await asyncio.sleep(0)

        @event
        async def both(self):
            await asyncio.gather(GatheredState.set_a(), GatheredState.set_b())

    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(
                token, Event.from_event_type(GatheredState.both())[0]
            )
        )
    sent_b = [
        delta
        for _, delta in emitted_deltas
        if delta.get(GatheredState.get_full_name(), {}).get("b" + FIELD_MARKER) == 2
    ]
    assert sent_b, "the gathered handler's change was cleaned without being sent"


async def test_gathered_inline_handler_rewrite_of_a_dirty_var_is_kept(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    token: str,
):
    """A gathered handler rewriting a var the other one already dirtied is not lost.

    The dirty-name set does not change in this case, so only a mutation count
    tells the first handler to pick the new value up before cleaning.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: Deltas emitted to the frontend, in order.
        token: The client token.
    """
    resolving = asyncio.Event()

    class RewriteState(State):
        a: int = 0

        @rx.var(cache=False)
        async def slow(self) -> int:
            if self.a == 1:
                resolving.set()
            await asyncio.sleep(0)
            return self.a

        @event
        async def set_a(self):
            self.a = 1

        @event
        async def rewrite_a(self):
            await resolving.wait()
            self.a = 7
            for _ in range(10):
                await asyncio.sleep(0)

        @event
        async def both(self):
            await asyncio.gather(RewriteState.set_a(), RewriteState.rewrite_a())

    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(
                token, Event.from_event_type(RewriteState.both())[0]
            )
        )
    sent_a = [
        delta[RewriteState.get_full_name()]["a" + FIELD_MARKER]
        for _, delta in emitted_deltas
        if "a" + FIELD_MARKER in delta.get(RewriteState.get_full_name(), {})
    ]
    assert sent_a[-1] == 7, f"the frontend was left at {sent_a}"


async def test_gathered_inline_handler_in_place_change_is_kept(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    token: str,
):
    """A gathered handler's in-place change to a dirty list reaches computed values.

    The list keeps its identity, so only a write count tells the flushing
    handler to recompute what depends on it before cleaning.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: Deltas emitted to the frontend, in order.
        token: The client token.
    """
    resolving = asyncio.Event()

    class InPlaceState(State):
        items: list[int] = []

        @rx.var
        def count(self) -> int:
            return len(self.items)

        @rx.var(cache=False)
        async def slow(self) -> int:
            if self.items:
                resolving.set()
            await asyncio.sleep(0)
            return len(self.items)

        @event
        async def start(self):
            self.items = [1]

        @event
        async def append(self):
            await resolving.wait()
            self.items.append(2)
            for _ in range(10):
                await asyncio.sleep(0)

        @event
        async def both(self):
            await asyncio.gather(InPlaceState.start(), InPlaceState.append())

    async with real_base_state_processor as processor:
        await (
            await processor.enqueue(
                token, Event.from_event_type(InPlaceState.both())[0]
            )
        )
    sent_counts = [
        delta[InPlaceState.get_full_name()]["count" + FIELD_MARKER]
        for _, delta in emitted_deltas
        if "count" + FIELD_MARKER in delta.get(InPlaceState.get_full_name(), {})
    ]
    assert sent_counts[-1] == 2, f"the frontend was left with counts {sent_counts}"


async def test_tasks_of_a_regular_handler_share_its_lock(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    token: str,
):
    """Tasks a regular handler starts enter the state under the handler's lock.

    The handler holds the lock for the whole event, so a task entering the
    state shares it rather than waiting for the handler, which may be waiting
    for the task. The lock is released only once the last task sharing it
    exits the state, even one the handler did not wait for and one that task
    started after the handler returned. A task sharing it can enter the state
    again, and each sends its changes as it exits.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: Deltas emitted to the frontend, in order.
        token: The client token.
    """
    entered, release = asyncio.Event(), asyncio.Event()
    detached: list[asyncio.Task] = []

    class SharingState(State):
        a: int = 0
        b: int = 0
        c: int = 0

        async def _set(self, name: str, value: int):
            async with self, self:
                setattr(self, name, value)

        async def _set_b_later(self):
            async with self:
                entered.set()
                await release.wait()
                self.b = 2
                await asyncio.create_task(self._set("c", 3))

        @event
        async def run(self):
            detached.append(asyncio.create_task(self._set_b_later()))
            await asyncio.create_task(self._set("a", 1))

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(SharingState.run())[0]
        )
        await asyncio.wait_for(entered.wait(), timeout=5)
        release.set()
        await asyncio.wait_for(future.wait_all(), timeout=5)
        await detached[0]
    name = SharingState.get_full_name()
    assert [delta[name] for _, delta in emitted_deltas if delta.get(name)] == [
        {"a" + FIELD_MARKER: 0, "b" + FIELD_MARKER: 0, "c" + FIELD_MARKER: 0},
        {"a" + FIELD_MARKER: 1},
        {"b" + FIELD_MARKER: 2, "c" + FIELD_MARKER: 3},
    ]
    state = await real_base_state_processor._root_context.state_manager.get_state(  # pyright: ignore[reportOptionalMemberAccess]
        BaseStateToken(ident=token, cls=SharingState)
    )
    state = await state.get_state(SharingState)
    assert (state.b, state.c) == (2, 3)


@pytest.mark.parametrize("cancel", [False, True])
async def test_lock_of_a_regular_handler_is_shared_by_its_own_tasks_only(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    cancel: bool,
):
    """Only the tasks of a regular handler's event share its lock, until the last one exits.

    Code outside the event entering one of its states waits for the lock. So
    does the next event, which also waits for a handler run the last task
    sharing the lock left behind. Cancelling the event cancels both, so a task
    that would never exit cannot hold the lock forever, and the lock is still
    released only once they are done with the tree.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        cancel: Whether the event is cancelled while its task shares the lock.
    """
    entered, release = asyncio.Event(), asyncio.Event()
    order: list[str] = []
    detached: list[asyncio.Task] = []
    saved: list[State] = []

    class OwnTasksState(State):
        n: int = 0

        async def _hold(self):
            try:
                async with self:
                    entered.set()
                    await release.wait()
            finally:
                # Entering again is part of the cleanup: it is not cancelled too.
                async with self:
                    asyncio.ensure_future(OwnTasksState.child())  # noqa: RUF006
                    await asyncio.sleep(0.01)
                    order.append("task")
                    self.n += 1

        @event
        async def child(self):
            await asyncio.sleep(0.05)
            order.append("child")

        @event
        async def run(self):
            saved.append(self)
            detached.append(asyncio.create_task(self._hold()))
            # The task enters the state, sharing the lock, before this returns.
            await entered.wait()

        @event
        async def next(self):
            order.append("next")

    async def outside():
        async with saved[0]:
            order.append("outside")

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(OwnTasksState.run())[0]
        )
        await asyncio.wait_for(entered.wait(), timeout=5)
        for _ in range(10):
            await asyncio.sleep(0)
        if cancel:
            # The handler returned: its task waits for the one sharing the lock.
            processor._tasks[future.txid].cancel()
        following = await processor.enqueue(
            token, Event.from_event_type(OwnTasksState.next())[0]
        )
        detached.append(asyncio.create_task(outside()))
        for _ in range(10):
            await asyncio.sleep(0)
        if not cancel:
            release.set()
        try:
            await asyncio.wait_for(following.wait_all(), timeout=5)
        finally:
            release.set()
        await asyncio.wait_for(
            asyncio.gather(*detached, return_exceptions=True), timeout=5
        )
    held = ["task"] if cancel else ["task", "child"]
    assert order[: len(held)] == held
    assert sorted(order[len(held) :]) == ["next", "outside"]


@pytest.mark.parametrize(
    ("blocks", "warned"),
    [(SHARER_ROUNDS_WARNING - 1, False), (SHARER_ROUNDS_WARNING + 5, True)],
)
async def test_back_to_back_blocks_of_a_task_warn_that_the_event_stays_open(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    caplog: pytest.LogCaptureFixture,
    blocks: int,
    warned: bool,
):
    """A task entering the state again right after leaving it is reported once.

    Each block shares the handler's lock, so the event waits for the whole
    loop and the client's next event with it. Past ``SHARER_ROUNDS_WARNING``
    blocks in a row, the release logs one warning naming the task.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        caplog: Fixture capturing log records.
        blocks: How many blocks the task enters back to back.
        warned: Whether the warning is expected.
    """
    entered = asyncio.Event()
    detached: list[asyncio.Task] = []

    class TickerState(State):
        n: int = 0

        async def _tick(self):
            """Enter the state ``blocks`` times with nothing awaited between."""
            for _ in range(blocks):
                async with self:
                    entered.set()
                    await asyncio.sleep(0.001)
                    self.n += 1

        @event
        async def run(self):
            """Start the ticker and return once it shares the lock."""
            detached.append(asyncio.create_task(self._tick(), name="ticker"))
            await entered.wait()

    with caplog.at_level(logging.WARNING, logger="reflex_base.event.context"):
        async with real_base_state_processor as processor:
            future = await processor.enqueue(
                token, Event.from_event_type(TickerState.run())[0]
            )
            await asyncio.wait_for(future.wait_all(), timeout=5)
            await asyncio.wait_for(asyncio.gather(*detached), timeout=5)

    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == "reflex_base.event.context"
    ]
    assert messages == (
        [
            (
                f"An event is still waiting after {SHARER_ROUNDS_WARNING} "
                "`async with self` blocks of task(s) ticker, and the client's next "
                "event waits for it. A task that enters the state again right after "
                "leaving it keeps the event open: wait between the blocks, for "
                "example with `await asyncio.sleep(0.01)` (a single "
                "`await asyncio.sleep(0)` is not enough), or run long-running "
                "work in a background event."
            )
        ]
        if warned
        else []
    )


async def test_waiting_between_blocks_of_a_task_lets_its_event_end(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    caplog: pytest.LogCaptureFixture,
):
    """A task that waits between its blocks lets its event end after the first one.

    The event waits only for the block in progress when the handler returns.
    Once the task waits between blocks, the release finds none sharing the
    lock and ends the event, and later blocks take the lock on their own, so
    nothing is reported.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        caplog: Fixture capturing log records.
    """
    entered = asyncio.Event()
    detached: list[asyncio.Task] = []
    blocks_done: list[int] = []

    class WaitingTickerState(State):
        n: int = 0

        async def _tick(self):
            """Enter the state repeatedly, waiting between the blocks."""
            for _ in range(SHARER_ROUNDS_WARNING + 5):
                async with self:
                    entered.set()
                    await asyncio.sleep(0.001)
                    self.n += 1
                blocks_done.append(self.n)
                # Long enough, even with Windows' coarse timers, for the event
                # to end before the next block starts.
                await asyncio.sleep(0.05)

        @event
        async def run(self):
            """Start the ticker and return once it shares the lock."""
            detached.append(asyncio.create_task(self._tick(), name="ticker"))
            await entered.wait()

    with caplog.at_level(logging.WARNING, logger="reflex_base.event.context"):
        async with real_base_state_processor as processor:
            future = await processor.enqueue(
                token, Event.from_event_type(WaitingTickerState.run())[0]
            )
            await asyncio.wait_for(future.wait_all(), timeout=5)
            ended_after = len(blocks_done)
            await asyncio.wait_for(asyncio.gather(*detached), timeout=5)

    assert ended_after == 1
    assert blocks_done == list(range(1, SHARER_ROUNDS_WARNING + 6))
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == "reflex_base.event.context"
    ] == []


async def test_task_of_a_background_handler_waits_for_its_final_flush(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_deltas: list,
    token: str,
):
    """A task entering the state while a background handler's final flush holds the lock waits for it.

    That lock is taken for the flush alone: sharing it, the task's changes
    would be cleaned by the flush without being sent.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        emitted_deltas: Deltas emitted to the frontend, in order.
        token: The client token.
    """
    returned, flushing = asyncio.Event(), asyncio.Event()
    detached: list[asyncio.Task] = []

    class FlushState(State):
        a: int = 0

        @rx.var(cache=False)
        async def slow(self) -> int:
            if returned.is_set():
                flushing.set()
                for _ in range(10):
                    await asyncio.sleep(0)
            return 0

        async def _set_a(self):
            await flushing.wait()
            async with self:
                self.a = 1

        @event(background=True)
        async def run(self):
            detached.append(asyncio.create_task(self._set_a()))
            returned.set()

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(FlushState.run())[0]
        )
        await asyncio.wait_for(future.wait_all(), timeout=5)
        await asyncio.wait_for(detached[0], timeout=5)
    name = FlushState.get_full_name()
    assert [
        delta[name]["a" + FIELD_MARKER]
        for _, delta in emitted_deltas
        if "a" + FIELD_MARKER in delta.get(name, {})
    ] == [0, 1]


async def test_tasks_of_a_background_handler_enter_the_state_one_at_a_time(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """Tasks of a background handler each take the lock entering the state.

    A lock taken by entering the state belongs to the task that took it, so
    a sibling entering meanwhile waits for it instead of sharing it. That
    holds from the moment the lock is taken: entering suspends after taking
    it, like while it rehydrates an expired tree.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """
    twins_in = StateNode._twins_in

    async def suspending_twins_in(self, live_root, ctx):
        await asyncio.sleep(0)
        return await twins_in(self, live_root, ctx)

    monkeypatch.setattr(StateNode, "_twins_in", suspending_twins_in)

    class BgSiblingState(State):
        n: int = 0

        async def _increment(self):
            async with self:
                n = self.n
                await asyncio.sleep(0)
                self.n = n + 1

        @event(background=True)
        async def run(self):
            await asyncio.gather(*(self._increment() for _ in range(3)))

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(BgSiblingState.run())[0]
        )
        await asyncio.wait_for(future.wait_all(), timeout=5)
    state = await real_base_state_processor._root_context.state_manager.get_state(  # pyright: ignore[reportOptionalMemberAccess]
        BaseStateToken(ident=token, cls=BgSiblingState)
    )
    assert (await state.get_state(BgSiblingState)).n == 3


async def test_detached_inline_task_holds_the_lock_until_it_finishes(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A task started from a handler keeps the lock held after the handler returns.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    release = asyncio.Event()
    seen: dict[str, Any] = {}

    class DetachedState(State):
        log: list[str] = []

        @event
        async def child(self):
            await release.wait()
            self.log = [*self.log, "child"]

        @event
        async def parent(self):
            seen["ctx"] = EventContext.get()
            asyncio.ensure_future(DetachedState.child())  # noqa: RUF006
            # Let the child start under the lock before returning.
            await asyncio.sleep(0)
            self.log = [*self.log, "parent"]

        @event
        def next_event(self):
            self.log = [*self.log, "next"]

    async with real_base_state_processor as processor:
        parent_future = await processor.enqueue(
            token, Event.from_event_type(DetachedState.parent())[0]
        )
        next_future = await processor.enqueue(
            token, Event.from_event_type(DetachedState.next_event())[0]
        )
        await asyncio.sleep(0.05)
        # The parent's handler has returned, but its lock is still held for
        # the detached child, so the next event has not run yet.
        assert not parent_future.done()
        assert not next_future.done()
        assert seen["ctx"].locked_root is not None
        release.set()
        await asyncio.wait_for(next_future, 5)
        assert parent_future.done()

    assert seen["ctx"].locked_root is None
    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(DetachedState)).log == ["parent", "child", "next"]


async def test_detached_task_started_after_release_is_enqueued(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A task that only starts once the lock is gone runs through the queue instead.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class LateState(State):
        log: list[str] = []

        @event
        def child(self):
            self.log = [*self.log, "child"]

        @event
        def parent(self):
            # Returns before the task gets to run.
            asyncio.ensure_future(LateState.child())  # noqa: RUF006
            self.log = [*self.log, "parent"]

        @event
        def next_event(self):
            self.log = [*self.log, "next"]

    async with real_base_state_processor as processor:
        await processor.enqueue(token, Event.from_event_type(LateState.parent())[0])
        await processor.enqueue(token, Event.from_event_type(LateState.next_event())[0])
        root_ctx = real_base_state_processor._root_context
        assert root_ctx is not None
        log: list[str] = []
        for _ in range(100):
            await asyncio.sleep(0.01)
            state = await root_ctx.state_manager.get_state(
                BaseStateToken(ident=token, cls=State)
            )
            log = (await state.get_state(LateState)).log
            if len(log) == 3:
                break

    assert log == ["parent", "next", "child"]


async def test_cancelled_background_handler_releases_the_lock_while_waiting_for_inline_runs(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """Cancelling a handler while its lock release waits for a detached run still frees the lock.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    started = asyncio.Event()
    seen: dict[str, Any] = {}

    class CancelState(State):
        log: list[str] = []

        @event
        async def child(self):
            started.set()
            await asyncio.Event().wait()

        @event(background=True)
        async def background(self):
            async with self:
                seen["child_task"] = asyncio.ensure_future(CancelState.child())
                await started.wait()
            # Leaving `async with self` waits for the detached child.

        @event
        def ping(self):
            self.log = [*self.log, "ping"]

    async with real_base_state_processor as processor:
        bg_future = await processor.enqueue(
            token, Event.from_event_type(CancelState.background())[0]
        )
        await asyncio.wait_for(started.wait(), 5)
        await asyncio.sleep(0.05)
        bg_future.cancel()
        ping_future = await processor.enqueue(
            token, Event.from_event_type(CancelState.ping())[0]
        )
        # The state lock was released despite the cancelled wait.
        await asyncio.wait_for(ping_future, 5)
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(seen["child_task"], 5)
        assert seen["child_task"].cancelled()

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(CancelState)).log == ["ping"]


async def test_release_lock_waits_for_nested_and_late_inline_runs(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    caplog: pytest.LogCaptureFixture,
):
    """The lock outlives a detached run that nests another, spawns a late one, or fails.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        caplog: The log capture fixture.
    """
    release = asyncio.Event()
    outer_done = asyncio.Event()

    class NestedState(State):
        log: list[str] = []

        @event
        def inner(self):
            self.log = [*self.log, "inner"]

        @event
        async def late(self):
            await release.wait()
            self.log = [*self.log, "late"]

        @event
        async def failing(self):
            await release.wait()
            msg = "inline boom"
            raise ValueError(msg)

        @event
        async def outer(self):
            # Nesting an inline run must not drop this task's registration.
            await NestedState.inner()
            await asyncio.sleep(0)
            # Started while the release is already waiting for this run.
            asyncio.ensure_future(NestedState.late())  # noqa: RUF006
            asyncio.ensure_future(NestedState.failing())  # noqa: RUF006
            await asyncio.sleep(0)
            self.log = [*self.log, "outer"]

        @event
        async def parent(self):
            outer = asyncio.ensure_future(NestedState.outer())
            outer.add_done_callback(lambda _: outer_done.set())
            await asyncio.sleep(0)
            self.log = [*self.log, "parent"]

        @event
        def next_event(self):
            self.log = [*self.log, "next"]

    with caplog.at_level(logging.ERROR, logger="reflex_base.event.context"):
        async with real_base_state_processor as processor:
            await processor.enqueue(
                token, Event.from_event_type(NestedState.parent())[0]
            )
            next_future = await processor.enqueue(
                token, Event.from_event_type(NestedState.next_event())[0]
            )
            # Let the first drain finish waiting for outer before its two
            # children can complete and unregister themselves.
            await asyncio.wait_for(outer_done.wait(), 5)
            assert not next_future.done()
            release.set()
            await asyncio.wait_for(next_future, 5)

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    # The spawned run starts at the parent's first suspension point and runs
    # `inner` inline before the parent resumes.
    assert (await state.get_state(NestedState)).log == [
        "inner",
        "parent",
        "outer",
        "late",
        "next",
    ]
    assert "inline boom" in caplog.text


async def test_handler_cancelled_inside_the_locked_block_cancels_its_inline_runs(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A cancellation delivered inside ``async with self`` still frees the lock.

    The cancelled task is not interrupted again while releasing the lock, so
    the detached run it would wait for is cancelled instead.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    started = asyncio.Event()
    seen: dict[str, Any] = {}

    class CancelInsideState(State):
        log: list[str] = []

        @event
        async def child(self):
            started.set()
            await asyncio.Event().wait()

        @event(background=True)
        async def background(self):
            async with self:
                seen["child_task"] = asyncio.ensure_future(CancelInsideState.child())
                # Cancelled while still inside the locked block.
                await asyncio.Event().wait()

        @event
        def ping(self):
            self.log = [*self.log, "ping"]

    async with real_base_state_processor as processor:
        bg_future = await processor.enqueue(
            token, Event.from_event_type(CancelInsideState.background())[0]
        )
        await asyncio.wait_for(started.wait(), 5)
        bg_future.cancel()
        ping_future = await processor.enqueue(
            token, Event.from_event_type(CancelInsideState.ping())[0]
        )
        await asyncio.wait_for(ping_future, 5)
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.wait_for(seen["child_task"], 5)
        assert seen["child_task"].cancelled()

    root_ctx = real_base_state_processor._root_context
    assert root_ctx is not None
    state = await root_ctx.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert (await state.get_state(CancelInsideState)).log == ["ping"]


@pytest.fixture
def wire_log(
    real_base_state_processor: BaseStateEventProcessor,
) -> list[tuple[str, Any]]:
    """Record what reaches the frontend, deltas and result records, in order.

    A delta sent in the same message as result records is logged before them,
    so the log reads the same whether a record rides with a delta or not.

    Args:
        real_base_state_processor: The unmocked BaseStateEventProcessor.

    Returns:
        The log of ("delta", delta) and ("result", record) entries.
    """
    log: list[tuple[str, Any]] = []
    root = real_base_state_processor._root_context
    assert root is not None

    async def emit_delta_impl(  # noqa: RUF029
        token: str, delta: Mapping[str, Mapping[str, Any]]
    ) -> None:
        log.append(("delta", delta))

    async def emit_result_impl(  # noqa: RUF029
        token: str,
        results: Sequence[Mapping[str, Any]],
        delta: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        if delta:
            log.append(("delta", delta))
        log.extend(("result", record) for record in results)

    real_base_state_processor._set_root_context(
        dataclasses.replace(
            root, emit_delta_impl=emit_delta_impl, emit_result_impl=emit_result_impl
        )
    )
    return log


def _records(log: list[tuple[str, Any]], request_id: str) -> list[Mapping[str, Any]]:
    """The result records sent for one request, in order.

    Args:
        log: The wire log.
        request_id: The request id.

    Returns:
        The records.
    """
    return [
        entry for kind, entry in log if kind == "result" and entry["id"] == request_id
    ]


async def test_request_receives_yielded_values_after_the_deltas_before_them(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """Each yielded value follows the changes made before it; the return value completes.

    Events the handler chains run under no request, so they report nothing.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """

    class StreamState(State):
        n: int = 0

        @event
        def stream(self):
            self.n = 1
            yield "a"
            self.n = 2
            yield {"b": 2}
            yield StreamState.bump()
            return []  # noqa: B901

        @event
        def bump(self):
            self.n = 10
            return "unreported"

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(StreamState.stream())[0], request_id="r1"
        )
        assert await future.wait_all() == []
        await processor.join(5)

    name, key = StreamState.get_full_name(), f"n{FIELD_MARKER}"
    trace = [
        entry if kind == "result" else ("n", entry[name][key])
        for kind, entry in wire_log
        if kind == "result" or key in entry.get(name, {})
    ]
    # The hydration snapshot carries the default first.
    assert trace == [
        ("n", 0),
        ("n", 1),
        {"id": "r1", "value": "a"},
        ("n", 2),
        {"id": "r1", "value": {"b": 2}},
        {"id": "r1", "value": [], "done": True},
        ("n", 10),
    ]


async def test_request_completes_without_a_value(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """A handler that returns nothing completes its request with a bare done record.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """

    class NoValueState(State):
        n: int = 0

        @event
        def set_n(self):
            self.n = 5

        @event
        def nothing(self):
            pass

    async with real_base_state_processor as processor:
        for spec, request_id in (
            (NoValueState.set_n(), "a"),
            (NoValueState.nothing(), "b"),
        ):
            future = await processor.enqueue(
                token, Event.from_event_type(spec)[0], request_id=request_id
            )
            await future

    assert _records(wire_log, "a") == [{"id": "a", "done": True}]
    assert _records(wire_log, "b") == [{"id": "b", "done": True}]
    # The change reached the frontend before the request completed.
    done_at = wire_log.index(("result", {"id": "a", "done": True}))
    assert any(
        kind == "delta"
        and entry.get(NoValueState.get_full_name(), {}).get(f"n{FIELD_MARKER}") == 5
        for kind, entry in wire_log[:done_at]
    )


async def test_request_that_chains_completes_with_its_final_delta(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A handler that returns events sends its completion in the same message as its delta.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """

    class ChainDoneState(State):
        n: int = 0
        m: int = 0

        @event
        def chain(self):
            self.n = 1
            return ChainDoneState.chained

        @event
        def chained(self):
            self.m = 1

    messages: list[tuple[Mapping[str, Any] | None, Sequence[Mapping[str, Any]]]] = []
    root = real_base_state_processor._root_context
    assert root is not None

    async def emit_delta_impl(  # noqa: RUF029
        token: str, delta: Mapping[str, Mapping[str, Any]]
    ) -> None:
        messages.append((delta, ()))

    async def emit_result_impl(  # noqa: RUF029
        token: str,
        results: Sequence[Mapping[str, Any]],
        delta: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        messages.append((delta, results))

    real_base_state_processor._set_root_context(
        dataclasses.replace(
            root, emit_delta_impl=emit_delta_impl, emit_result_impl=emit_result_impl
        )
    )
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(ChainDoneState.chain())[0], request_id="c"
        )
        await future.wait_all()
        await processor.join(5)

    name = ChainDoneState.get_full_name()
    done = [
        delta
        for delta, results in messages
        if {"id": "c", "done": True} in list(results)
    ]
    assert len(done) == 1
    assert done[0] is not None
    assert done[0][name][f"n{FIELD_MARKER}"] == 1
    # The chained event still ran, reporting nothing, after the completion.
    completion_index = next(
        i
        for i, (_, results) in enumerate(messages)
        if {"id": "c", "done": True} in list(results)
    )
    chained_index = next(
        i
        for i, (delta, _) in enumerate(messages)
        if delta is not None and delta.get(name, {}).get(f"m{FIELD_MARKER}") == 1
    )
    assert chained_index > completion_index
    assert sum(len(results) for _, results in messages) == 1


async def test_request_completes_after_an_inline_run_it_scheduled_and_did_not_start(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """A run the handler scheduled right before returning still lands before the completion.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """

    class ScheduledDoneState(State):
        n: int = 0
        m: int = 0

        @event
        def child(self):
            self.m = 1

        @event
        def parent(self):
            # Returns before the task gets to run.
            asyncio.ensure_future(ScheduledDoneState.child())  # noqa: RUF006
            self.n = 1
            return "parent"

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token,
            Event.from_event_type(ScheduledDoneState.parent())[0],
            request_id="s",
        )
        assert await asyncio.wait_for(future, 5) == "parent"
        await processor.join(5)

    name = ScheduledDoneState.get_full_name()
    trace = [
        entry
        if kind == "result"
        else {key: entry[name][key] for key in sorted(entry[name])}
        for kind, entry in wire_log
        if kind == "result" or name in entry
    ]
    assert trace == [
        {f"m{FIELD_MARKER}": 0, f"n{FIELD_MARKER}": 0},
        {f"m{FIELD_MARKER}": 1, f"n{FIELD_MARKER}": 1},
        {"id": "s", "value": "parent", "done": True},
    ]


@pytest.mark.parametrize("sharing", [False, True])
async def test_request_completes_after_the_inline_runs_it_started(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
    sharing: bool,
):
    """A request whose handler started an inline run completes once that run is done.

    So does one whose handler started a task that shares its lock.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
        sharing: Whether the handler starts a task sharing its lock instead.
    """
    release = asyncio.Event()

    class InlineDoneState(State):
        n: int = 0
        m: int = 0

        async def _share(self):
            async with self:
                await release.wait()
                self.m = 1

        @event
        async def child(self):
            await release.wait()
            self.m = 1

        @event
        async def parent(self):
            asyncio.ensure_future(  # noqa: RUF006
                self._share() if sharing else InlineDoneState.child()
            )
            # Let the child start under the lock before returning.
            await asyncio.sleep(0)
            self.n = 1
            return "parent"

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(InlineDoneState.parent())[0], request_id="p"
        )
        await asyncio.sleep(0.05)
        # The parent returned, but its request waits for the inline child.
        assert _records(wire_log, "p") == []
        release.set()
        assert await asyncio.wait_for(future, 5) == "parent"

    name = InlineDoneState.get_full_name()
    trace = [
        entry
        if kind == "result"
        else {key: entry[name][key] for key in sorted(entry[name])}
        for kind, entry in wire_log
        if kind == "result" or name in entry
    ]
    assert trace == [
        {f"m{FIELD_MARKER}": 0, f"n{FIELD_MARKER}": 0},
        # The child's flush carries the parent's change too, as they share
        # the locked tree; the completion follows with nothing left to send.
        {f"m{FIELD_MARKER}": 1, f"n{FIELD_MARKER}": 1},
        {"id": "p", "value": "parent", "done": True},
    ]


async def test_request_with_an_invalid_return_fails_after_its_delta(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """Events mixed with values fail the request, after the handler's changes went out.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """

    class MixedReturnState(State):
        value: str = "old"

        @event
        def handler(self):
            self.value = "new"
            return ["x", MixedReturnState.other]

        @event
        def other(self):
            pass

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(MixedReturnState.handler())[0], request_id="r"
        )
        with pytest.raises(TypeError) as raised:
            await future

    message = (
        "Your handler test_request_with_an_invalid_return_fails_after_its_delta."
        "<locals>.MixedReturnState.handler must only return/yield: None, Events or"
        " other EventHandlers referenced by their class (i.e. using `type(self)` or"
        " other class references), or a result value; not events mixed with other"
        " values, nor coroutines it did not await. Returned events of types"
        " <class 'str'>, <class 'reflex_base.event.EventHandler'>."
    )
    assert str(raised.value) == message
    records = _records(wire_log, "r")
    assert records == [{"id": "r", "error": f"TypeError: {message}"}]
    error_at = wire_log.index(("result", records[0]))
    key = f"value{FIELD_MARKER}"
    assert any(
        kind == "delta"
        and entry.get(MixedReturnState.get_full_name(), {}).get(key) == "new"
        for kind, entry in wire_log[:error_at]
    )


async def test_values_without_a_request_are_dropped(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """An event the frontend did not give an id (an older frontend) yields values freely.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """

    class NoRequestState(State):
        n: int = 0

        @event
        async def stream(self):
            self.n = 1
            yield 1
            yield [2]

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(NoRequestState.stream())[0]
        )
        assert await future is None

    assert not [entry for kind, entry in wire_log if kind == "result"]
    assert any(
        entry.get(NoRequestState.get_full_name(), {}).get(f"n{FIELD_MARKER}") == 1
        for kind, entry in wire_log
        if kind == "delta"
    )


@pytest.mark.parametrize(
    ("env_mode", "error"),
    [
        (constants.Env.DEV, "ValueError: bad page"),
        (constants.Env.PROD, "Contact the website administrator."),
    ],
)
async def test_request_fails_with_the_handler_exception(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    env_mode: constants.Env,
    error: str,
):
    """A raising handler fails its request, after the values it yielded; prod hides why.

    The backend exception handler still runs.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
        monkeypatch: pytest monkeypatch fixture.
        env_mode: The environment mode to run in.
        error: The expected error text.
    """
    monkeypatch.setenv(environment.REFLEX_ENV_MODE.name, env_mode.value)

    class FailState(State):
        @event
        async def fail(self):
            yield "partial"
            msg = "bad page"
            raise ValueError(msg)

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(FailState.fail())[0], request_id="r"
        )
        with pytest.raises(ValueError) as raised:
            await future
    assert str(raised.value) == "bad page"
    assert _records(wire_log, "r") == [
        {"id": "r", "value": "partial"},
        {"id": "r", "error": error},
    ]
    assert len(captured) == 1


async def test_inline_awaited_handler_values_stay_with_the_awaiting_handler(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """A handler awaited inline shares its caller's context but not its request.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """

    class InlineState(State):
        @event
        def inner(self):
            yield "inner value"
            return "inner result"  # noqa: B901

        @event
        async def outer(self):
            got = await InlineState.inner()
            yield "outer value"
            yield got

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(InlineState.outer())[0], request_id="r"
        )
        await future
    assert _records(wire_log, "r") == [
        {"id": "r", "value": "outer value"},
        {"id": "r", "value": "inner result"},
        {"id": "r", "done": True},
    ]


async def test_cancelled_request_completes_once(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """A request cancelled while queued or while running completes exactly once.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """
    gate = asyncio.Event()
    started = asyncio.Event()

    class CancelState(State):
        @event
        async def slow(self):
            started.set()
            await gate.wait()
            return "slow"

        @event
        def quick(self):
            return "quick"

    async with real_base_state_processor as processor:
        running = await processor.enqueue(
            token, Event.from_event_type(CancelState.slow())[0], request_id="running"
        )
        queued = await processor.enqueue(
            token, Event.from_event_type(CancelState.quick())[0], request_id="queued"
        )
        await started.wait()
        queued.cancel()
        running.cancel()
        await processor.join(5)

    cancelled = {"done": True, "cancelled": True}
    assert _records(wire_log, "queued") == [{"id": "queued", **cancelled}]
    assert _records(wire_log, "running") == [{"id": "running", **cancelled}]


async def test_background_request_completes_when_the_task_ends(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """A background handler streams values inside and outside ``async with self``.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """

    class BackgroundResultState(State):
        n: int = 0

        @event(background=True)
        async def work(self):
            yield "outside"
            async with self:
                self.n = 3
            yield "inside done"
            async with self:
                self.n = 4
                yield "under lock"
            yield {"n": 4}

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token,
            Event.from_event_type(BackgroundResultState.work())[0],
            request_id="bg",
        )
        assert await future is None
    assert _records(wire_log, "bg") == [
        {"id": "bg", "value": "outside"},
        {"id": "bg", "value": "inside done"},
        {"id": "bg", "value": "under lock"},
        {"id": "bg", "value": {"n": 4}},
        {"id": "bg", "done": True},
    ]
    # The change made under the lock reached the frontend before the value.
    name, key = BackgroundResultState.get_full_name(), f"n{FIELD_MARKER}"
    value_at = wire_log.index(("result", {"id": "bg", "value": "under lock"}))
    assert any(
        kind == "delta" and entry.get(name, {}).get(key) == 4
        for kind, entry in wire_log[:value_at]
    )


async def test_yielding_a_bound_handler_still_raises_type_error(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """``yield self.other`` is the classic mistake for ``type(self).other``, not a result.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """

    class BoundYieldState(State):
        @event
        def other(self):
            pass

        @event
        def handler(self):
            yield self.other

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(BoundYieldState.handler())[0], request_id="r"
        )
        with pytest.raises(TypeError) as raised:
            await future
    assert str(raised.value) == (
        "Your handler test_yielding_a_bound_handler_still_raises_type_error"
        ".<locals>.BoundYieldState.handler must only return/yield: None, Events or "
        "other EventHandlers referenced by their class (i.e. using `type(self)` or "
        "other class references), or a result value; not events mixed with other "
        "values, nor coroutines it did not await. Returned events of types "
        "<class 'method'>."
    )
    assert len(captured) == 1
    assert [record.keys() for record in _records(wire_log, "r")] == [{"id", "error"}]


async def test_stop_reports_requests_cancelled_by_the_shutdown(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """A request the shutdown cancels is completed before stop() returns.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """
    gate = asyncio.Event()

    class ShutdownState(State):
        @event
        async def wait(self):
            await gate.wait()

    real_base_state_processor.graceful_shutdown_timeout = 0
    async with real_base_state_processor as processor:
        for request_id in ("first", "second"):
            await processor.enqueue(
                token,
                Event.from_event_type(ShutdownState.wait())[0],
                request_id=request_id,
            )
    cancelled = {"done": True, "cancelled": True}
    assert _records(wire_log, "first") == [{"id": "first", **cancelled}]
    assert _records(wire_log, "second") == [{"id": "second", **cancelled}]


async def test_request_cancelled_while_sending_its_completion_still_completes(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A cancellation landing while the done record is being sent is still reported.

    A background handler returning outside ``async with self`` completes its
    request with a record of its own, after the handler finished.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    sending_done = asyncio.Event()
    records: list[Mapping[str, Any]] = []

    async def emit_result_impl(
        token: str,
        results: Sequence[Mapping[str, Any]],
        delta: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        if any(record.get("done") and "cancelled" not in record for record in results):
            sending_done.set()
            await asyncio.Event().wait()
        records.extend(results)

    root = real_base_state_processor._root_context
    assert root is not None
    real_base_state_processor._set_root_context(
        dataclasses.replace(root, emit_result_impl=emit_result_impl)
    )

    class AnswerState(State):
        @event(background=True)
        async def answer(self) -> int:
            return 42

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(AnswerState.answer())[0], request_id="r"
        )
        await sending_done.wait()
        future.cancel()
        await processor.join(5)
    assert records == [{"id": "r", "done": True, "cancelled": True}]


async def test_request_for_an_unknown_handler_fails_instead_of_waiting(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """An event no handler is registered for fails its future and its request.

    A stale frontend can still call a handler the backend no longer has.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event(name="state.no_such_handler"), request_id="r"
        )
        with pytest.raises(KeyError) as raised:
            await asyncio.wait_for(future, 5)
    message = "No registered handler found for event: state.no_such_handler"
    assert raised.value.args == (message,)
    assert _records(wire_log, "r") == [{"id": "r", "error": f"KeyError: {message!r}"}]


async def test_cancelled_request_completes_after_the_handlers_final_changes(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    wire_log: list[tuple[str, Any]],
    token: str,
):
    """A running request's cancellation is reported after its last writes went out.

    The final flush resolves an async computed var, so it suspends; the
    cancelled record must still not overtake its delta.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        wire_log: The ordered log of what reaches the frontend.
        token: The client token.
    """
    started = asyncio.Event()

    class FlushOnCancelState(State):
        n: int = 0

        @rx.var
        async def doubled(self) -> int:
            await asyncio.sleep(0)
            return self.n * 2

        @event
        async def work(self):
            self.n = 5
            started.set()
            await asyncio.Event().wait()

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(FlushOnCancelState.work())[0], request_id="r"
        )
        await started.wait()
        future.cancel()
        await processor.join(5)

    name, key = FlushOnCancelState.get_full_name(), f"n{FIELD_MARKER}"
    cancelled = {"id": "r", "done": True, "cancelled": True}
    assert _records(wire_log, "r") == [cancelled]
    flushed_at = next(
        index
        for index, (kind, entry) in enumerate(wire_log)
        if kind == "delta" and entry.get(name, {}).get(key) == 5
    )
    assert flushed_at < wire_log.index(("result", cancelled))


@pytest.mark.parametrize(
    ("catches", "expected_results", "expected_reported"),
    [
        (True, ["ValueError('boom')"], []),
        (False, [], ["ValueError('boom')"]),
    ],
)
async def test_exception_of_handler_awaited_from_background_is_the_callers(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    catches: bool,
    expected_results: list[str],
    expected_reported: list[str],
):
    """An awaited handler's exception reaches the backend handler only if uncaught.

    The background task awaits with no lock held, so the handler is enqueued.
    Its exception is raised from the await like the inline call's: caught, it
    is not reported; uncaught, the background task's failure reports it once.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        catches: Whether the background task catches the exception.
        expected_results: The exceptions the background task caught.
        expected_reported: The exceptions the backend exception handler got.
    """
    results: list[str] = []
    reported: list[str] = []

    class BgBoomState(State):
        total: int = 0

        @event
        def boom(self):
            self.total += 1000
            msg = "boom"
            raise ValueError(msg)

        @event(background=True)
        async def run(self, catches: bool):
            try:
                await BgBoomState.boom()
            except ValueError as ex:
                if not catches:
                    raise
                results.append(repr(ex))

    real_base_state_processor.backend_exception_handler = lambda ex: reported.append(
        repr(ex)
    )
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(BgBoomState.run(catches))[0]
        )
        with contextlib.suppress(ValueError):
            await future.wait_all()

    assert results == expected_results
    assert reported == expected_reported
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(BgBoomState)).total == 1000


@pytest.mark.parametrize(
    "processor_state_manager", ["in_process", "redis"], indirect=True
)
async def test_superseding_handler_awaited_from_background_returns_finished_result(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A background task gets the result of a superseding handler run that finished.

    The second task waits for the state lock the first search holds, and
    supersedes it as soon as that search has returned. With the in-memory
    manager that is before the first search's future was resolved.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    results: list[str] = []
    started = asyncio.Event()
    release = asyncio.Event()

    class BgSearchState(State):
        query: str = ""

        @event(supersedes=True)
        async def search(self, q: str) -> str:
            if q == "first":
                started.set()
                await release.wait()
            self.query = q
            return q.upper()

        @event(background=True)
        async def run(self, q: str):
            try:
                result = await BgSearchState.search(q)
            except asyncio.CancelledError:
                result = "cancelled"
            results.append(f"{q} -> {result}")

    async with real_base_state_processor as processor:
        first = await processor.enqueue(
            token, Event.from_event_type(BgSearchState.run("first"))[0]
        )
        await asyncio.wait_for(started.wait(), timeout=5)
        second = await processor.enqueue(
            token, Event.from_event_type(BgSearchState.run("second"))[0]
        )
        # Let the second task start and queue for the lock the search holds.
        await asyncio.sleep(0.1)
        release.set()
        await asyncio.wait_for(
            asyncio.gather(first.wait_all(), second.wait_all()), timeout=5
        )

    assert results == ["first -> FIRST", "second -> SECOND"]
    async with _read_back(real_base_state_processor, token) as root:
        assert (await root.get_state(BgSearchState)).query == "second"


async def test_returned_undecorated_state_method_raises_type_error(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """With explicit event handlers, a returned undecorated method names the decorator.

    It is a mistaken event like an uncalled event creator, not a result to drop.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setattr(get_config(), "state_explicit_event_handlers", True)

    class UndecoratedReturnState(State):
        def plain(self):
            pass

        @event
        def returns_plain(self):
            return UndecoratedReturnState.plain

    captured: list[Exception] = []
    real_base_state_processor.backend_exception_handler = captured.append
    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(UndecoratedReturnState.returns_plain())[0]
        )
        with pytest.raises(
            TypeError,
            match=r"UndecoratedReturnState\.plain is not an event handler\. Decorate it with `@rx\.event`",
        ):
            await future
        await processor.join(5)
    assert len(captured) == 1


def _record_browser_calls(
    processor: BaseStateEventProcessor, results: list[Any]
) -> list[tuple[str, str, dict[str, Any], float | None]]:
    """Answer the processor's browser calls with the given results, in order.

    Args:
        processor: The processor whose root context sends the calls.
        results: The values the browser returns, one per call.

    Returns:
        The calls made: token, event name, payload and timeout.
    """
    calls: list[tuple[str, str, dict[str, Any], float | None]] = []

    async def call_frontend_impl(  # noqa: RUF029
        token: str, event: Event, timeout: float | None
    ) -> Any:
        calls.append((token, event.name, event.payload, timeout))
        return results[len(calls) - 1]

    assert processor._root_context is not None
    processor._set_root_context(
        dataclasses.replace(
            processor._root_context, call_frontend_impl=call_frontend_impl
        )
    )
    return calls


async def test_await_browser_call_from_background_returns_the_browser_result(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A background handler awaits a script's result; the timeout is not sent to the browser.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    calls = _record_browser_calls(real_base_state_processor, [2, {"w": 800}, None])
    results: list[Any] = []

    class BrowserCallState(State):
        @event(background=True)
        async def run(self):
            results.append(await rx.call_script("1 + 1"))
            results.append(await rx.call_function("() => ({w: 800})", timeout=2))
            results.append(await rx.run_script("null", timeout=None))

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(BrowserCallState.run())[0]
        )
        await future.wait_all()

    assert results == [2, {"w": 800}, None]
    assert calls == [
        (
            token,
            "_call_script",
            {"javascript_code": "1 + 1", "callback": None},
            get_config().browser_call_timeout,
        ),
        (
            token,
            "_call_function",
            {"function": "() => ({w: 800})", "callback": None},
            2,
        ),
        (token, "_call_function", {"function": "(() => null)", "callback": None}, None),
    ]


async def test_await_browser_call_under_the_lock_or_with_a_callback_raises(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """A browser call is not awaited while the lock is held, nor with a callback too.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    calls = _record_browser_calls(real_base_state_processor, [])
    errors: dict[str, str] = {}
    lock_error = (
        "`_call_script` cannot be awaited while the state lock is held, as every "
        "other event of this tab would wait for the browser's answer; await it in "
        "a background event handler, outside `async with self`."
    )

    class LockedBrowserCallState(State):
        @event
        async def foreground(self):
            try:
                await rx.call_script("1")
            except EventHandlerTypeError as ex:
                errors["foreground"] = str(ex)

        @event(background=True)
        async def background(self):
            async with self:
                try:
                    await rx.call_script("1")
                except EventHandlerTypeError as ex:
                    errors["async with self"] = str(ex)
            try:
                await rx.call_function("() => 1", callback=rx.console_log)
            except EventHandlerTypeError as ex:
                errors["callback"] = str(ex)

    async with real_base_state_processor as processor:
        for handler in (
            LockedBrowserCallState.foreground,
            LockedBrowserCallState.background,
        ):
            future = await processor.enqueue(token, Event.from_event_type(handler())[0])
            await future.wait_all()

    assert errors == {
        "foreground": lock_error,
        "async with self": lock_error,
        "callback": "`_call_function` was given a callback and awaited; pass "
        "either callback= or await its result, not both.",
    }
    assert calls == []


async def test_await_browser_call_without_a_frontend_raises(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    token: str,
):
    """With no frontend attached to the processor, a browser call fails at once.

    Args:
        wired_app: The App wired to the processor's state manager.
        real_base_state_processor: The unmocked BaseStateEventProcessor.
        token: The client token.
    """
    errors: list[str] = []

    class NoFrontendState(State):
        @event(background=True)
        async def run(self):
            try:
                await rx.call_script("1")
            except BrowserDisconnectedError as ex:
                errors.append(str(ex))

    async with real_base_state_processor as processor:
        future = await processor.enqueue(
            token, Event.from_event_type(NoFrontendState.run())[0]
        )
        await future.wait_all()

    assert errors == [
        (
            "`_call_script` cannot run in a browser: the app is running without a "
            "frontend connection (for example in a test, or a process that runs "
            "only the backend), so no tab can return a result. Await browser "
            "scripts in handlers triggered from a page of the running app, and "
            "catch BrowserDisconnectedError where no page may be connected."
        )
    ]


async def test_superseded_hydrate_waiters_across_restart(
    wired_app: App,
    real_base_state_processor: BaseStateEventProcessor,
    emitted_events: list[tuple[str, tuple[Event, ...]]],
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """Only live searches wait, and a restarted processor requests a new hydrate."""

    class SearchState(State):
        queries: list[str] = []

        @event(supersedes=True)
        def search(self, query: str):
            self.queries = [*self.queries, query]

    wired_app.add_page(lambda: rx.text("index"), route="/")
    processor = real_base_state_processor
    held = _held_for_hydrate(monkeypatch, processor, 1)

    async def search(query: str):
        held.clear()
        future = await processor.enqueue(
            token,
            _client_event(SearchState.search(query), _view("/")),
            _from_client=True,
        )
        await asyncio.wait_for(held.wait(), timeout=5)
        return future

    request = (token, (Event(name=CompileVars.REHYDRATE),))
    async with processor:
        processor._connected_clients.add(token)
        first = await search("a")
        second = await search("ab")
        assert first.cancelled()
        assert len(processor._awaiting_hydrate[token]) == 1
        assert emitted_events == [request]

    assert second.cancelled()
    assert not processor._awaiting_hydrate
    assert not processor._connected_clients
    async with processor:
        processor._connected_clients.add(token)
        latest = await search("abc")
        assert emitted_events == [request, request]
        hydrate = await processor.enqueue(
            token,
            _client_event(State.hydrate_and_load(vars={}), _view("/")),  # pyright: ignore[reportCallIssue]
            _from_client=True,
        )
        await asyncio.wait_for(hydrate.wait_all(), timeout=5)
        await asyncio.wait_for(latest.wait_all(), timeout=5)

    async with _read_back(processor, token) as root:
        assert (await root.get_state(SearchState)).queries == ["abc"]
