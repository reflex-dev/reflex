"""Test fixtures."""

import collections
import contextlib
import dataclasses
import enum
import inspect
import io
import os
import platform
import re
import sys
import traceback
import uuid
from collections.abc import AsyncGenerator, Callable, Coroutine, Generator, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any
from unittest import mock

import pytest
import pytest_asyncio
import reflex_base.config
from opentelemetry import trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from reflex_base import otel
from reflex_base.components.memo import MEMOS
from reflex_base.constants import REFLEX_VAR_CLOSING_TAG, REFLEX_VAR_OPENING_TAG
from reflex_base.event import Event, EventSpec
from reflex_base.event.context import EventContext
from reflex_base.event.processor import BaseStateEventProcessor, EventProcessor
from reflex_base.registry import RegistrationContext
from reflex_base.session import SessionTokenManager
from reflex_base.utils import log

from reflex.app import App
from reflex.istate.manager import StateManager
from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.redis import StateManagerRedis
from reflex.model import ModelRegistry
from reflex.state import BaseState
from reflex.testing import chdir
from reflex.utils import prerequisites
from tests.units.mock_redis import mock_redis

from .states.upload import SubUploadState, UploadState

_VAR_TAG = re.compile(
    rf"{re.escape(REFLEX_VAR_OPENING_TAG)}-?\d+{re.escape(REFLEX_VAR_CLOSING_TAG)}"
)


def pytest_configure(config: pytest.Config) -> None:
    """Fail the test running when a coroutine that was never awaited is finalized.

    Its RuntimeWarning becomes an error, which pytest reports as an unraisable
    exception of that test. A coroutine kept alive by a reference cycle is only
    finalized by a later garbage collection, maybe during another test, so each
    coroutine records where it was created, which the error shows.

    Args:
        config: The pytest config.
    """
    sys.set_coroutine_origin_tracking_depth(10)
    config.addinivalue_line(
        "filterwarnings", "error:coroutine .* was never awaited:RuntimeWarning"
    )
    config.addinivalue_line(
        "filterwarnings",
        "error:Exception ignored .*<coroutine object:pytest.PytestUnraisableExceptionWarning",
    )


def pytest_make_parametrize_id(config: pytest.Config, val: object, argname: str):
    """Drop the per-process Var hash from the id of a string embedding a Var.

    An f-string records each Var it embeds by ``hash()``, which differs between
    processes, and pytest-xdist refuses to run when workers collect different ids.

    Args:
        config: The pytest config.
        val: The parameter value.
        argname: The parameter name.

    Returns:
        The id with each Var tag removed, or None for pytest's default id.
    """
    if isinstance(val, str) and REFLEX_VAR_OPENING_TAG in val:
        return _VAR_TAG.sub("", val)
    return None


@pytest.fixture(autouse=True)
def _restore_environ() -> Generator[None, None, None]:
    """Restore os.environ after each test.

    Code under test exports settings for subprocesses (``set_log_level`` sets
    REFLEX_LOGLEVEL, AppHarness disables telemetry), which ``monkeypatch.delenv``
    of an unset variable does not undo. A leftover value then changes the config
    of every later test in the same process.

    Yields:
        None.
    """
    saved = dict(os.environ)
    yield
    if os.environ != saved:
        os.environ.clear()
        os.environ.update(saved)


@pytest.fixture(autouse=True)
def _forget_compile_start() -> Generator[None, None, None]:
    """Unset the compile cache's racy-edit threshold between tests.

    A compile sets it before importing the app; a test that writes files
    after another test compiled would otherwise record them as racy.

    Yields:
        None.
    """
    from reflex.compiler import page_cache

    yield
    page_cache._compile_start_ns = None


@pytest.fixture(autouse=True)
def _isolate_app_in_context() -> Generator[None, None, None]:
    """Reset the App and Config slots on the active context between tests.

    Unit tests repeatedly instantiate `rx.App` with different mocked configs.
    Keep class registrations shared, but do not let an earlier test's App or
    Config leak into the next one.

    Yields:
        None.
    """
    ctx = RegistrationContext.ensure_context()
    object.__setattr__(ctx, "_app", None)
    object.__setattr__(ctx, "_config", None)
    yield
    object.__setattr__(ctx, "_app", None)
    object.__setattr__(ctx, "_config", None)


@pytest.fixture
def clean_config_modules() -> Generator[None, None, None]:
    """Drop the modules and dep records a real rxconfig load leaves behind.

    Yields:
        None, once the module table is clean.
    """
    names = (
        "rxconfig",
        "side_module",
        "chdir_dep_module",
        "reload_dep_module",
        "shared_helper",
        "config_reload_state_module",
        "failing_dep_module",
        "kept_helper",
        "failed_only_helper",
        "initial_dep_module",
        "later_dep_module",
    )
    try:
        yield
    finally:
        for name in names:
            sys.modules.pop(name, None)
        reflex_base.config._config_module_deps.clear()
        reflex_base.config._config_module_deps_root = None
        reflex_base.config._loaded_config_module = None


@pytest.fixture(autouse=True)
def _session_token_compatibility_mode() -> Generator[None, None, None]:
    """Run unit tests in the session mode that allows tokens without a session.

    Most unit tests address state with a plain token and no browser session,
    which the default enforce mode rejects. Tests of session ownership set the
    mode that they cover. The patch is local to this fixture: the shared
    ``monkeypatch`` fixture here would change the teardown order of every test.

    Yields:
        Control while the mode is set.
    """
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
        yield


@pytest.fixture(autouse=True)
def _isolate_managed_logging() -> Generator[None, None, None]:
    """Run each test outside managed logging and detach the sinks it attached.

    Invoking the reflex CLI in-process enables managed logging for the whole
    process, so without this every later test would inherit it. A private
    MonkeyPatch, rather than the ``monkeypatch`` fixture, leaves the teardown
    order of other autouse fixtures unchanged.

    Yields:
        None.
    """
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv(log._MANAGED_ENV_VAR, raising=False)
        yield
        log._reset()


@pytest.fixture
def app() -> App:
    """A base app.

    Returns:
        The app.
    """
    return App()


@pytest.fixture
def app_module_mock(monkeypatch) -> mock.Mock:
    """Mock the app module.

    This overwrites prerequisites.get_app to return the mock for the app module.

    To use this in your test, assign `app_module_mock.app = rx.App(...)`.

    Args:
        monkeypatch: pytest monkeypatch fixture.

    Returns:
        The mock for the main app module.
    """
    app_module_mock = mock.Mock()
    get_app_mock = mock.Mock(return_value=app_module_mock)
    monkeypatch.setattr(prerequisites, "get_app", get_app_mock)
    return app_module_mock


@pytest.fixture
def mock_app(app_module_mock: mock.Mock, app: App) -> App:
    """A mocked dummy app per test.

    Args:
        app_module_mock: The mock for the main app module.
        app: A default App instance.

    Returns:
        The mock app instance.
    """
    app_module_mock.app = app
    return app


@pytest.fixture
def namespace_app(monkeypatch: pytest.MonkeyPatch) -> mock.Mock:
    """A mock app for an event namespace, with a local token manager.

    Redis is disabled so token linking cannot leak into a shared Redis. Browser
    sessions are off; a test of them sets the mode it covers.

    Args:
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        The mock app.
    """
    monkeypatch.setattr(prerequisites, "check_redis_used", lambda: False)
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "off")
    app = mock.Mock()
    app._state = None
    app._channels = {}
    app.set_contexts = contextlib.nullcontext
    app.router = mock.Mock(return_value=None)
    app._session_token_manager = SessionTokenManager("test", secrets=(b"s" * 32,))
    # Like the EventFuture enqueue returns, which a dev namespace adds a done
    # callback to.
    app.event_processor.enqueue = mock.AsyncMock(return_value=mock.Mock())
    return app


@pytest.fixture
def linked_state(namespace_app: mock.Mock) -> mock.Mock:
    """The state a namespace app loads when a connect links its token.

    Each load is recorded on ``namespace_app.state_manager.modify_state``.

    Args:
        namespace_app: The mock app.

    Returns:
        The state.
    """
    namespace_app._state = mock.Mock()
    state = mock.Mock(router_data={})
    namespace_app.state_manager.modify_state = mock.Mock(
        return_value=mock.AsyncMock(__aenter__=mock.AsyncMock(return_value=state))
    )
    return state


@pytest.fixture
def boot_event() -> dict[str, Any]:
    """The hydrate event a frontend sends with its connect.

    Returns:
        The event payload.
    """
    return {"name": "state.hydrate_and_load", "payload": {}, "router_data": {}}


@pytest.fixture(scope="session")
def windows_platform() -> bool:
    """Check if system is windows.

    Returns:
        whether system is windows.
    """
    return platform.system() == "Windows"


@pytest.fixture
def upload_sub_state_event_spec():
    """Create an event Spec for a substate.

    Returns:
        Event Spec.
    """
    return EventSpec(handler=SubUploadState.handle_upload, upload=True)  # pyright: ignore [reportCallIssue]


@pytest.fixture
def upload_event_spec():
    """Create an event Spec for a multi-upload base state.

    Returns:
        Event Spec.
    """
    return EventSpec(handler=UploadState.handle_upload1, upload=True)  # pyright: ignore [reportCallIssue]


@pytest.fixture
def base_config_values() -> dict:
    """Get base config values.

    Returns:
        Dictionary of base config values
    """
    return {"app_name": "app"}


@pytest.fixture
def base_db_config_values() -> dict:
    """Get base DBConfig values.

    Returns:
        Dictionary of base db config values
    """
    return {"database": "db"}


@pytest.fixture
def sqlite_db_config_values(base_db_config_values) -> dict:
    """Get sqlite DBConfig values.

    Args:
        base_db_config_values: Base DBConfig fixture.

    Returns:
        Dictionary of sqlite DBConfig values
    """
    base_db_config_values["engine"] = "sqlite"
    return base_db_config_values


@pytest.fixture
def router_data_headers() -> dict[str, str]:
    """Router data headers.

    Returns:
        client headers
    """
    return {
        "host": "localhost:8000",
        "connection": "Upgrade",
        "pragma": "no-cache",
        "cache-control": "no-cache",
        "user-agent": "Mock Agent",
        "upgrade": "websocket",
        "origin": "http://localhost:3000",
        "sec-websocket-version": "13",
        "accept-encoding": "gzip, deflate, br",
        "accept-language": "en-US,en;q=0.9",
        "cookie": "csrftoken=mocktoken; "
        "name=reflex;"
        " list_cookies=%5B%22some%22%2C%20%22random%22%2C%20%22cookies%22%5D;"
        " dict_cookies=%7B%22name%22%3A%20%22reflex%22%7D; val=true",
        "sec-websocket-key": "mock-websocket-key",
        "sec-websocket-extensions": "permessage-deflate; client_max_window_bits",
    }


@pytest.fixture
def router_data(router_data_headers: dict[str, str]) -> dict[str, str | dict]:
    """Router data.

    Args:
        router_data_headers: Headers fixture.

    Returns:
        Dict of router data.
    """
    return {
        "pathname": "/",
        "query": {},
        "token": "b181904c-3953-4a79-dc18-ae9518c22f05",
        "sid": "9fpxSzPb9aFMb4wFAAAH",
        "headers": router_data_headers,
        "ip": "127.0.0.1",
        "backend_url": "http://localhost:8000/",
    }


@pytest.fixture
def tmp_working_dir(tmp_path):
    """Create a temporary directory and chdir to it.

    After the test executes, chdir back to the original working directory.

    Args:
        tmp_path: pytest tmp_path fixture creates per-test temp dir

    Yields:
        subdirectory of tmp_path which is now the current working directory.
    """
    working_dir = tmp_path / "working_dir"
    working_dir.mkdir()
    with chdir(working_dir):
        yield working_dir


@pytest.fixture
def token() -> str:
    """Create a token.

    Returns:
        A fresh/unique token string.
    """
    return str(uuid.uuid4())


@pytest.fixture
def app_classes_module(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Create a throwaway module of app classes that a stored state can pickle.

    Tests break the module (remove it, delete a class, change a class) to
    simulate a deploy that changes classes held in a stored state.

    Args:
        monkeypatch: The pytest monkeypatch fixture.

    Returns:
        The module, registered in sys.modules, with Entry, Color and Point.
    """
    module = ModuleType("_reflex_test_app_classes")
    monkeypatch.setitem(sys.modules, module.__name__, module)

    @dataclasses.dataclass
    class Entry:
        name: str

    Entry.__module__ = module.__name__
    Entry.__qualname__ = "Entry"
    module.Entry = Entry  # pyright: ignore[reportAttributeAccessIssue]
    module.Color = enum.Enum(  # pyright: ignore[reportAttributeAccessIssue]
        "Color", {"RED": "red", "BLUE": "blue"}, module=module.__name__
    )
    module.Point = collections.namedtuple("Point", "x y", module=module.__name__)  # pyright: ignore[reportAttributeAccessIssue]
    return module


@pytest.fixture
def model_registry() -> Generator[type[ModelRegistry], None, None]:
    """Create a model registry.

    Yields:
        A fresh model registry.
    """
    yield ModelRegistry
    ModelRegistry._metadata = None


@pytest_asyncio.fixture(loop_scope="function", params=["in_process", "disk", "redis"])
async def state_manager(
    request: pytest.FixtureRequest, mock_root_event_context: EventContext
) -> AsyncGenerator[StateManager, None]:
    """Instance of state manager parametrized for redis and in-process.

    Args:
        request: pytest request object.
        mock_root_event_context: The mock root event context to use for the state manager.

    Yields:
        A state manager instance
    """
    if request.param == "redis":
        # Only construct the configured manager for the redis param. When
        # REFLEX_REDIS_URL is set, `StateManager.create()` returns a live
        # StateManagerRedis that starts a `_lock_task`, so building one for the
        # other params would orphan that task: it is replaced below and never
        # closed, and then blocks event-loop teardown.
        state_manager = StateManager.create()
        if not isinstance(state_manager, StateManagerRedis):
            state_manager = StateManagerRedis(redis=mock_redis())
    elif request.param == "disk":
        # explicitly NOT using redis
        state_manager = StateManagerDisk()
        assert not state_manager._states_locks
    else:
        state_manager = StateManagerMemory()
        assert not state_manager._states_locks

    orig_state_manager = mock_root_event_context.state_manager
    object.__setattr__(mock_root_event_context, "state_manager", state_manager)

    yield state_manager

    await state_manager.close()
    object.__setattr__(mock_root_event_context, "state_manager", orig_state_manager)


@pytest.fixture
def mock_event_processor_obj() -> EventProcessor:
    """Create an event processor.

    Returns:
        A fresh event processor.
    """

    def handle_backend_exception(ex: Exception) -> None:
        raise ex

    return EventProcessor(
        backend_exception_handler=handle_backend_exception, graceful_shutdown_timeout=1
    )


@pytest.fixture
def mock_base_state_event_processor_obj(
    monkeypatch: pytest.MonkeyPatch,
) -> BaseStateEventProcessor:
    """Create a BaseState event processor.

    Args:
        monkeypatch: pytest monkeypatch fixture.

    Returns:
        A fresh BaseState event processor.
    """
    monkeypatch.setattr(BaseStateEventProcessor, "_rehydrate", mock.AsyncMock())
    monkeypatch.setattr(
        BaseStateEventProcessor, "_rehydrate_snapshot", mock.AsyncMock()
    )

    def handle_backend_exception(ex: Exception) -> None:
        formatted_exc = "\n".join(traceback.format_exception(ex))
        pytest.fail(f"Event processor raised an unexpected exception:\n{formatted_exc}")

    return BaseStateEventProcessor(
        backend_exception_handler=handle_backend_exception, graceful_shutdown_timeout=1
    )


@pytest.fixture
def emitted_deltas() -> list[tuple[str, Mapping[str, Mapping[str, Any]]]]:
    """Create a list to store emitted deltas.

    Returns:
        A list to store emitted deltas.
    """
    return []


@pytest.fixture
def emitted_events() -> list[tuple[str, tuple[Event, ...]]]:
    """Create a list to store emitted events.

    Returns:
        A list to store emitted events.
    """
    return []


@pytest.fixture
def async_var_coroutines(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[type[BaseState]], list[Coroutine[Any, Any, Any]]]:
    """Record the coroutines ``get_value`` returns for the async computed vars of a state.

    Args:
        monkeypatch: Pytest monkeypatch fixture.

    Returns:
        A function that spies on a state class, its substates included, and
        returns the list the coroutines are appended to.
    """

    def spy_on(state_cls: type[BaseState]) -> list[Coroutine[Any, Any, Any]]:
        made: list[Coroutine[Any, Any, Any]] = []
        get_value = state_cls.get_value

        def spy(self: BaseState, key: str) -> Any:
            value = get_value(self, key)
            if inspect.iscoroutine(value):
                made.append(value)
            return value

        monkeypatch.setattr(state_cls, "get_value", spy)
        return made

    return spy_on


@pytest_asyncio.fixture
async def mock_root_event_context(
    mock_base_state_event_processor_obj: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, Mapping[str, Mapping[str, Any]]]],
    emitted_events: list[tuple[str, tuple[Event, ...]]],
) -> AsyncGenerator[EventContext]:
    """Create a mock event context.

    Args:
        mock_base_state_event_processor_obj: The mock event processor to use for the context's enqueue implementation.
        emitted_deltas: The list to store emitted deltas.
        emitted_events: The list to store emitted events.

    Yields:
        A mock event context.
    """

    async def emit_delta_impl(  # noqa: RUF029
        token: str, delta: Mapping[str, Mapping[str, Any]]
    ) -> None:
        """Mock emit delta implementation that records emitted deltas.

        Args:
            token: The client token to emit the delta to.
            delta: The delta to emit.
        """
        emitted_deltas.append((token, delta))

    async def emit_event_impl(token: str, *events: Event) -> None:  # noqa: RUF029
        """Mock emit event implementation that records emitted events.

        Args:
            token: The client token to emit the events to.
            events: The events to emit.
        """
        emitted_events.append((token, events))

    state_manager = StateManagerMemory()
    yield EventContext(
        token="",
        state_manager=state_manager,
        enqueue_impl=mock_base_state_event_processor_obj.enqueue_many,
        emit_delta_impl=emit_delta_impl,
        emit_event_impl=emit_event_impl,
    )
    await state_manager.close()


@pytest.fixture
def mock_event_processor(
    mock_root_event_context: EventContext, mock_event_processor_obj: EventProcessor
) -> EventProcessor:
    """Create an event processor with a mock root context.

    Set the mock context as the task's current context, and set the processor's
    root context to the mock context.

    Events can be queued against the processor via `await
    mock_event_processor.enqueue(token, *events)`.

    The `state_manager` fixture is used by the `mock_root_event_context` so any
    updates will be reflected in the context's state manager, and any deltas or
    frontend events can be checked via the context's `emitted_deltas` and
    `emitted_events` attributes.

    Args:
        mock_root_event_context: The mock event context to use as the root context for the processor.
        mock_event_processor_obj: The mock event processor to use for the processor's enqueue implementation.

    Returns:
        An un-started event processor with a mock root context.
    """
    mock_event_processor_obj._set_root_context(mock_root_event_context)
    return mock_event_processor_obj


@pytest.fixture
def mock_base_state_event_processor(
    mock_root_event_context: EventContext,
    mock_base_state_event_processor_obj: BaseStateEventProcessor,
) -> BaseStateEventProcessor:
    """Create a BaseState event processor with a mock root context.

    Set the mock context as the task's current context, and set the processor's
    root context to the mock context.

    Events can be queued against the processor via `await
    mock_base_state_event_processor.enqueue(token, *events)`.

    The `state_manager` fixture is used by the `mock_root_event_context` so any
    updates will be reflected in the context's state manager, and any deltas or
    frontend events can be checked via the context's `emitted_deltas` and
    `emitted_events` attributes.

    Args:
        mock_root_event_context: The mock event context to use as the root context for the processor.
        mock_base_state_event_processor_obj: The mock BaseState event processor to use for the processor's enqueue implementation.

    Returns:
        An un-started event processor with a mock root context.
    """
    mock_base_state_event_processor_obj._set_root_context(mock_root_event_context)
    return mock_base_state_event_processor_obj


@pytest.fixture
def attached_mock_event_context(
    mock_root_event_context: EventContext, token: str
) -> Generator[EventContext, None, None]:
    """Fork the mock event context for the given token and attach it.

    Sets the forked context as the current event_context for the duration
    of the test, then resets it afterwards.

    Args:
        mock_root_event_context: The mock root event context.
        token: The client token.

    Yields:
        The forked EventContext.
    """
    with mock_root_event_context.fork(token=token) as ctx:
        yield ctx


@pytest_asyncio.fixture
async def attached_mock_base_state_event_processor(
    mock_base_state_event_processor: BaseStateEventProcessor,
) -> AsyncGenerator[BaseStateEventProcessor]:
    """Fork the mock event context for the given token, attach it, and set the processor's root context to it.

    Args:
        mock_base_state_event_processor: The mock BaseState event processor to use for the processor's enqueue implementation.

    Yields:
        The mock BaseState event processor with the attached context as its root context.
    """
    async with mock_base_state_event_processor as processor:
        yield processor


@pytest.fixture
def forked_registration_context() -> Generator[RegistrationContext, None, None]:
    """Fork the registration context and attach it.

    Sets the forked context as the current registration context for the duration
    of the test, then resets it afterwards. A state defined in the fork also
    registers its dependencies on the classes of the states it reads, which
    outlive the fork, so their dependency tracking is restored as well.

    Yields:
        The forked RegistrationContext.
    """
    context = RegistrationContext.get()
    tracking = [
        (
            state,
            {var: set(deps) for var, deps in state._var_dependencies.items()},
            set(state._potentially_dirty_states),
            set(state._always_dirty_substates),
        )
        for state in context.base_states.values()
    ]
    with context.fork() as ctx:
        yield ctx
    for state, var_dependencies, potentially_dirty, always_dirty in tracking:
        state._var_dependencies = var_dependencies
        state._potentially_dirty_states = potentially_dirty
        state._always_dirty_substates = always_dirty


@pytest.fixture
def clean_registration_context() -> Generator[RegistrationContext, None, None]:
    """Create and attach a clean registration context.

    Sets the new context as the current registration context for the duration
    of the test, then resets it afterwards.

    Yields:
        The clean RegistrationContext.
    """
    with RegistrationContext() as ctx:
        yield ctx


@pytest.fixture
def preserve_memo_registries():
    """Save and restore the global memo registry around a test.

    Yields:
        None
    """
    memos = dict(MEMOS)
    try:
        yield
    finally:
        MEMOS.clear()
        MEMOS.update(memos)


@pytest.fixture
def otel_sdk() -> Generator[
    tuple[InMemorySpanExporter, InMemoryMetricReader], None, None
]:
    """Enable the reflex_base.otel trace points and metrics against in-memory sinks.

    Yields:
        The span exporter and the metric reader.
    """
    exporter = InMemorySpanExporter()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))
    reader = InMemoryMetricReader()
    otel.enable(
        tracer_provider=tracer_provider,
        meter_provider=MeterProvider(metric_readers=[reader]),
    )
    try:
        yield exporter, reader
    finally:
        otel.disable()


@pytest.fixture
def otel_exporter(otel_sdk) -> InMemorySpanExporter:
    """The in-memory span exporter of the enabled otel_sdk.

    Args:
        otel_sdk: The enabled sinks.

    Returns:
        The span exporter.
    """
    return otel_sdk[0]


@pytest.fixture
def otel_metrics(otel_sdk) -> InMemoryMetricReader:
    """The in-memory metric reader of the enabled otel_sdk.

    Args:
        otel_sdk: The enabled sinks.

    Returns:
        The metric reader.
    """
    return otel_sdk[1]


def active_tracer() -> trace.Tracer:
    """The tracer bound by the enabled otel_sdk fixture.

    Returns:
        The tracer.
    """
    return otel._tracer


def metric_points(
    reader: InMemoryMetricReader, name: str, scope: str | None = None
) -> list:
    """Collect the data points recorded for one metric.

    Args:
        reader: The in-memory reader to collect from.
        name: The metric name.
        scope: The instrumentation scope (meter) to read it from; any when None.

    Returns:
        The data points, in recording order; none when nothing was recorded.
    """
    data = reader.get_metrics_data()
    if data is None:
        return []
    return [
        point
        for rm in data.resource_metrics
        for sm in rm.scope_metrics
        if scope is None or sm.scope.name == scope
        for metric in sm.metrics
        if metric.name == name
        for point in metric.data.data_points
    ]


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def logged_records(
    caplog: pytest.LogCaptureFixture, level: int
) -> list[tuple[str, int, str, BaseException | None]]:
    """List the captured records at or above a level, with each uuid as ``<sid>``.

    Args:
        caplog: The log capture fixture.
        level: The lowest level to list.

    Returns:
        Each record's logger, level, message and attached exception.
    """
    return [
        (
            record.name,
            record.levelno,
            _UUID.sub("<sid>", record.getMessage()),
            record.exc_info[1] if record.exc_info else None,
        )
        for record in caplog.records
        if record.levelno >= level
    ]


@pytest.fixture
def windows_text_io(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give text-mode file access the defaults of a Windows locale.

    A file opened without an explicit encoding uses ASCII, standing in for a
    locale such as cp1252 that fails on non-ASCII UTF-8 content, and a write
    without an explicit newline turns each LF into CRLF.

    Args:
        monkeypatch: Pytest monkeypatch fixture.
    """
    path_open = Path.open
    # UTF-8 mode would resolve a missing encoding to utf-8 before Path.open.
    monkeypatch.setattr(io, "text_encoding", lambda encoding, *_: encoding or "locale")

    def open_like_windows(
        self: Path,
        mode: str = "r",
        buffering: int = -1,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ):
        if "b" not in mode:
            if encoding in (None, "locale"):
                encoding = "ascii"
            if newline is None and mode != "r":
                newline = "\r\n"
        return path_open(self, mode, buffering, encoding, errors, newline)

    monkeypatch.setattr(Path, "open", open_like_windows)
