from __future__ import annotations

import asyncio
import contextlib
import contextvars
import dataclasses
import functools
import gc
import importlib
import io
import json
import logging
import multiprocessing
import os
import pickle
import re
import sys
import tempfile
import threading
import traceback
import unittest.mock
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable, Coroutine, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext as does_not_raise
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import AsyncMock, Mock

import httpx2
import pytest
import pytest_asyncio
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pytest_mock import MockerFixture
from reflex_base import constants as base_constants
from reflex_base import otel
from reflex_base.components.app_wraps import collect_subtree_app_wraps
from reflex_base.components.component import Component
from reflex_base.config import get_config
from reflex_base.constants import Templates
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import Event, EventSpec
from reflex_base.event.context import EventContext
from reflex_base.event.processor import BaseStateEventProcessor, EventProcessor
from reflex_base.event.processor.browser_calls import ClientToken, PageId, RequestId
from reflex_base.event.processor.event_processor import QueueShutDown
from reflex_base.plugins import CompileContext, CompilerHooks, PageContext, Plugin
from reflex_base.plugins.base import PostCompileContext
from reflex_base.registry import RegistrationContext
from reflex_base.session import SHARED_TOKEN_PREFIX, SessionToken, SessionTokenManager
from reflex_base.state.token import BaseStateToken
from reflex_base.style import Style
from reflex_base.utils import exceptions, format, memo_paths
from reflex_base.utils.imports import ImportVar
from reflex_base.utils.types import ASGIApp, Receive, Scope, Send
from reflex_base.vars.base import computed_var
from reflex_components_core.base.bare import Bare
from reflex_components_core.base.error_boundary import ErrorBoundary as Boundary
from reflex_components_core.base.fragment import Fragment
from reflex_components_core.core import _upload as upload_module
from reflex_components_core.core.upload import selected_files
from reflex_components_radix.themes.typography.text import Text
from reflex_otel import ReflexInstrumentor
from socketio import ASGIApp as EngineIOApp
from socketio import AsyncServer
from starlette.applications import Starlette
from starlette.datastructures import FormData, Headers, UploadFile
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, PlainTextResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from typing_extensions import Unpack

import reflex as rx
from reflex import constants
from reflex._upload import upload
from reflex.app import (
    _DEFERRED_FULL_COLLECTION_THRESHOLD,
    App,
    ComponentCallable,
    EventNamespace,
    _cors_allowed_origins,
    _decode_asgi_headers,
    _defer_full_collections,
    _DrainOversizedBodyMiddleware,
    _RootMiddleware,
    _sio_dumps,
    _sio_loads,
    _SocketSession,
    default_overlay_component,
    ping,
)
from reflex.compiler import compiler
from reflex.compiler.compiler import (
    _compile_app,
    _compile_contexts,
    _memoize_stateful_app_wraps,
    _read_stateful_pages_marker,
    _resolve_app_wrap_components,
)
from reflex.compiler.plugins import default_page_plugins
from reflex.environment import environment
from reflex.istate.data import HeaderData, RouterData, URLData
from reflex.istate.manager.disk import StateManagerDisk
from reflex.istate.manager.memory import StateManagerMemory
from reflex.istate.manager.redis import StateManagerRedis
from reflex.istate.shared import UPDATE_OTHER_CLIENT_TASKS
from reflex.istate.storage import Cookie, LocalStorage, SessionStorage
from reflex.middleware.middleware import Middleware
from reflex.model import Model
from reflex.session_middleware import SessionMiddleware
from reflex.state import (
    BaseState,
    OnLoadInternalState,
    State,
    StateUpdate,
    reload_state_module,
)
from reflex.utils import build
from reflex.utils import exec as exec_utils
from reflex.utils.token_manager import (
    LocalTokenManager,
    RedisTokenManager,
    SocketRecord,
)
from tests.units.exception_handler_helpers import logged
from tests.units.field_errors import backend_var_error
from tests.units.reflex_base.event.processor.test_browser_calls import PAGE_REPLACED
from tests.units.token_manager_helpers import managed_tokens

from .conftest import active_tracer, chdir, metric_points
from .mock_redis import mock_redis
from .states import GenState
from .states.upload import (
    ChildFileUploadState,
    ChunkUploadState,
    FileUploadState,
    GrandChildFileUploadState,
)

if TYPE_CHECKING:
    from multiprocessing.connection import Connection

    from tests.units.exception_handler_helpers import TypeCheckingOnlyError


class EmptyState(BaseState):
    """An empty state."""


def test_app_reuses_preloaded_config_with_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clean_config_modules: None
):
    """Creating an app does not re-execute a config that registered state.

    Args:
        tmp_path: The pytest temporary project directory.
        monkeypatch: The pytest monkeypatch fixture.
        clean_config_modules: Cleanup for the rxconfig module the load leaves behind.
    """
    (tmp_path / base_constants.Config.FILE).write_text(
        "import reflex as rx\n\n"
        "class ConfigState(rx.State):\n"
        "    value: str = ''\n\n"
        "class ConfigClass:\n"
        "    pass\n\n"
        "config = rx.Config(app_name='config_state_app')\n"
    )
    monkeypatch.chdir(tmp_path)
    config_module_name = base_constants.Config.MODULE
    monkeypatch.delitem(sys.modules, config_module_name, raising=False)

    with RegistrationContext():
        config = get_config()
        state = sys.modules[config_module_name].ConfigState
        instance = sys.modules[config_module_name].ConfigClass()

        App(enable_state=False)

        assert get_config() is config
        assert sys.modules[config_module_name].ConfigState is state
        assert type(pickle.loads(pickle.dumps(instance))) is type(instance)


def test_app_reuses_config_module_imported_by_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clean_config_modules: None
):
    """An app module that imports rxconfig before creating the App keeps its classes.

    Args:
        tmp_path: The pytest temporary project directory.
        monkeypatch: The pytest monkeypatch fixture.
        clean_config_modules: Cleanup for the rxconfig module the app imports.
    """
    (tmp_path / base_constants.Config.FILE).write_text(
        "import reflex as rx\n\n"
        "class DirectConfigState(rx.State):\n"
        "    value: str = ''\n\n"
        "config = rx.Config(app_name='direct_config_app')\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    config_module_name = base_constants.Config.MODULE
    monkeypatch.delitem(sys.modules, config_module_name, raising=False)

    with RegistrationContext():
        rxconfig = importlib.import_module(config_module_name)

        App(_state=rxconfig.DirectConfigState)

        assert sys.modules[config_module_name] is rxconfig
        assert get_config() is rxconfig.config


@pytest.fixture
def index_page() -> ComponentCallable:
    """An index page.

    Returns:
        The index page.
    """

    def index():
        return rx.box("Index")

    return index


@pytest.fixture
def about_page() -> ComponentCallable:
    """An about page.

    Returns:
        The about page.
    """

    def about():
        return rx.box("About")

    return about


class ATestState(BaseState):
    """A simple state for testing."""

    var: int


@pytest.fixture
def test_state() -> type[BaseState]:
    """A default state.

    Returns:
        A default state.
    """
    return ATestState


@pytest.fixture
def redundant_test_state() -> type[BaseState]:
    """A default state.

    Returns:
        A default state.
    """

    class RedundantTestState(BaseState):
        var: int

    return RedundantTestState


@pytest.fixture(scope="session")
def test_model() -> type[Model]:
    """A default model.

    Returns:
        A default model.
    """

    class TestModel(Model, table=True):
        pass

    return TestModel


def test_app_warns_about_a_deprecated_duration_name_at_startup(
    monkeypatch: pytest.MonkeyPatch,
):
    """The auto-reload cooldown is only consulted on a frontend error.

    Reading it while the app is set up surfaces the deprecation when the app
    starts, where a developer will actually see it.

    Args:
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_AUTO_RELOAD_COOLDOWN", raising=False)
    monkeypatch.setenv("REFLEX_AUTO_RELOAD_COOLDOWN_TIME_MS", "5000")
    monkeypatch.setattr("reflex_base.environment._WARNED_SUPERSEDED", set())

    with unittest.mock.patch("reflex_base.utils.console.deprecate") as deprecate:
        App(_state=EmptyState)

    feature_names = [call.kwargs["feature_name"] for call in deprecate.call_args_list]
    assert "REFLEX_AUTO_RELOAD_COOLDOWN_TIME_MS" in feature_names


def test_default_app(app: App):
    """Test creating an app with no args.

    Args:
        app: The app to test.
    """
    assert app._middlewares == []
    assert app.style == Style()
    assert app.admin_dash is None


def test_scroll_restoration_is_keyword_only():
    """scroll_restoration keeps the positions of App's older positional fields."""
    field = next(f for f in dataclasses.fields(App) if f.name == "scroll_restoration")
    assert field.kw_only is True


def test_multiple_states_error(
    monkeypatch: pytest.MonkeyPatch,
    test_state: BaseState,
    redundant_test_state: BaseState,
):
    """Test that an error is thrown when multiple classes subclass rx.BaseState.

    Args:
        monkeypatch: Pytest monkeypatch object.
        test_state: A test state subclassing rx.BaseState.
        redundant_test_state: Another test state subclassing rx.BaseState.
    """
    monkeypatch.delenv(constants.PYTEST_CURRENT_TEST)
    with pytest.raises(ValueError):
        App()


def test_add_page_default_route(
    app: App, index_page: ComponentCallable, about_page: ComponentCallable
):
    """Test adding a page to an app.

    Args:
        app: The app to test.
        index_page: The index page.
        about_page: The about page.
    """
    assert app._pages == {}
    assert app._unevaluated_pages == {}
    app.add_page(index_page)
    app._compile_page("index")
    assert app._pages.keys() == {"index"}
    app.add_page(about_page)
    app._compile_page("about")
    assert app._pages.keys() == {"index", "about"}


def test_page_routes(app: App, index_page: ComponentCallable):
    """Test that _page_routes lists registered routes without duplicates.

    Args:
        app: The app to test.
        index_page: The index page.
    """
    app.add_page(index_page)
    app.add_page(index_page, route="articles")
    app._compile_page("index")
    assert app._page_routes == ["index", "articles"]


def test_prepare_404_page_preserves_dynamic_metadata():
    """404 fallback defaults should not evaluate explicitly supplied Vars."""

    class PageState(rx.State):
        title: str = "Dynamic title"
        description: str = "Dynamic description"

    app = App()
    prepared = app._prepare_page(
        route=constants.Page404.SLUG,
        title=PageState.title,
        description=PageState.description,
    )

    assert prepared.page.title is PageState.title
    assert prepared.page.description is PageState.description


def test_prepare_404_page_empty_string_metadata_uses_defaults():
    """Empty-string 404 metadata keeps falling back to the defaults."""
    app = App()
    prepared = app._prepare_page(
        route=constants.Page404.SLUG,
        title="",
        description="",
    )

    assert prepared.page.title == constants.Page404.TITLE
    assert prepared.page.description == constants.Page404.DESCRIPTION


def test_default_404_page_has_no_source_module():
    """The framework's default 404 page belongs to no user module.

    Otherwise its module comes from the call stack of whatever process
    compiles the app, which differs between processes.
    """
    prepared = App()._prepare_page(route=constants.Page404.SLUG)
    assert prepared.page._source_module is None


class BackendMetaState(BaseState):
    """A state with a backend var, for page metadata misuse tests."""

    _meta: str = "x"


@pytest.mark.parametrize("key", ["title", "description", "image"])
def test_add_page_backend_var_meta_raises_format_error(
    app: App, index_page: ComponentCallable, key: str
):
    """A backend var passed as page metadata raises when the page is added.

    Args:
        app: The app to test.
        index_page: The index page.
        key: The page metadata argument given the backend var.
    """
    with pytest.raises(
        exceptions.BackendVarFormatError,
        match=r"Backend var 'BackendMetaState\._meta' exists only",
    ):
        app.add_page(index_page, route="/meta", **{key: BackendMetaState._meta})  # pyright: ignore[reportArgumentType]


def test_add_page_backend_var_meta_content_raises_format_error(
    app: App, index_page: ComponentCallable
):
    """A backend var in a meta tag's content raises when the page is compiled.

    Args:
        app: The app to test.
        index_page: The index page.
    """
    app.add_page(
        index_page,
        route="/meta",
        meta=[{"name": "x", "content": BackendMetaState._meta}],
    )
    with pytest.raises(exceptions.BackendVarFormatError) as exc_info:
        app._compile_page("meta")
    assert str(exc_info.value) == backend_var_error("BackendMetaState._meta")


@pytest.mark.parametrize("as_list", [False, True])
def test_add_page_backend_var_on_load_raises_format_error(
    app: App, index_page: ComponentCallable, as_list: bool
):
    """A backend var passed as on_load raises when the page is added.

    Args:
        app: The app to test.
        index_page: The index page.
        as_list: Whether on_load is given as a list.
    """
    on_load = [BackendMetaState._meta] if as_list else BackendMetaState._meta
    with pytest.raises(exceptions.BackendVarFormatError) as exc_info:
        app.add_page(index_page, route="/meta", on_load=on_load)  # pyright: ignore[reportArgumentType]
    assert str(exc_info.value) == backend_var_error("BackendMetaState._meta")


def test_add_page_set_route(app: App, index_page: ComponentCallable):
    """Test adding a page to an app.

    Args:
        app: The app to test.
        index_page: The index page.
    """
    route = "/test"
    assert app._unevaluated_pages == {}
    app.add_page(index_page, route=route)
    app._compile_page("test")
    assert app._pages.keys() == {"test"}


def test_add_page_set_route_dynamic(index_page: ComponentCallable):
    """Test adding a page with dynamic route variable to an app.

    Args:
        index_page: The index page.
    """
    app = App(_state=EmptyState)
    assert app._state is not None
    route = "/test/[dynamic]"
    assert app._unevaluated_pages == {}
    app.add_page(index_page, route=route)
    app._compile_page("test/[dynamic]")
    assert app._pages.keys() == {"test/[dynamic]"}
    assert "dynamic" in app._state.computed_vars
    assert app._state.computed_vars["dynamic"]._deps(objclass=EmptyState) == {
        EmptyState.get_full_name(): {"rx_router_page"},
    }
    assert "rx_router_page" in app._state()._var_dependencies


def test_add_page_set_route_nested(app: App, index_page: ComponentCallable):
    """Test adding a page to an app.

    Args:
        app: The app to test.
        index_page: The index page.
    """
    route = "test/nested"
    assert app._unevaluated_pages == {}
    app.add_page(index_page, route=route)
    assert app._unevaluated_pages.keys() == {route}


@pytest.mark.parametrize(
    ("first", "second", "reason"),
    [
        ("Foo", "foo", "routes are matched case-insensitively"),
        ("Docs/start", "docs/Start", "routes are matched case-insensitively"),
        ("users/[id]/Edit", "users/[id]/edit", "routes are matched case-insensitively"),
        (
            "Item/[id]",
            "item/[slug]",
            "dynamic segment names must match (`[id]` != `[slug]`)",
        ),
        (
            "item/[id]",
            "item/[[slug]]",
            "dynamic segment names must match (`[id]` != `[[slug]]`)",
        ),
        (
            "posts/__SINGLE_SEGMENT__",
            "posts/[id]",
            "dynamic segment names must match (`__SINGLE_SEGMENT__` != `[id]`)",
        ),
    ],
)
def test_compile_rejects_route_conflicts(index_page, about_page, first, second, reason):
    """Reject conflicting routes before evaluating either page.

    Args:
        index_page: The first page.
        about_page: The second page.
        first: Initial route.
        second: Conflicting route.
        reason: Expected conflict explanation.
    """
    app = App(_state=EmptyState)
    app.add_page(index_page, route=first)
    app.add_page(about_page, route=second)
    expected = f"Route `{second}` conflicts with route `{first}`; {reason}."
    with pytest.raises(exceptions.RouteValueError, match=f"^{re.escape(expected)}$"):
        app._compile(dry_run=True)
    assert app._evaluated_pages == set()


def test_add_page_on_load_tuple(app: App, index_page: ComponentCallable):
    """A tuple of on_load events registers each event, like a list of them.

    Args:
        app: The app to test.
        index_page: The index page.
    """
    events = (rx.console_log("a"), rx.console_log("b"))
    app.add_page(index_page, route="test", on_load=events)
    assert app._load_events["test"] == list(events)


def test_apply_decorated_pages_uses_app_context(
    forked_registration_context: RegistrationContext,
    app: App,
    index_page: ComponentCallable,
):
    """_apply_decorated_pages reads the App's captured registration context.

    The compiler calls it outside a request, where the ambient context may
    differ from the one the App was created in; pages registered on the App's
    own context must still be applied.

    Args:
        forked_registration_context: The forked registration context.
        app: The app to test.
        index_page: The index page.
    """
    assert app._registration_context is forked_registration_context
    forked_registration_context.decorated_pages.append((
        index_page,
        {"route": "decorated"},
    ))
    with RegistrationContext():
        app._apply_decorated_pages()
    assert "decorated" in app._unevaluated_pages


def test_add_page_invalid_api_route(app: App, index_page: ComponentCallable):
    """Test adding a page with an invalid route to an app.

    Args:
        app: The app to test.
        index_page: The index page.
    """
    app.add_page(index_page, route="api")
    app.add_page(index_page, route="/api")
    app.add_page(index_page, route="/api/")
    app.add_page(index_page, route="api/foo")
    app.add_page(index_page, route="/api/foo")
    # These should be fine
    app.add_page(index_page, route="api2")
    app.add_page(index_page, route="/foo/api")


def page1():
    return rx.fragment()


def page2():
    return rx.fragment()


def index():
    return rx.fragment()


@pytest.mark.parametrize(
    ("first_page", "second_page", "route"),
    [
        (index, index, None),
        (page1, page1, None),
    ],
)
def test_add_the_same_page(
    caplog: pytest.LogCaptureFixture, app: App, first_page, second_page, route
):
    app.add_page(first_page, route=route)
    app.add_page(second_page, route="/" + route.strip("/") if route else None)
    warnings = [
        r
        for r in caplog.records
        if r.name == "reflex.app" and r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1


@pytest.mark.parametrize(
    ("first_page", "second_page", "route"),
    [
        (lambda: rx.fragment(), lambda: rx.fragment(rx.text("second")), "/"),
        (rx.fragment(rx.text("first")), rx.fragment(rx.text("second")), "/page1"),
        (
            lambda: rx.fragment(rx.text("first")),
            rx.fragment(rx.text("second")),
            "page3",
        ),
        (page1, page2, "page1"),
    ],
)
def test_add_duplicate_page_route_error(app: App, first_page, second_page, route):
    app.add_page(first_page, route=route)
    with pytest.raises(ValueError):
        app.add_page(second_page, route="/" + route.strip("/") if route else None)


def test_api_transformer_lifespans_run(mocker: MockerFixture):
    """Send ASGI lifespan events through the api_transformer apps.

    The outermost app and each app a Starlette transformer mounts get them, after
    the Reflex lifespan tasks start; apps mounted on a transformer by the user
    do not.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
    """
    fastapi = pytest.importorskip("fastapi")
    events: list[str] = []

    def recording_lifespan(name: str, state: dict[str, str] | None = None) -> Any:
        @contextlib.asynccontextmanager
        async def lifespan(app: Any):
            events.append(f"{name} start")
            yield state
            events.append(f"{name} stop")

        return lifespan

    async def read_state(request: Request) -> JSONResponse:  # noqa: RUF029
        return JSONResponse({"db": request.state.db, "own_app": request.app is outer})

    def record_scope_types(asgi_app: ASGIApp) -> ASGIApp:
        async def recorder(scope: Scope, receive: Receive, send: Send) -> None:
            events.append(f"callable {scope['type']}")
            await asgi_app(scope, receive, send)

        return recorder

    inner = fastapi.FastAPI(lifespan=recording_lifespan("inner"))
    inner.mount("/sub", Starlette(lifespan=recording_lifespan("mounted")))
    outer = Starlette(lifespan=recording_lifespan("outer", {"db": "conn"}))
    outer.add_route("/db", read_state)
    app = App(api_transformer=[inner, record_scope_types, outer])
    app.register_lifespan_task(recording_lifespan("reflex"))
    mocker.patch.object(app, "_compile")

    with TestClient(app()) as client:
        assert events == [
            "reflex start",
            "callable lifespan",
            "inner start",
            "outer start",
        ]
        assert client.get("/db").json() == {"db": "conn", "own_app": True}
        assert client.get("/ping").text == '"pong"'
    assert events[4:] == ["callable http", "outer stop", "inner stop", "reflex stop"]


def test_api_transformer_named_routes_resolve(mocker: MockerFixture):
    """Resolve the named routes of a Starlette api_transformer through the served app.

    Admin UIs mounted this way, such as starlette-admin, build every link with url_for.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
    """

    async def index(request: Request) -> PlainTextResponse:  # noqa: RUF029
        return PlainTextResponse(str(request.url_for("admin:index")))

    transformer = Starlette(
        routes=[Mount("/admin", routes=[Route("/", index, name="index")], name="admin")]
    )
    app = App(api_transformer=transformer)
    mocker.patch.object(app, "_compile")

    with TestClient(app()) as client:
        assert client.get("/admin/").text == "http://testserver/admin/"


def test_api_transformer_unhashable_router_lifespan(mocker: MockerFixture):
    """An unhashable router hook must still run on startup and shutdown.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
    """
    fastapi = pytest.importorskip("fastapi")
    events = []

    @dataclasses.dataclass
    class Hook:
        @contextlib.asynccontextmanager
        async def __call__(self, app):
            events.append("startup")
            yield
            events.append("shutdown")

    api = fastapi.FastAPI()
    api.include_router(fastapi.APIRouter(lifespan=Hook()))
    app = App(api_transformer=api)
    mocker.patch.object(app, "_compile")

    with TestClient(app()):
        assert events == ["startup"]
    assert events == ["startup", "shutdown"]


@pytest.mark.parametrize("also_registered", [False, True])
def test_api_transformer_lifespan_also_registered_warns(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture, also_registered: bool
):
    """Warn when a transformer's lifespan is also registered as a lifespan task.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
        caplog: The log capture fixture.
        also_registered: Whether the lifespan is also registered as a task.
    """
    fastapi = pytest.importorskip("fastapi")

    @contextlib.asynccontextmanager
    async def lifespan(app: Any):
        yield

    app = App(api_transformer=fastapi.FastAPI(lifespan=lifespan))
    if also_registered:
        app.register_lifespan_task(lifespan)
    mocker.patch.object(app, "_compile")

    with caplog.at_level(logging.WARNING, logger="reflex.app"):
        app()
    assert ("runs twice" in caplog.text) is also_registered


@pytest.mark.parametrize(
    ("inner_kind", "with_outer"),
    [("fastapi", False), ("starlette", True), ("empty", False)],
    ids=["fastapi-then-middleware", "middleware-between-apps", "default-lifespan"],
)
def test_api_transformer_lifespan_warning_names_wrapped_transformer(
    mocker: MockerFixture,
    caplog: pytest.LogCaptureFixture,
    inner_kind: str,
    with_outer: bool,
):
    """Identify the custom lifespan behind middleware that raises on startup.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
        caplog: The log capture fixture.
        inner_kind: Wrapped app and lifespan configuration.
        with_outer: Whether another Starlette app mounts the wrapper.
    """
    events: list[str] = []

    @contextlib.asynccontextmanager
    async def inner_lifespan(app: Starlette):
        """Record whether the wrapped startup hook is reached."""
        events.append("inner startup")
        yield

    @contextlib.asynccontextmanager
    async def outer_lifespan(app: Starlette):
        """Record startup of a transformer with a separate lifespan target."""
        events.append("outer startup")
        yield

    wrappers: list[ASGIApp] = []

    def wrap(app: ASGIApp) -> ASGIApp:
        """Wrap an app with middleware that assumes every scope has a path.

        Args:
            app: The ASGI app to wrap.

        Returns:
            The middleware wrapping the app.
        """

        async def middleware(scope: Scope, receive: Receive, send: Send) -> None:
            """Read the HTTP path before calling the wrapped app."""
            _ = scope["path"]
            await app(scope, receive, send)

        wrappers.append(middleware)
        return middleware

    if inner_kind == "fastapi":
        inner = pytest.importorskip("fastapi").FastAPI(lifespan=inner_lifespan)
    else:
        inner = Starlette(lifespan=None if inner_kind == "empty" else inner_lifespan)
    app = App(
        api_transformer=[inner, wrap, Starlette(lifespan=outer_lifespan)]
        if with_outer
        else [inner, wrap]
    )
    mocker.patch.object(app, "_compile")

    with TestClient(app()):
        assert events == (["outer startup"] if with_outer else [])

    (wrapper,) = wrappers
    affected = (
        f" The lifespan of api_transformer {inner!r} ({inner_lifespan!r}) "
        "may have been skipped."
        if inner_kind != "empty"
        else ""
    )
    records = [
        record
        for record in caplog.records
        if record.name == "reflex.app_mixins.lifespan"
    ]
    assert [(record.levelno, record.getMessage()) for record in records] == [
        (
            logging.WARNING,
            (
                f"ASGI app {wrapper!r} raised during lifespan startup. "
                "Continuing without its lifespan. If this is HTTP middleware, "
                "pass non-HTTP scopes through "
                f"(check scope['type'] before reading scope['path']).{affected}"
            ),
        )
    ]
    exc_info = records[0].exc_info
    assert exc_info is not None
    error = exc_info[1]
    assert isinstance(error, KeyError)
    assert error.args == ("path",)


def test_api_transformer_lifespan_startup_failure_stops_the_app(
    mocker: MockerFixture,
):
    """A transformer failing to start fails the server's startup.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
    """
    stopped: list[str] = []

    @contextlib.asynccontextmanager
    async def reflex_task():
        try:
            yield
        finally:
            stopped.append("reflex")

    @contextlib.asynccontextmanager
    async def failing_lifespan(app: Starlette):
        msg = "boom"
        raise ValueError(msg)
        yield

    app = App(api_transformer=Starlette(lifespan=failing_lifespan))
    app.register_lifespan_task(reflex_task)
    mocker.patch.object(app, "_compile")

    with pytest.raises(RuntimeError, match="boom"), TestClient(app()):
        pass
    assert stopped == ["reflex"]


def test_api_transformer_lifespan_shutdown_failure_is_reported(
    mocker: MockerFixture,
):
    """A transformer failing to stop fails the server's shutdown after Reflex stops.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
    """
    stopped: list[str] = []

    @contextlib.asynccontextmanager
    async def reflex_task():
        try:
            yield
        finally:
            stopped.append("reflex")

    @contextlib.asynccontextmanager
    async def failing_lifespan(app: Starlette):
        yield
        msg = "boom"
        raise ValueError(msg)

    app = App(api_transformer=Starlette(lifespan=failing_lifespan))
    app.register_lifespan_task(reflex_task)
    mocker.patch.object(app, "_compile")

    status_codes: list[int] = []
    with pytest.raises(RuntimeError, match="boom"), TestClient(app()) as client:
        status_codes.append(client.get("/ping").status_code)
    assert status_codes == [200]
    assert stopped == ["reflex"]


@pytest.mark.parametrize("callable_last", [False, True])
def test_api_transformer_routes_get_cors_headers(
    mocker: MockerFixture, callable_last: bool
):
    """Routes of the outermost transformer answer with CORS headers exactly once.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
        callable_last: Whether the outermost transformer is a callable.
    """

    def add_route(asgi_app: ASGIApp) -> ASGIApp:
        async def router(scope: Scope, receive: Receive, send: Send) -> None:
            if scope["type"] == "http" and scope["path"] == "/extra":
                await JSONResponse("extra")(scope, receive, send)
            else:
                await asgi_app(scope, receive, send)

        return router

    starlette_app = Starlette()
    starlette_app.add_route("/extra", lambda _: JSONResponse("extra"))
    app = App(api_transformer=add_route if callable_last else starlette_app)
    mocker.patch.object(app, "_compile")

    with TestClient(app()) as client:
        for path in ("/extra", "/ping"):
            response = client.get(path, headers={"Origin": "http://example.com"})
            assert response.status_code == 200
            assert response.headers.get_list("access-control-allow-origin") == [
                "http://example.com"
            ]
            # Each CORS layer appends to Vary, so one value means one layer.
            assert response.headers.get_list("vary") == ["Origin"]


@pytest.mark.parametrize("transformer", [None, "starlette", "callable"])
def test_unhandled_route_error_gets_cors_headers(
    mocker: MockerFixture, transformer: str | None
):
    """A 500 from an unhandled route error answers with CORS headers exactly once.

    Args:
        mocker: The mock fixture for skipping frontend compilation.
        transformer: The kind of api_transformer to use, if any.
    """

    async def boom(request: Request) -> JSONResponse:  # noqa: RUF029
        msg = "boom"
        raise ValueError(msg)

    starlette_app = Starlette()
    api_transformers = {
        None: None,
        "starlette": starlette_app,
        "callable": lambda asgi_app: asgi_app,
    }
    app = App(api_transformer=api_transformers[transformer])
    assert app._api is not None
    # The route sits on the outermost Starlette app.
    router = starlette_app if transformer == "starlette" else app._api
    router.add_route("/boom", boom)
    mocker.patch.object(app, "_compile")

    with TestClient(app(), raise_server_exceptions=False) as client:
        response = client.get("/boom", headers={"Origin": "http://example.com"})
    assert response.status_code == 500
    assert response.headers.get_list("access-control-allow-origin") == [
        "http://example.com"
    ]
    assert response.headers.get_list("vary") == ["Origin"]


@pytest.mark.asyncio
async def test_initialize_with_state(test_state: type[ATestState], token: str):
    """Test setting the state of an app.

    Args:
        test_state: The default state.
        token: a Token.
    """
    app = App(_state=test_state)
    assert app._state == test_state

    # Get a state for a given token.
    state = await app.state_manager.get_state(
        BaseStateToken(ident=token, cls=test_state)
    )
    assert isinstance(state, test_state)
    assert state.var == 0

    await app.state_manager.close()


@pytest.mark.asyncio
async def test_set_and_get_state(test_state: type[ATestState]):
    """Test setting and getting the state of an app with different tokens.

    Args:
        test_state: The default state.
    """
    app = App(_state=test_state)

    # Create two tokens.
    token1 = BaseStateToken(ident=str(uuid.uuid4()), cls=test_state)
    token2 = BaseStateToken(ident=str(uuid.uuid4()), cls=test_state)

    # Get the default state for each token.
    state1 = await app.state_manager.get_state(token1)
    state2 = await app.state_manager.get_state(token2)
    assert isinstance(state1, test_state)
    assert isinstance(state2, test_state)
    assert state1.var == 0
    assert state2.var == 0

    # Set the vars to different values.
    state1.var = 1
    state2.var = 2
    await app.state_manager.set_state(token1, state1)
    await app.state_manager.set_state(token2, state2)

    # Get the states again and check the values.
    state1 = await app.state_manager.get_state(token1)
    state2 = await app.state_manager.get_state(token2)
    assert isinstance(state1, test_state)
    assert isinstance(state2, test_state)
    assert state1.var == 1
    assert state2.var == 2

    await app.state_manager.close()


@pytest.mark.asyncio
async def test_dynamic_var_event(
    test_state: type[ATestState],
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, dict[str, dict[str, Any]]]],
    token: str,
    clean_registration_context: RegistrationContext,
):
    """Test that the default handler of a dynamic generated var
    works as expected.

    Args:
        test_state: State Fixture.
        mock_base_state_event_processor: BaseStateEventProcessor Fixture.
        emitted_deltas: List to store emitted deltas.
        token: a Token.
        clean_registration_context: The registration context fixture, which is cleared before each test.
    """
    clean_registration_context.register_base_state(test_state)
    state = test_state()  # pyright: ignore [reportCallIssue]
    state.add_var("int_val", int, 0)

    def set_int_val(self, value: int):
        self.int_val = value

    state._add_event_handler("set_int_val", set_int_val)
    async with mock_base_state_event_processor as processor:
        await processor.enqueue(
            token,
            Event(
                name=f"{test_state.get_name()}.set_int_val",
                payload={"value": 50},
            ),
        )
    assert emitted_deltas == [
        (token, {test_state.get_name(): {"int_val" + FIELD_MARKER: 50}})
    ]


@pytest.fixture
def list_mutation_state():
    """Create a state with list mutation features.

    Returns:
        A state with list mutation features.
    """

    class ListMutationTestState(BaseState):
        """A state for testing ReflexList mutation."""

        # plain list
        plain_friends = ["Tommy"]

        def make_friend(self):
            """Add a friend to the list."""
            self.plain_friends.append("another-fd")

        def change_first_friend(self):
            """Change the first friend in the list."""
            self.plain_friends[0] = "Jenny"

        def unfriend_all_friends(self):
            """Unfriend all friends in the list."""
            self.plain_friends.clear()

        def unfriend_first_friend(self):
            """Unfriend the first friend in the list."""
            del self.plain_friends[0]

        def remove_last_friend(self):
            """Remove the last friend in the list."""
            self.plain_friends.pop()

        def make_friends_with_colleagues(self):
            """Add list of friends to the list."""
            colleagues = ["Peter", "Jimmy"]
            self.plain_friends.extend(colleagues)

        def remove_tommy(self):
            """Remove Tommy from the list."""
            self.plain_friends.remove("Tommy")

        # list in dict
        friends_in_dict = {"Tommy": ["Jenny"]}

        def remove_jenny_from_tommy(self):
            """Remove Jenny from Tommy's friends list."""
            self.friends_in_dict["Tommy"].remove("Jenny")

        def add_jimmy_to_tommy_friends(self):
            """Add Jimmy to Tommy's friends list."""
            self.friends_in_dict["Tommy"].append("Jimmy")

        def tommy_has_no_fds(self):
            """Clear Tommy's friends list."""
            self.friends_in_dict["Tommy"].clear()

        # nested list
        friends_in_nested_list = [["Tommy"], ["Jenny"]]

        def remove_first_group(self):
            """Remove the first group of friends from the nested list."""
            self.friends_in_nested_list.pop(0)

        def remove_first_person_from_first_group(self):
            """Remove the first person from the first group of friends in the nested list."""
            self.friends_in_nested_list[0].pop(0)

        def add_jimmy_to_second_group(self):
            """Add Jimmy to the second group of friends in the nested list."""
            self.friends_in_nested_list[1].append("Jimmy")

    return ListMutationTestState()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event_tuples",
    [
        pytest.param(
            [
                (
                    "make_friend",
                    {"plain_friends" + FIELD_MARKER: ["Tommy", "another-fd"]},
                ),
                (
                    "change_first_friend",
                    {"plain_friends" + FIELD_MARKER: ["Jenny", "another-fd"]},
                ),
            ],
            id="append then __setitem__",
        ),
        pytest.param(
            [
                (
                    "unfriend_first_friend",
                    {"plain_friends" + FIELD_MARKER: []},
                ),
                (
                    "make_friend",
                    {"plain_friends" + FIELD_MARKER: ["another-fd"]},
                ),
            ],
            id="delitem then append",
        ),
        pytest.param(
            [
                (
                    "make_friends_with_colleagues",
                    {"plain_friends" + FIELD_MARKER: ["Tommy", "Peter", "Jimmy"]},
                ),
                (
                    "remove_tommy",
                    {"plain_friends" + FIELD_MARKER: ["Peter", "Jimmy"]},
                ),
                (
                    "remove_last_friend",
                    {"plain_friends" + FIELD_MARKER: ["Peter"]},
                ),
                (
                    "unfriend_all_friends",
                    {"plain_friends" + FIELD_MARKER: []},
                ),
            ],
            id="extend, remove, pop, clear",
        ),
        pytest.param(
            [
                (
                    "add_jimmy_to_second_group",
                    {
                        "friends_in_nested_list" + FIELD_MARKER: [
                            ["Tommy"],
                            ["Jenny", "Jimmy"],
                        ]
                    },
                ),
                (
                    "remove_first_person_from_first_group",
                    {"friends_in_nested_list" + FIELD_MARKER: [[], ["Jenny", "Jimmy"]]},
                ),
                (
                    "remove_first_group",
                    {"friends_in_nested_list" + FIELD_MARKER: [["Jenny", "Jimmy"]]},
                ),
            ],
            id="nested list",
        ),
        pytest.param(
            [
                (
                    "add_jimmy_to_tommy_friends",
                    {"friends_in_dict" + FIELD_MARKER: {"Tommy": ["Jenny", "Jimmy"]}},
                ),
                (
                    "remove_jenny_from_tommy",
                    {"friends_in_dict" + FIELD_MARKER: {"Tommy": ["Jimmy"]}},
                ),
                (
                    "tommy_has_no_fds",
                    {"friends_in_dict" + FIELD_MARKER: {"Tommy": []}},
                ),
            ],
            id="list in dict",
        ),
    ],
)
async def test_list_mutation_detection__plain_list(
    event_tuples: list[tuple[str, list[str]]],
    list_mutation_state: State,
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, dict[str, dict[str, Any]]]],
):
    """Test list mutation detection
    when reassignment is not explicitly included in the logic.

    Args:
        event_tuples: From parametrization.
        list_mutation_state: A state with list mutation features.
        token: a Token.
        mock_base_state_event_processor: BaseStateEventProcessor Fixture.
        emitted_deltas: List to store emitted deltas.
    """
    for event_name, expected_delta in event_tuples:
        async with mock_base_state_event_processor as processor:
            await processor.enqueue(
                token,
                Event(
                    name=f"{list_mutation_state.get_name()}.{event_name}",
                    payload={},
                ),
            )
        # prefix keys in expected_delta with the state name
        expected_delta = {list_mutation_state.get_name(): expected_delta}
        assert emitted_deltas == [(token, expected_delta)]
        emitted_deltas.clear()  # Clear emitted deltas for the next iteration


@pytest.fixture
def dict_mutation_state():
    """Create a state with dict mutation features.

    Returns:
        A state with dict mutation features.
    """

    class DictMutationTestState(BaseState):
        """A state for testing ReflexDict mutation."""

        # plain dict
        details = {"name": "Tommy"}

        def add_age(self):
            """Add an age to the dict."""
            self.details.update({"age": 20})  # pyright: ignore [reportCallIssue, reportArgumentType]

        def change_name(self):
            """Change the name in the dict."""
            self.details["name"] = "Jenny"

        def remove_last_detail(self):
            """Remove the last item in the dict."""
            self.details.popitem()

        def clear_details(self):
            """Clear the dict."""
            self.details.clear()

        def remove_name(self):
            """Remove the name from the dict."""
            del self.details["name"]

        def pop_out_age(self):
            """Pop out the age from the dict."""
            self.details.pop("age")

        # dict in list
        address = [{"home": "home address"}, {"work": "work address"}]

        def remove_home_address(self):
            """Remove the home address from dict in the list."""
            self.address[0].pop("home")

        def add_street_to_home_address(self):
            """Set street key in the dict in the list."""
            self.address[0]["street"] = "street address"

        # nested dict
        friend_in_nested_dict = {"name": "Nikhil", "friend": {"name": "Alek"}}

        def change_friend_name(self):
            """Change the friend's name in the nested dict."""
            self.friend_in_nested_dict["friend"]["name"] = "Tommy"

        def remove_friend(self):
            """Remove the friend from the nested dict."""
            self.friend_in_nested_dict.pop("friend")

        def add_friend_age(self):
            """Add an age to the friend in the nested dict."""
            self.friend_in_nested_dict["friend"]["age"] = 30

    return DictMutationTestState()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "event_tuples",
    [
        pytest.param(
            [
                (
                    "add_age",
                    {"details" + FIELD_MARKER: {"name": "Tommy", "age": 20}},
                ),
                (
                    "change_name",
                    {"details" + FIELD_MARKER: {"name": "Jenny", "age": 20}},
                ),
                (
                    "remove_last_detail",
                    {"details" + FIELD_MARKER: {"name": "Jenny"}},
                ),
            ],
            id="update then __setitem__",
        ),
        pytest.param(
            [
                (
                    "clear_details",
                    {"details" + FIELD_MARKER: {}},
                ),
                (
                    "add_age",
                    {"details" + FIELD_MARKER: {"age": 20}},
                ),
            ],
            id="delitem then update",
        ),
        pytest.param(
            [
                (
                    "add_age",
                    {"details" + FIELD_MARKER: {"name": "Tommy", "age": 20}},
                ),
                (
                    "remove_name",
                    {"details" + FIELD_MARKER: {"age": 20}},
                ),
                (
                    "pop_out_age",
                    {"details" + FIELD_MARKER: {}},
                ),
            ],
            id="add, remove, pop",
        ),
        pytest.param(
            [
                (
                    "remove_home_address",
                    {"address" + FIELD_MARKER: [{}, {"work": "work address"}]},
                ),
                (
                    "add_street_to_home_address",
                    {
                        "address" + FIELD_MARKER: [
                            {"street": "street address"},
                            {"work": "work address"},
                        ]
                    },
                ),
            ],
            id="dict in list",
        ),
        pytest.param(
            [
                (
                    "change_friend_name",
                    {
                        "friend_in_nested_dict" + FIELD_MARKER: {
                            "name": "Nikhil",
                            "friend": {"name": "Tommy"},
                        }
                    },
                ),
                (
                    "add_friend_age",
                    {
                        "friend_in_nested_dict" + FIELD_MARKER: {
                            "name": "Nikhil",
                            "friend": {"name": "Tommy", "age": 30},
                        }
                    },
                ),
                (
                    "remove_friend",
                    {"friend_in_nested_dict" + FIELD_MARKER: {"name": "Nikhil"}},
                ),
            ],
            id="nested dict",
        ),
    ],
)
async def test_dict_mutation_detection__plain_list(
    event_tuples: list[tuple[str, list[str]]],
    dict_mutation_state: State,
    token: str,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, dict[str, dict[str, Any]]]],
):
    """Test dict mutation detection
    when reassignment is not explicitly included in the logic.

    Args:
        event_tuples: From parametrization.
        dict_mutation_state: A state with dict mutation features.
        token: a Token.
        mock_base_state_event_processor: BaseStateEventProcessor Fixture.
        emitted_deltas: List to store emitted deltas.
    """
    for event_name, expected_delta in event_tuples:
        async with mock_base_state_event_processor as processor:
            await processor.enqueue(
                token,
                Event(
                    name=f"{dict_mutation_state.get_name()}.{event_name}",
                    payload={},
                ),
            )
        # prefix keys in expected_delta with the state name
        expected_delta = {dict_mutation_state.get_name(): expected_delta}
        assert emitted_deltas == [(token, expected_delta)]
        emitted_deltas.clear()  # Clear emitted deltas for the next iteration


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("state", "delta"),
    [
        (
            FileUploadState,
            {
                FileUploadState.get_full_name(): {
                    "img_list" + FIELD_MARKER: ["image1.jpg", "image2.jpg"]
                }
            },
        ),
        (
            ChildFileUploadState,
            {
                ChildFileUploadState.get_full_name(): {
                    "img_list" + FIELD_MARKER: ["image1.jpg", "image2.jpg"]
                }
            },
        ),
        (
            GrandChildFileUploadState,
            {
                GrandChildFileUploadState.get_full_name(): {
                    "img_list" + FIELD_MARKER: ["image1.jpg", "image2.jpg"]
                }
            },
        ),
    ],
)
async def test_upload_file(
    tmp_path: Path,
    state,
    delta,
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
    clean_registration_context: RegistrationContext,
):
    """Test that file upload works correctly.

    Args:
        tmp_path: Temporary path.
        state: The state class.
        delta: Expected delta after processing all files.
        token: a Token.
        mocker: pytest mocker object.
        attached_mock_base_state_event_processor: BaseStateEventProcessor Fixture attached to the app instance to capture emitted events.
        mock_root_event_context: The mocked root event context, for accessing state_manager.
        clean_registration_context: Fixture to ensure clean registration context for each test, preventing cross-test contamination of state subclasses.
    """
    clean_registration_context.register_base_state(state)
    app = Mock(
        event_processor=attached_mock_base_state_event_processor,
    )
    async with mock_root_event_context.state_manager.modify_state(
        BaseStateToken(ident=token, cls=state)
    ) as root_state:
        (await root_state.get_state(state))._tmp_path = tmp_path
    data = b"This is binary data"

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{state.get_full_name()}.multi_handle_upload",
    }

    file1 = UploadFile(
        filename="image1.jpg",
        file=io.BytesIO(data),
    )
    file2 = UploadFile(
        filename="image2.jpg",
        file=io.BytesIO(data),
    )

    async def form():  # noqa: RUF029
        return FormData([("files", file1), ("files", file2)])

    request_mock.form = form

    upload_fn = upload(app)
    streaming_response = await upload_fn(request_mock)
    assert isinstance(streaming_response, StreamingResponse)
    # Handler yields after each file, producing intermediate + final updates.
    updates = []
    async for state_update in streaming_response.body_iterator:
        updates.append(json.loads(str(state_update)))
    # 2 intermediate yields
    assert len(updates) == 2

    # The last intermediate update should contain the full cumulative delta.
    assert updates[1]["delta"] == delta


@pytest.mark.asyncio
async def test_upload_file_keeps_form_open_until_stream_completes(
    tmp_path: Path,
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
):
    """Test that upload files are not eagerly copied into memory.

    Uses two distinct BinaryIO instances, sets _tmp_path via modify_state,
    and verifies that both file handles remain open during streaming and are
    closed (along with correct file content) after the stream completes.

    Args:
        tmp_path: Temporary path.
        token: A token.
        mocker: pytest mocker object.
        attached_mock_base_state_event_processor: BaseStateEventProcessor Fixture attached to the app instance to capture emitted events.
        mock_root_event_context: The mocked root event context, for accessing state_manager.
    """
    app = Mock(event_processor=attached_mock_base_state_event_processor)

    # Set _tmp_path via modify_state instead of setting class attribute directly.
    async with mock_root_event_context.state_manager.modify_state(
        BaseStateToken(ident=token, cls=FileUploadState)
    ) as root_state:
        (await root_state.get_state(FileUploadState))._tmp_path = tmp_path

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{FileUploadState.get_full_name()}.multi_handle_upload",
    }

    data1 = b"contents of image one"
    data2 = b"contents of image two"
    bio1 = io.BytesIO(data1)
    bio2 = io.BytesIO(data2)
    file1 = UploadFile(filename="image1.jpg", file=bio1)
    file2 = UploadFile(filename="image2.jpg", file=bio2)

    form_data = FormData([("files", file1), ("files", file2)])
    original_close = form_data.close
    form_close = AsyncMock(side_effect=original_close)
    form_data.close = form_close

    async def form():  # noqa: RUF029
        return form_data

    request_mock.form = form

    upload_fn = upload(app)
    streaming_response = await upload_fn(request_mock)

    assert isinstance(streaming_response, StreamingResponse)
    # Before streaming starts, nothing should be read or closed.
    assert form_close.await_count == 0
    assert not bio1.closed
    assert not bio2.closed

    # Drive the response through the full ASGI lifecycle so the streaming
    # response invokes the on_finish callback.
    scope = {"type": "http"}
    done = asyncio.Event()

    async def receive():
        await done.wait()
        return {"type": "http.disconnect"}

    async def send(message):  # noqa: RUF029
        if message.get("type") == "http.response.body" and not message.get("body"):
            done.set()

    await streaming_response(scope, receive, send)

    # After the ASGI call completes, form_data.close() should have been called,
    # closing both underlying file handles.
    assert form_close.await_count == 1
    assert bio1.closed
    assert bio2.closed

    # Verify files were written to the tmp dir with the correct content.
    assert (tmp_path / "image1.jpg").read_bytes() == data1
    assert (tmp_path / "image2.jpg").read_bytes() == data2


@pytest.mark.asyncio
async def test_upload_empty_buffered_request_dispatches_alias_handler(
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
):
    """Test that empty uploads still dispatch buffered alias handlers."""
    app = Mock(event_processor=attached_mock_base_state_event_processor)

    async with mock_root_event_context.state_manager.modify_state(
        BaseStateToken(ident=token, cls=FileUploadState)
    ) as root_state:
        (await root_state.get_state(FileUploadState)).img_list = []

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{FileUploadState.get_full_name()}.upload_alias_handler",
    }

    async def form():  # noqa: RUF029
        return FormData()

    request_mock.form = form

    upload_fn = upload(app)
    streaming_response = await upload_fn(request_mock)
    assert isinstance(streaming_response, StreamingResponse)

    updates = []
    async for state_update in streaming_response.body_iterator:
        updates.append(json.loads(str(state_update)))

    assert len(updates) == 1
    assert updates[0]["delta"] == {
        FileUploadState.get_full_name(): {"img_list" + FIELD_MARKER: ["count:0"]}
    }
    if environment.REFLEX_OPLOCK_ENABLED.get():
        await mock_root_event_context.state_manager.close()

    state = await mock_root_event_context.state_manager.get_state(
        BaseStateToken(ident=token, cls=FileUploadState)
    )
    substate = await state.get_state(FileUploadState)
    assert isinstance(substate, FileUploadState)
    assert substate.img_list == ["count:0"]


@pytest.mark.asyncio
async def test_upload_file_closes_form_on_form_error(
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
):
    """Test that cancellation before form parsing leaves form data untouched."""
    app = Mock(event_processor=attached_mock_base_state_event_processor)

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{FileUploadState.get_full_name()}.multi_handle_upload",
    }

    file1 = UploadFile(filename="image1.jpg", file=io.BytesIO(b"data"))
    form_data = FormData([("files", file1)])
    original_close = form_data.close
    form_close = AsyncMock(side_effect=original_close)
    form_data.close = form_close

    async def cancelled_form():
        await asyncio.sleep(0)
        raise asyncio.CancelledError

    request_mock.form = cancelled_form

    upload_fn = upload(app)
    with pytest.raises(asyncio.CancelledError):
        await upload_fn(request_mock)

    assert form_close.await_count == 0
    assert not file1.file.closed


@pytest.mark.asyncio
async def test_upload_file_closes_form_on_event_creation_cancellation(
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
):
    """Test that cancellation during event creation closes form data."""
    app = Mock(event_processor=attached_mock_base_state_event_processor)

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{FileUploadState.get_full_name()}.multi_handle_upload",
    }

    bio = io.BytesIO(b"data")
    file1 = UploadFile(filename="image1.jpg", file=bio)
    form_data = FormData([("files", file1)])
    original_close = form_data.close
    form_close = AsyncMock(side_effect=original_close)
    form_data.close = form_close

    async def form():  # noqa: RUF029
        return form_data

    request_mock.form = form

    # Patch getlist on the form_data to raise CancelledError during event
    # creation (after form is parsed, before streaming begins).
    form_data.getlist = Mock(side_effect=asyncio.CancelledError)

    upload_fn = upload(app)
    with pytest.raises(asyncio.CancelledError):
        await upload_fn(request_mock)

    # Form was parsed, so it should be closed on failure.
    assert form_close.await_count == 1
    assert bio.closed


@pytest.mark.asyncio
async def test_upload_file_closes_form_if_response_cancelled_before_stream_starts(
    tmp_path: Path,
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
):
    """Test that response cancellation before iteration still closes form data."""
    app = Mock(event_processor=attached_mock_base_state_event_processor)

    async with mock_root_event_context.state_manager.modify_state(
        BaseStateToken(ident=token, cls=FileUploadState)
    ) as root_state:
        (await root_state.get_state(FileUploadState))._tmp_path = tmp_path

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{FileUploadState.get_full_name()}.multi_handle_upload",
    }

    bio = io.BytesIO(b"contents of image one")
    file1 = UploadFile(filename="image1.jpg", file=bio)
    form_data = FormData([("files", file1)])
    original_close = form_data.close
    form_close = AsyncMock(side_effect=original_close)
    form_data.close = form_close

    async def form():  # noqa: RUF029
        return form_data

    async def receive():
        await asyncio.sleep(0)
        return {"type": "http.disconnect"}

    async def send(_message):
        await asyncio.sleep(0)
        raise asyncio.CancelledError

    request_mock.form = form

    upload_fn = upload(app)
    streaming_response = await upload_fn(request_mock)

    assert isinstance(streaming_response, StreamingResponse)
    assert form_close.await_count == 0
    assert not bio.closed

    with pytest.raises(asyncio.CancelledError):
        await streaming_response(
            {"type": "http", "asgi": {"spec_version": "2.4"}},
            receive,
            send,
        )

    assert form_close.await_count == 1
    assert bio.closed


@pytest.mark.asyncio
@pytest.mark.usefixtures("attached_mock_event_context")
async def test_upload_file_raises_client_disconnect_when_stream_send_fails(
    token: str,
):
    """Buffered uploads close the handler stream when send raises OSError.

    Args:
        token: A token.
    """
    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{FileUploadState.get_full_name()}.multi_handle_upload",
    }

    bio = io.BytesIO(b"contents of image one")
    file1 = UploadFile(filename="image1.jpg", file=bio)
    form_data = FormData([("files", file1)])
    original_close = form_data.close
    form_close = AsyncMock(side_effect=original_close)
    form_data.close = form_close

    async def form():  # noqa: RUF029
        return form_data

    request_mock.form = form

    stream_closed = asyncio.Event()

    async def enqueue_stream_delta(_token, _event, *, session_token):
        assert session_token is request_mock.scope.get("reflex.session")
        try:
            yield {"state": {"ok": True}}
            await asyncio.Event().wait()
        finally:
            stream_closed.set()

    app = Mock(
        event_processor=Mock(enqueue_stream_delta=enqueue_stream_delta),
    )

    upload_fn = upload(app)
    streaming_response = await upload_fn(request_mock)

    assert isinstance(streaming_response, StreamingResponse)

    async def receive() -> dict[str, Any]:
        await asyncio.Event().wait()
        msg = "receive should not return"
        raise AssertionError(msg)

    async def send(message):
        await asyncio.sleep(0)
        if message.get("type") == "http.response.body":
            err = "client disconnected"
            raise OSError(err)

    with pytest.raises(ClientDisconnect):
        await streaming_response(
            {"type": "http", "asgi": {"spec_version": "2.4"}},
            receive,
            send,
        )

    await asyncio.wait_for(stream_closed.wait(), timeout=1)
    assert form_close.await_count == 1
    assert bio.closed


@pytest.mark.asyncio
@pytest.mark.usefixtures("attached_mock_event_context")
@pytest.mark.parametrize(
    "state",
    [FileUploadState, ChildFileUploadState, GrandChildFileUploadState],
)
async def test_upload_file_without_annotation(
    state: FileUploadState | ChildFileUploadState | GrandChildFileUploadState,
    tmp_path: Path,
    token: str,
):
    """Test that an error is thrown when there's no param annotated with rx.UploadFile or list[UploadFile].

    Args:
        state: The state class.
        tmp_path: Temporary path.
        token: a Token.
    """
    app = App(_state=State)

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{state.get_full_name()}.handle_upload2",
    }

    file1 = UploadFile(filename="image1.jpg", file=io.BytesIO(b"data"))

    async def form():  # noqa: RUF029
        return FormData([("files", file1)])

    request_mock.form = form

    fn = upload(app)
    with pytest.raises(ValueError) as err:
        await fn(request_mock)
    assert (
        err.value.args[0]
        == f"`{state.get_full_name()}.handle_upload2` handler should have a parameter annotated as list[rx.UploadFile]"
    )

    await app.state_manager.close()


@pytest.mark.asyncio
@pytest.mark.usefixtures("attached_mock_event_context")
async def test_upload_file_unknown_handler_returns_400(
    token: str,
):
    """Test that an unregistered upload event handler raises a controlled 400.

    A stale, misspelled, or since-removed handler name in the
    ``reflex-event-handler`` header must not fall through to an unhandled
    ``KeyError`` (which Starlette would surface as a 500); it should raise a
    ``HTTPException`` before any form parsing or event dispatch happens.

    Args:
        token: a Token.
    """
    app = App(_state=State)

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": "no.such.State.handler",
    }

    fn = upload(app)
    with pytest.raises(HTTPException) as err:
        await fn(request_mock)
    assert err.value.status_code == 400
    # The form should never have been read: the handler lookup fails first.
    request_mock.form.assert_not_called()
    await app.state_manager.close()


async def _post_failing_upload(
    handler: str,
    token: str,
    processor: BaseStateEventProcessor,
) -> tuple[httpx2.Response, list[tuple[Exception, list[str]]]]:
    """POST an upload to a failing handler through a real ASGI app.

    The transport re-raises any exception that escapes the app, which the
    server would otherwise log a second time.

    Args:
        handler: The FileUploadState handler to upload to.
        token: The client token.
        processor: The event processor serving the upload.

    Returns:
        The response, and each exception the backend exception handler
        received, with the names of its traceback's frames at that time.
    """
    handled: list[tuple[Exception, list[str]]] = []

    def _handle(ex: Exception) -> None:
        handled.append((ex, [f.name for f in traceback.extract_tb(ex.__traceback__)]))

    processor.backend_exception_handler = _handle
    api = Starlette(
        routes=[
            Route("/_upload", upload(Mock(event_processor=processor)), methods=["POST"])
        ]
    )
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=api), base_url="http://test"
    ) as client:
        response = await client.post(
            "/_upload",
            files=[("files", ("a.txt", b"data", "text/plain"))],
            headers={
                "reflex-client-token": token,
                "reflex-event-handler": f"{FileUploadState.get_full_name()}.{handler}",
            },
        )
    await processor.join()
    return response, handled


@pytest.mark.asyncio
async def test_upload_handler_error_before_any_update_returns_500(
    token: str,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
):
    """A handler that raises before streaming anything gets a clean 500 response.

    Args:
        token: a Token.
        attached_mock_base_state_event_processor: The event processor serving the upload.
    """
    response, handled = await _post_failing_upload(
        "failing_upload",
        token,
        attached_mock_base_state_event_processor,
    )
    assert response.status_code == 500, response.text
    # Handled once, by the backend exception handler, with the handler's frame.
    ((error, frames),) = handled
    assert isinstance(error, OSError)
    assert "failing_upload" in frames


@pytest.mark.asyncio
async def test_upload_handler_error_after_update_ends_stream_with_error_frame(
    token: str,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
):
    """A handler that raises after streaming an update ends the stream with an error frame.

    Args:
        token: a Token.
        attached_mock_base_state_event_processor: The event processor serving the upload.
    """
    response, handled = await _post_failing_upload(
        "yield_then_fail_upload",
        token,
        attached_mock_base_state_event_processor,
    )
    assert response.status_code == 200
    *updates, last = [json.loads(line) for line in response.text.splitlines()]
    assert updates[0]["delta"] == {
        FileUploadState.get_full_name(): {"img_list" + FIELD_MARKER: ["partial"]}
    }
    # An explicit error frame, not a truncated body.
    assert list(last) == ["error"]
    ((error, frames),) = handled
    assert isinstance(error, OSError)
    assert "yield_then_fail_upload" in frames


async def _raise_queue_shut_down(  # noqa: RUF029
    token: str, event: Event, session_token: SessionToken | None = None
) -> AsyncGenerator[Any]:
    """Fail like enqueue_stream_delta on a processor that is not running.

    Args:
        token: The client token.
        event: The upload event.
        session_token: The browser session of the upload.

    Yields:
        Nothing.

    Raises:
        QueueShutDown: Always, before yielding.
    """
    msg = "Event processor is not running, call .start(...) first."
    raise QueueShutDown(msg)
    yield


def _raise_type_error(value: Any) -> str:
    """Fail like json_dumps on a state update it cannot serialize.

    Args:
        value: The value to serialize.

    Returns:
        A plain dict (the error frame) as JSON.

    Raises:
        TypeError: For anything else, i.e. a state update.
    """
    if isinstance(value, dict):
        return json.dumps(value)
    msg = "Object of type X is not JSON serializable"
    raise TypeError(msg)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target", "replacement", "error"),
    [
        ("enqueue_stream_delta", _raise_queue_shut_down, QueueShutDown),
        ("json_dumps", _raise_type_error, TypeError),
    ],
)
async def test_upload_error_the_event_processor_did_not_report_reaches_the_server(
    token: str,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    monkeypatch: pytest.MonkeyPatch,
    target: str,
    replacement: Any,
    error: type[Exception],
):
    """An upload failure the event processor never reported is not swallowed.

    Args:
        token: a Token.
        attached_mock_base_state_event_processor: The event processor serving the upload.
        monkeypatch: pytest monkeypatch fixture.
        target: What fails: the processor's stream or the update serialization.
        replacement: The failing stand-in for the target.
        error: The exception the stand-in raises.
    """
    monkeypatch.setattr(
        attached_mock_base_state_event_processor
        if target == "enqueue_stream_delta"
        else upload_module,
        target,
        replacement,
    )
    # It escapes the app, so the server logs it.
    with pytest.raises(error):
        await _post_failing_upload(
            "upload_alias_handler", token, attached_mock_base_state_event_processor
        )


@pytest.mark.asyncio
@pytest.mark.usefixtures("attached_mock_event_context")
@pytest.mark.parametrize(
    "state",
    [FileUploadState, ChildFileUploadState, GrandChildFileUploadState],
)
async def test_upload_file_background(
    state: FileUploadState | ChildFileUploadState | GrandChildFileUploadState,
    tmp_path: Path,
    token: str,
):
    """Test that an error is thrown handler is a background task.

    Args:
        state: The state class.
        tmp_path: Temporary path.
        token: a Token.
    """
    app = App(_state=State)

    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": f"{state.get_full_name()}.bg_upload",
    }

    file1 = UploadFile(filename="image1.jpg", file=io.BytesIO(b"data"))

    async def form():  # noqa: RUF029
        return FormData([("files", file1)])

    request_mock.form = form

    fn = upload(app)
    with pytest.raises(TypeError) as err:
        await fn(request_mock)
    assert (
        err.value.args[0]
        == f"@rx.event(background=True) is not supported for upload handler `{state.get_full_name()}.bg_upload`."
    )

    await app.state_manager.close()


def _build_chunk_upload_multipart_body(
    boundary: str,
    parts: list[tuple[str, str, str, bytes]],
) -> bytes:
    """Build a multipart upload body for chunk upload tests.

    Args:
        boundary: The multipart boundary string.
        parts: Tuples of field name, filename, content type, and payload.

    Returns:
        The encoded multipart body bytes.
    """
    body = bytearray()
    for field_name, filename, content_type, data in parts:
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            (
                f'Content-Disposition: form-data; name="{field_name}"; '
                f'filename="{filename}"\r\n'
            ).encode()
        )
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode())
        body.extend(data)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body)


def _make_chunk_upload_request(
    token: str,
    handler_name: str,
    body: bytes,
    *,
    content_type: str,
    stream_chunk_size: int = 17,
):
    """Create a mocked request for the chunk upload endpoint.

    Returns:
        A mocked Starlette request object.
    """
    request_mock = unittest.mock.Mock()
    request_mock.headers = Headers({
        "content-type": content_type,
        "reflex-client-token": token,
        "reflex-event-handler": handler_name,
    })
    request_mock.query_params = {}

    async def stream():
        for index in range(0, len(body), stream_chunk_size):
            yield body[index : index + stream_chunk_size]
        yield b""
        await asyncio.sleep(0)

    request_mock.stream = stream
    return request_mock


@pytest.mark.asyncio
async def test_upload_dispatches_chunk_handlers_on_upload_endpoint(
    tmp_path,
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
):
    """Test that the standard upload endpoint dispatches chunk handlers."""
    app = Mock(event_processor=attached_mock_base_state_event_processor)

    async with mock_root_event_context.state_manager.modify_state(
        BaseStateToken(ident=token, cls=ChunkUploadState)
    ) as root_state:
        substate = await root_state.get_state(ChunkUploadState)
        substate._tmp_path = tmp_path
        substate.chunk_records = []
        substate.completed_files = []

    upload_fn = upload(app)
    boundary = "chunk-upload-on-upload-endpoint-boundary"
    response = await upload_fn(
        _make_chunk_upload_request(
            token,
            f"{ChunkUploadState.get_full_name()}.chunk_handle_upload",
            _build_chunk_upload_multipart_body(
                boundary,
                [
                    ("files", "alpha.txt", "text/plain", b"abcde"),
                    ("files", "beta.txt", "text/plain", b"12345"),
                ],
            ),
            content_type=f"multipart/form-data; boundary={boundary}",
            stream_chunk_size=1,
        )
    )

    assert isinstance(response, StreamingResponse)
    assert response.status_code == 202

    updates = []
    async for state_update in response.body_iterator:
        updates.append(json.loads(str(state_update)))
    assert updates == [{}]

    await attached_mock_base_state_event_processor.join()
    if environment.REFLEX_OPLOCK_ENABLED.get():
        await mock_root_event_context.state_manager.close()

    state = await mock_root_event_context.state_manager.get_state(
        BaseStateToken(ident=token, cls=ChunkUploadState)
    )
    substate = await state.get_state(ChunkUploadState)
    assert isinstance(substate, ChunkUploadState)
    parsed_chunk_records = [
        (filename, int(offset), int(size), content_type)
        for filename, offset, size, content_type in (
            record.rsplit(":", 3) for record in substate.chunk_records
        )
    ]
    assert len(parsed_chunk_records) >= 4
    assert {filename for filename, *_ in parsed_chunk_records} == {
        "alpha.txt",
        "beta.txt",
    }
    assert all(
        content_type == "text/plain" for *_, content_type in parsed_chunk_records
    )
    assert (
        sum(
            size
            for filename, _offset, size, _content_type in parsed_chunk_records
            if filename == "alpha.txt"
        )
        == 5
    )
    assert (
        sum(
            size
            for filename, _offset, size, _content_type in parsed_chunk_records
            if filename == "beta.txt"
        )
        == 5
    )
    assert parsed_chunk_records[0][0] == "alpha.txt"
    assert parsed_chunk_records[-1][0] == "beta.txt"
    assert substate.completed_files == ["alpha.txt", "beta.txt"]
    assert (tmp_path / "alpha.txt").read_bytes() == b"abcde"
    assert (tmp_path / "beta.txt").read_bytes() == b"12345"


@pytest.mark.asyncio
async def test_upload_empty_chunk_request_dispatches_alias_handler(
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
):
    """Test that empty uploads still dispatch chunk alias handlers."""
    app = Mock(event_processor=attached_mock_base_state_event_processor)

    async with mock_root_event_context.state_manager.modify_state(
        BaseStateToken(ident=token, cls=ChunkUploadState)
    ) as root_state:
        substate = await root_state.get_state(ChunkUploadState)
        substate.chunk_records = []
        substate.completed_files = []

    upload_fn = upload(app)
    boundary = "chunk-upload-empty-alias-boundary"
    response = await upload_fn(
        _make_chunk_upload_request(
            token,
            f"{ChunkUploadState.get_full_name()}.chunk_handle_upload_alias",
            _build_chunk_upload_multipart_body(boundary, []),
            content_type=f"multipart/form-data; boundary={boundary}",
        )
    )

    assert isinstance(response, StreamingResponse)
    assert response.status_code == 202

    updates = []
    async for state_update in response.body_iterator:
        updates.append(json.loads(str(state_update)))
    assert updates == [{}]

    await attached_mock_base_state_event_processor.join()
    if environment.REFLEX_OPLOCK_ENABLED.get():
        await mock_root_event_context.state_manager.close()

    state = await mock_root_event_context.state_manager.get_state(
        BaseStateToken(ident=token, cls=ChunkUploadState)
    )
    substate = await state.get_state(ChunkUploadState)
    assert isinstance(substate, ChunkUploadState)
    assert substate.chunk_records == []
    assert substate.completed_files == ["chunks:0"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "handler",
    [
        f"{FileUploadState.get_full_name()}.upload_alias_handler",
        f"{ChunkUploadState.get_full_name()}.chunk_handle_upload_alias",
    ],
)
@pytest.mark.parametrize(
    ("reported", "router_data"),
    [
        (
            "https://app.example.com/api/",
            {constants.RouteVar.BACKEND_URL: "https://app.example.com/api/"},
        ),
        (None, {}),
        ("javascript:alert(1)//", {}),
        ("https://user:pw@app.example.com/", {}),
    ],
)
async def test_upload_records_reported_backend_url(
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
    handler: str,
    reported: str | None,
    router_data: dict[str, str],
):
    """An upload handler sees the backend url its request was sent to.

    Uploads bypass the websocket, so the browser reports the url in a header,
    kept only when it is shaped like the one a connect reports.

    Args:
        token: A token.
        mocker: pytest mocker object.
        attached_mock_base_state_event_processor: The event processor.
        mock_root_event_context: The root event context, for the state manager.
        handler: The buffered or streaming upload handler.
        reported: The reflex-backend-url header, None for none.
        router_data: The router data the upload event carries.
    """
    app = Mock(event_processor=attached_mock_base_state_event_processor)
    enqueue = mocker.spy(attached_mock_base_state_event_processor, "enqueue")
    boundary = "upload-backend-url-boundary"
    request = _make_chunk_upload_request(
        token,
        handler,
        _build_chunk_upload_multipart_body(boundary, []),
        content_type=f"multipart/form-data; boundary={boundary}",
    )
    if reported is not None:
        request.headers = Headers({**request.headers, "reflex-backend-url": reported})

    async def form():  # noqa: RUF029
        return FormData()

    request.form = form

    response = await upload(app)(request)
    assert isinstance(response, StreamingResponse)
    async for _ in response.body_iterator:
        pass
    await attached_mock_base_state_event_processor.join()

    _, event = enqueue.call_args[0]
    assert event.router_data == router_data

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await mock_root_event_context.state_manager.close()
    state = await mock_root_event_context.state_manager.get_state(
        BaseStateToken(ident=token, cls=State)
    )
    assert state.router.session.backend_url == (reported if router_data else "")


@pytest.mark.asyncio
async def test_upload_chunk_invalid_offset_returns_400(
    token: str,
    mocker: MockerFixture,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
):
    """Test that malformed chunk metadata fails the standard upload request."""
    app = Mock(event_processor=attached_mock_base_state_event_processor)
    # The background task is expected to fail with a parse error for malformed input.
    attached_mock_base_state_event_processor.backend_exception_handler = None

    async with mock_root_event_context.state_manager.modify_state(
        BaseStateToken(ident=token, cls=ChunkUploadState)
    ) as root_state:
        substate = await root_state.get_state(ChunkUploadState)
        substate.chunk_records = []
        substate.completed_files = []

    upload_fn = upload(app)
    response = await upload_fn(
        _make_chunk_upload_request(
            token,
            f"{ChunkUploadState.get_full_name()}.chunk_handle_upload",
            b"abc",
            content_type="text/plain",
        )
    )

    assert response.status_code == 400
    assert json.loads(bytes(response.body).decode()) == {
        "detail": "Missing boundary in multipart."
    }

    await attached_mock_base_state_event_processor.join()
    if environment.REFLEX_OPLOCK_ENABLED.get():
        await mock_root_event_context.state_manager.close()

    state = await mock_root_event_context.state_manager.get_state(
        BaseStateToken(ident=token, cls=ChunkUploadState)
    )
    substate = await state.get_state(ChunkUploadState)
    assert isinstance(substate, ChunkUploadState)
    assert substate.chunk_records == []
    assert substate.completed_files == []


# Its computed var reads a route var that only the tests below add, so it is
# registered in a context of its own: in the shared one, any other test that
# compiles every registered state would fail on it.
with RegistrationContext.ensure_context().fork() as _dynamic_state_context:

    class DynamicState(State):
        """State class for testing dynamic route var.

        This is defined at module level because event handlers cannot be addressed
        correctly when the class is defined as a local.

        There are several counters:
          * loaded: counts how many times `on_load` was triggered by the hydrate middleware
          * counter: counts how many times `on_counter` was triggered by a non-navigational event
              -> these events should NOT trigger reload or recalculation of router_data dependent vars
          * side_effect_counter: counts how many times a computed var was
            recalculated when the dynamic route var was dirty
        """

        loaded: int = 0
        counter: int = 0

        @rx.event
        def on_load(self):
            """Event handler for page on_load, should trigger for all navigation events."""
            self.loaded = self.loaded + 1

        @rx.event
        def on_counter(self):
            """Increment the counter var."""
            self.counter = self.counter + 1

        @computed_var
        def comp_dynamic(self) -> str:
            """A computed var that depends on the dynamic var.

            Returns:
                same as self.dynamic
            """
            return self.dynamic  # pyright: ignore[reportAttributeAccessIssue]


@pytest.mark.usefixtures("dynamic_state_context")
def test_dynamic_arg_shadow(
    index_page: ComponentCallable,
    token: str,
    app_module_mock: unittest.mock.Mock,
    mocker: MockerFixture,
):
    """Create app with dynamic route var and try to add a page with a dynamic arg that shadows a state var.

    Args:
        index_page: The index page.
        token: a Token.
        app_module_mock: Mocked app module.
        mocker: pytest mocker object.
    """
    arg_name = "counter"
    route = f"/test/[{arg_name}]"
    app = app_module_mock.app = App(_state=DynamicState)
    assert app._state is not None
    with pytest.raises(NameError):
        app.add_page(index_page, route=route, on_load=DynamicState.on_load)


def test_multiple_dynamic_args(
    index_page: ComponentCallable,
    token: str,
    app_module_mock: unittest.mock.Mock,
    mocker: MockerFixture,
):
    """Create app with multiple dynamic route vars with the same name.

    Args:
        index_page: The index page.
        token: a Token.
        app_module_mock: Mocked app module.
        mocker: pytest mocker object.
    """
    arg_name = "my_arg"
    route = f"/test/[{arg_name}]"
    route2 = f"/test2/[{arg_name}]"
    app = app_module_mock.app = App(_state=EmptyState)
    app.add_page(index_page, route=route)
    app.add_page(index_page, route=route2)


@pytest.fixture
def dynamic_state_context() -> Generator[RegistrationContext, None, None]:
    """Attach a fork of the context DynamicState is registered in, then restore State.

    The route var a test adds lands on State, along with the dependency tracking
    it brings, so both are put back as they were for the tests after it.

    Yields:
        The attached context.
    """
    var_dependencies = {var: set(deps) for var, deps in State._var_dependencies.items()}
    potentially_dirty = set(State._potentially_dirty_states)
    always_dirty = set(State._always_dirty_computed_vars)
    with _dynamic_state_context.fork() as context:
        yield context
    with contextlib.suppress(AttributeError):
        del State.dynamic  # pyright: ignore[reportAttributeAccessIssue]
    State.computed_vars.pop("dynamic", None)
    State.vars.pop("dynamic", None)
    State._var_dependencies = var_dependencies
    State._potentially_dirty_states = potentially_dirty
    State._always_dirty_computed_vars = always_dirty
    State.get_class_substate.cache_clear()


@pytest.mark.usefixtures("dynamic_state_context")
@pytest.mark.asyncio
async def test_dynamic_route_var_route_change_completed_on_load(
    index_page: ComponentCallable,
    token: str,
    app_module_mock: unittest.mock.Mock,
    mock_root_event_context: EventContext,
    mock_base_state_event_processor: BaseStateEventProcessor,
    emitted_deltas: list[tuple[str, dict[str, dict[str, Any]]]],
    emitted_events: list[tuple[str, tuple[Event, ...]]],
):
    """Create app with dynamic route var, and simulate navigation.

    on_load should fire, allowing any additional vars to be updated before the
    initial page hydrate.

    Args:
        index_page: The index page.
        token: a Token.
        app_module_mock: Mocked app module.
        mock_root_event_context: Mocked root event context.
        mock_base_state_event_processor: Mocked BaseStateEventProcessor.
        emitted_deltas: List to store emitted deltas.
        emitted_events: List to store emitted events.
    """
    arg_name = "dynamic"
    route = f"test/[{arg_name}]"
    app = app_module_mock.app = App()
    app._state_manager = mock_root_event_context.state_manager
    assert app._state is not None
    assert arg_name not in app._state.vars
    app.add_page(index_page, route=route, on_load=DynamicState.on_load)
    app._compile_page(route)
    assert arg_name in app._state.vars
    assert arg_name in app._state.computed_vars
    assert app._state.computed_vars[arg_name]._deps(objclass=DynamicState) == {
        DynamicState.get_full_name(): {"rx_router_page"},
    }
    assert "rx_router_page" in app._state()._var_dependencies

    substate_token = BaseStateToken(ident=token, cls=DynamicState)
    exp_vals = ["foo", "foobar", "baz"]

    def _event(name, val, **kwargs):
        return Event(
            name=name,
            router_data=kwargs.pop(
                "router_data",
                {
                    "pathname": "/" + route,
                    "query": {arg_name: val},
                    "asPath": f"/test/{val}",
                },
            ),
            payload=kwargs.pop("payload", {}),
            **kwargs,
        )

    def _dynamic_state_event(name, val, **kwargs):
        return _event(
            name=format.format_event_handler(getattr(DynamicState, name)),
            val=val,
            **kwargs,
        )

    prev_exp_val = ""
    for exp_index, exp_val in enumerate(exp_vals):
        on_load_internal = _event(
            name=f"{OnLoadInternalState.get_full_name()}.{constants.CompileVars.ON_LOAD_INTERNAL.rpartition('.')[2]}",
            val=exp_val,
        )
        exp_router = RouterData.from_router_data(on_load_internal.router_data)
        # Only the navigation-scoped router vars change (no session/headers in
        # the router_data), so only those land in the delta.
        exp_router_delta = {
            "rx_router_page" + FIELD_MARKER: exp_router._page,
            "rx_router_url" + FIELD_MARKER: URLData.from_url(exp_router.url),
        }
        if exp_index == 0:
            # Every navigation here matches the same route, so the route_id
            # only changes on the first one.
            exp_router_delta["rx_router_route_id" + FIELD_MARKER] = exp_router.route_id
        async with mock_base_state_event_processor as processor:
            await processor.enqueue(
                token,
                on_load_internal,
            )
            await processor.join()
        assert emitted_deltas == [
            (
                token,
                {
                    State.get_full_name(): {
                        arg_name + FIELD_MARKER: exp_val,
                        constants.CompileVars.IS_HYDRATED + FIELD_MARKER: False,
                        **exp_router_delta,
                    },
                    DynamicState.get_full_name(): {
                        f"comp_{arg_name}" + FIELD_MARKER: exp_val,
                    },
                },
            ),
            (
                token,
                {
                    DynamicState.get_full_name(): {
                        "loaded" + FIELD_MARKER: exp_index + 1,
                    },
                },
            ),
            (
                token,
                {
                    State.get_full_name(): {
                        "is_hydrated" + FIELD_MARKER: True,
                    },
                },
            ),
        ]
        assert emitted_events == []
        if isinstance(app.state_manager, StateManagerRedis):
            # When redis is used, the state is not updated until the processing is complete
            state = await app.state_manager.get_state(substate_token)
            assert state.dynamic == prev_exp_val  # pyright: ignore[reportAttributeAccessIssue]

        if environment.REFLEX_OPLOCK_ENABLED.get():
            await app.state_manager.close()

        # check that router data was written to the state_manager store
        state = await app.state_manager.get_state(substate_token)
        assert state.dynamic == exp_val  # pyright: ignore[reportAttributeAccessIssue]

        # a simple state update event should NOT trigger on_load or route var side effects
        emitted_deltas.clear()
        emitted_events.clear()
        async with mock_base_state_event_processor as processor:
            await processor.enqueue(
                token,
                _dynamic_state_event(name="on_counter", val=exp_val),
            )
        assert emitted_deltas == [
            (
                token,
                {
                    DynamicState.get_full_name(): {
                        "counter" + FIELD_MARKER: exp_index + 1,
                    }
                },
            )
        ]
        assert emitted_events == []
        emitted_deltas.clear()
        emitted_events.clear()
        prev_exp_val = exp_val

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await app.state_manager.close()
    state = await app.state_manager.get_state(substate_token)
    assert isinstance(state, State)
    dynamic_state = await state.get_state(DynamicState)
    assert isinstance(dynamic_state, DynamicState)
    assert dynamic_state.loaded == len(exp_vals)
    assert dynamic_state.counter == len(exp_vals)

    await app.state_manager.close()


@pytest.mark.asyncio
async def test_process_events(
    token: str,
    app_module_mock: unittest.mock.Mock,
    mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
    emitted_deltas: list[tuple[str, dict[str, dict[str, Any]]]],
):
    """Test that an event is processed properly and that it is postprocessed
    n+1 times. Also check that the processing flag of the last stateupdate is set to
    False.

    Args:
        token: a Token.
        app_module_mock: The mock for the app module, used to patch the app instance.
        mock_base_state_event_processor: BaseStateEventProcessor Fixture.
        mock_root_event_context: The mock for the root event context, used to patch the app
            state manager.
        emitted_deltas: List to store emitted deltas.
    """
    event = Event(
        name=f"{GenState.get_name()}.go",
        payload={"c": 5},
        router_data={},
    )

    async with mock_base_state_event_processor as processor:
        await processor.enqueue(
            token,
            event,
        )

    if environment.REFLEX_OPLOCK_ENABLED.get():
        await mock_root_event_context.state_manager.close()

    gen_state = await mock_root_event_context.state_manager.get_state(
        BaseStateToken(ident=token, cls=GenState),
    )
    assert isinstance(gen_state, GenState)
    assert gen_state.value == 5
    assert len(emitted_deltas) == 5

    await mock_root_event_context.state_manager.close()


@pytest.fixture
def compilable_app(
    tmp_path: Path,
    forked_registration_context: RegistrationContext,
) -> Generator[tuple[App, Path], None, None]:
    """Fixture for an app that can be compiled.

    Args:
        tmp_path: Temporary path.
        forked_registration_context: Isolated state/event registration context.

    Yields:
        Tuple containing (app instance, Path to ".web" directory)

        The working directory is set to the app dir (parent of .web),
        allowing app.compile() to be called.
    """
    app_path = tmp_path / "app"
    web_dir = app_path / ".web"
    web_dir.mkdir(parents=True)
    (web_dir / constants.PackageJson.PATH).touch()
    (web_dir / constants.Dirs.POSTCSS_JS).touch()
    (web_dir / constants.Dirs.POSTCSS_JS).write_text(
        """
module.exports = {
  plugins: {
    "postcss-import": {},
    autoprefixer: {},
  },
};
""",
    )
    reload_state_module(__name__)
    app = App(theme=None)
    app._get_frontend_packages = unittest.mock.Mock()
    with chdir(app_path):
        yield app, web_dir


EVENT_LOOP_CONTEXT_HOOK = (
    "const [addEvents, connectErrors] = useContext(EventLoopContext);"
)


def _find_error_boundary_memo_tag(app_root_code: str) -> str:
    """Extract the memoized default-ErrorBoundary wrapper tag from app-root JS.

    The default ``ErrorBoundary`` app wrap carries an ``on_error`` trigger, so
    the app-root memoize pass extracts it into its own memo module; the
    wrapper tag embeds a content hash of the memo body.

    Args:
        app_root_code: The generated app-root source.

    Returns:
        The memo wrapper tag.
    """
    match = re.search(r"Errorboundary_errorboundary_[0-9a-f]{32}", app_root_code)
    assert match is not None, "memoized ErrorBoundary tag not found in app root"
    return match.group()


def _find_mirrored_memo_symbol(app_root_code: str, name: str) -> str:
    """Extract a mirrored memo's per-module JS symbol from app-root JS.

    Framework ``@memo`` overlay wraps mirror to their defining module, so their
    bare export name (e.g. ``DefaultOverlayComponents``) gains a short
    per-module hash suffix in the compiled output.

    Args:
        app_root_code: The generated app-root source.
        name: The memo's bare export name.

    Returns:
        The mirrored symbol the memo is referenced under in the output.
    """
    match = re.search(rf"{re.escape(name)}_[0-9a-f]{{8}}", app_root_code)
    assert match is not None, f"mirrored memo symbol for {name!r} not found in app root"
    return match.group()


def compile_page_context_for_app_wraps(component: Component):
    """Compile one component through the page plugin pipeline.

    Args:
        component: The page root component to compile.

    Returns:
        The compiled page context.
    """
    page_ctx = PageContext(name="page", route="/page", root_component=component)
    page_hooks = CompilerHooks(plugins=default_page_plugins(style=None))
    compile_ctx = CompileContext(pages=[], hooks=page_hooks)

    with compile_ctx, page_ctx:
        page_ctx.root_component = page_hooks.compile_component(
            page_ctx.root_component,
            page_context=page_ctx,
            compile_context=compile_ctx,
        )
        page_hooks.compile_page(page_ctx, compile_context=compile_ctx)

    return page_ctx


def compile_app_root_from_page_wraps(
    app: App,
    page_app_wrap_components: dict[tuple[int, str], Component],
    dynamic_components: bool = True,
) -> str:
    """Render app-root code from an app and pre-collected page app wraps.

    Args:
        app: The app whose root wrapper chain should be compiled.
        page_app_wrap_components: The app wraps collected from page compilation.
        dynamic_components: Whether the app renders a dynamic component.

    Returns:
        The generated app root source.
    """
    app_root = _memoize_stateful_app_wraps(
        app._app_root(_resolve_app_wrap_components(app, page_app_wrap_components)),
        CompileContext(pages=[], hooks=CompilerHooks()),
    )
    return _compile_app(
        app_root, dynamic_components=dynamic_components, stateful=app._state is not None
    )


@pytest.mark.parametrize("compile_cache", ["0", "1"])
@pytest.mark.parametrize(
    ("plugin_cls", "tailwind_entries"),
    [
        (
            rx.plugins.TailwindV3Plugin,
            (
                '    "postcss-import": {},\n'
                "tailwindcss: {},\n"
                "    autoprefixer: noVendorPrefix ? false : {},\n"
            ),
        ),
        (rx.plugins.TailwindV4Plugin, '  "@tailwindcss/postcss": {},\n'),
    ],
)
def test_compile_resets_postcss_config_when_tailwind_is_removed(
    plugin_cls: type[rx.plugins.Plugin],
    tailwind_entries: str,
    compile_cache: str,
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context,
):
    """A removed Tailwind plugin leaves nothing behind in postcss.config.js.

    Args:
        plugin_cls: The Tailwind plugin that the first compile is configured with.
        tailwind_entries: The postcss plugin entries that the plugin compiles to.
        compile_cache: Value of the variable that turns the compile cache on.
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        monkeypatch: pytest monkeypatch object.
        clean_registration_context: Fresh registration context so the
            `_get_config` mock below is not masked by a cached config.
    """
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", compile_cache)
    conf = rx.Config(app_name="testing", plugins=[plugin_cls()])
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    postcss_config = web_dir / constants.Dirs.POSTCSS_JS
    template = (
        constants.Templates.Dirs.WEB_TEMPLATE / constants.Dirs.POSTCSS_JS
    ).read_text(encoding="utf-8")

    template_entries = (
        '    "postcss-import": {},\n    autoprefixer: noVendorPrefix ? false : {},\n'
    )

    app._compile()
    assert postcss_config.read_text(encoding="utf-8") == template.replace(
        template_entries, tailwind_entries
    ).removesuffix("\n")

    conf.plugins = []
    app._compile()
    assert postcss_config.read_text(encoding="utf-8") == template


@pytest.mark.parametrize("provider", ["save", "asset", "both"])
def test_postcss_plugin_replacements(
    provider, compilable_app, mocker, clean_registration_context
):
    """Only competing plugin outputs should warn when replacing PostCSS.

    Args:
        provider: Which plugin output hooks supply the file.
        compilable_app: App and web directory for the compile.
        mocker: Mock fixture.
        clean_registration_context: Isolate the plugin configuration.
    """

    class PostCSSPlugin(rx.plugins.Plugin):
        """Replace the config before applying a final edit."""

        def pre_compile(self, **context):
            """Schedule a replacement and a modifier.

            Args:
                context: Compiler hooks.
            """
            if provider in ("save", "both"):
                context["add_save_task"](lambda: (constants.Dirs.POSTCSS_JS, "saved"))
            context["add_modify_task"](
                constants.Dirs.POSTCSS_JS, lambda source: source + "!"
            )

        def get_static_assets(self, **context):
            """Supply a whole file through the static asset hook.

            Args:
                context: Compiler hooks.

            Returns:
                The requested static asset, if any.
            """
            if provider in ("asset", "both"):
                return [(Path(constants.Dirs.POSTCSS_JS), b"static")]
            return []

    conf = rx.Config(app_name="testing", plugins=[PostCSSPlugin()])
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    warn = mocker.patch("reflex.compiler.compiler.logger.warning")
    path = web_dir / constants.Dirs.POSTCSS_JS
    app._compile()
    assert path.read_text(encoding="utf-8") == (
        "saved!" if provider == "save" else "static!"
    )
    if provider == "both":
        warn.assert_called_once_with(
            f"Plugin PostCSSPlugin is overwriting existing files at {path}."
        )
    else:
        warn.assert_not_called()


@pytest.mark.parametrize(
    "react_strict_mode",
    [True, False],
)
def test_app_wrap_compile_theme(
    react_strict_mode: bool,
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context,
):
    """Test that the radix theme component wraps the app.

    Args:
        react_strict_mode: Whether to use React Strict Mode.
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        clean_registration_context: Fresh registration context so the
            `_get_config` mock below is not masked by a cached config.
    """
    conf = rx.Config(app_name="testing", react_strict_mode=react_strict_mode)
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    app.theme = rx.theme(accent_color="plum")
    # A toaster the app configures is in the chain whether or not a toast is sent.
    app.toaster = rx.toast.provider()
    app._compile()
    app_js_contents = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()
    # AppWrap renders the entire chain in its body. ``addEvents`` is now a
    # module-level callable (see ``$/utils/context``) so no
    # ``useContext(EventLoopContext)`` hoist is needed; the events hook
    # block is empty. State/event-loop providers ride along as the highest
    # collected app wraps, ahead of the (memoized) ErrorBoundary etc.
    function_app_definition = app_js_contents[
        app_js_contents.index("function AppWrap") : app_js_contents.index(
            "export function Layout"
        )
    ].strip()
    error_boundary_tag = _find_error_boundary_memo_tag(function_app_definition)
    toast_provider_tag = _find_mirrored_memo_symbol(
        function_app_definition, "MemoizedToastProvider"
    )
    overlay_tag = _find_mirrored_memo_symbol(
        function_app_definition, "DefaultOverlayComponents"
    )
    expected = (
        "function AppWrap({children}) {\n\n"
        "return ("
        + ("jsx(StrictMode,{}," if react_strict_mode else "")
        + "jsx(StateProvider,{},"
        + "jsx(EventLoopProvider,{},"
        + f"jsx({error_boundary_tag},{{}},"
        # ErrorBoundary memoized: on_error trigger -> own memo module.
        + "jsx(RadixThemesColorModeProvider,{},"
        + "jsx(Fragment,{},"
        + f"jsx({toast_provider_tag},{{}},),"
        + "jsx(RadixThemesTheme,{accentColor:\"plum\",css:{...theme.styles.global[':root'], ...theme.styles.global.body}},"
        + "jsx(Fragment,{},"
        + f"jsx({overlay_tag},{{}},),"
        + "jsx(Fragment,{},"
        + "children"
        + "))))))))"
        + (")" if react_strict_mode else "")
        + ")\n}"
    )
    assert expected.split(",") == function_app_definition.split(",")
    # The extracted ErrorBoundary memo module carries the fallback render and
    # the memoized ``onError`` handler instead of the AppWrap chain.
    memo_contents = (
        web_dir
        / constants.Dirs.COMPONENTS_PATH
        / f"{error_boundary_tag}{constants.Ext.JSX}"
    ).read_text()
    assert "fallbackRender" in memo_contents
    assert "handle_frontend_exception" in memo_contents
    # The fallback icon's stroke attributes must reach React in camelCase:
    # kebab-case DOM properties log "Invalid DOM property" warnings.
    for camel_case, kebab_case in (
        ("strokeWidth", "stroke-width"),
        ("strokeLinecap", "stroke-linecap"),
        ("strokeLinejoin", "stroke-linejoin"),
    ):
        assert camel_case in memo_contents
        assert kebab_case not in memo_contents


def test_compile_without_radix_components_skips_radix_plugin(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """Pure HTML apps should not include Radix Themes assets or wrappers."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    mock_deprecate = mocker.patch("reflex_base.utils.console.deprecate")

    app.add_page(lambda: rx.el.div("Index"), route="/")
    app.add_page(lambda: rx.el.div("404"), route=constants.Page404.SLUG)
    app._compile()

    root_stylesheet = (
        web_dir
        / constants.Dirs.STYLES
        / f"{constants.PageNames.STYLESHEET_ROOT}{constants.Ext.CSS}"
    ).read_text()
    app_root = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()

    assert "@radix-ui/themes/styles.css" not in root_stylesheet
    assert "RadixThemesTheme" not in app_root
    mock_deprecate.assert_not_called()


def _hydrate_fallback_module(web_dir: Path) -> Path:
    """Path to the compiled HydrateFallback memo module under a web dir.

    Args:
        web_dir: The app's compiled web directory.

    Returns:
        The path to the HydrateFallback memo module.
    """
    return (
        web_dir / constants.Dirs.COMPONENTS_PATH / f"HydrateFallback{constants.Ext.JSX}"
    )


def test_compile_hydrate_fallback_emits_hydrate_fallback(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """A hydrate_fallback should compile to a memo module re-exported by root.jsx."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)

    app.hydrate_fallback = rx.el.div("Hydrating...")
    app.add_page(lambda: rx.el.div("Index"), route="/")
    app._compile()

    app_root = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()
    assert (
        "export { HydrateFallback as HydrateFallback } "
        'from "$/utils/components/HydrateFallback";' in app_root
    )
    assert "Hydrating..." in _hydrate_fallback_module(web_dir).read_text()


def _example_hydrate_fallback() -> rx.Component:
    """Hydrate fallback component referenced by dotted import path in tests.

    Returns:
        A simple fallback component.
    """
    return rx.el.div("Fallback from config...")


def test_compile_hydrate_fallback_from_config(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context,
):
    """The hydrate_fallback config (env-settable) should define the HydrateFallback.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        clean_registration_context: Fresh registration context so the
            `_get_config` mock below is not masked by a cached config.
    """
    conf = rx.Config(
        app_name="testing",
        hydrate_fallback="tests.units.test_app._example_hydrate_fallback",
    )
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)

    app.add_page(lambda: rx.el.div("Index"), route="/")
    app._compile()

    app_root = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()
    assert 'from "$/utils/components/HydrateFallback";' in app_root
    assert "Fallback from config..." in _hydrate_fallback_module(web_dir).read_text()


def test_app_hydrate_fallback_takes_precedence_over_config(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """App.hydrate_fallback should win over the hydrate_fallback config."""
    conf = rx.Config(
        app_name="testing",
        hydrate_fallback="tests.units.test_app._example_hydrate_fallback",
    )
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)

    app.hydrate_fallback = rx.el.div("Fallback from app...")
    app.add_page(lambda: rx.el.div("Index"), route="/")
    app._compile()

    fallback_module = _hydrate_fallback_module(web_dir).read_text()
    assert "Fallback from app..." in fallback_module
    assert "Fallback from config..." not in fallback_module


def test_resolve_import_path_resolves_nested_attribute():
    """A dotted path should resolve to the attribute of its nested module."""
    from reflex_components_radix.themes.components.button import button

    from reflex.app import _resolve_import_path

    resolved = _resolve_import_path(
        "reflex_components_radix.themes.components.button.button"
    )

    assert resolved is button


def test_resolve_import_path_raises_for_missing_module():
    """An unresolvable path should raise (caller handles the failure)."""
    from reflex.app import _resolve_import_path

    with pytest.raises(ModuleNotFoundError):
        _resolve_import_path("nonexistent_module.does_not_exist")


def test_resolve_import_path_raises_for_single_segment():
    """A path without a dot should raise a descriptive error, not an opaque one."""
    from reflex.app import _resolve_import_path

    with pytest.raises(ValueError, match="expected a dotted"):
        _resolve_import_path("mymodule")


def test_component_from_import_path_resolves_callable():
    """A dotted path to a component callable should resolve to a component."""
    from reflex_components_core.base.fragment import Fragment
    from reflex_components_core.el.elements.typography import Div

    from reflex.app import _component_from_import_path

    component = _component_from_import_path(
        "tests.units.test_app._example_hydrate_fallback", "hydrate_fallback"
    )

    assert isinstance(component, Fragment)
    assert isinstance(component.children[0], Div)


def test_component_from_import_path_resolves_nested_module():
    """A multi-segment module path should resolve via importlib, not the top package."""
    from reflex_components_core.base.fragment import Fragment
    from reflex_components_radix.themes.components.button import Button

    from reflex.app import _component_from_import_path

    # The callable lives in a deeply nested module; ``__import__`` would have
    # returned the top-level package instead of this submodule.
    component = _component_from_import_path(
        "reflex_components_radix.themes.components.button.button",
        "extra_overlay_function",
    )

    assert isinstance(component, Fragment)
    assert isinstance(component.children[0], Button)


def test_component_from_import_path_invalid_returns_none(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """An unresolvable path should be logged and return None instead of raising."""
    from reflex.app import _component_from_import_path

    mocker.patch("reflex.compiler.utils.save_error", return_value="/tmp/error.log")

    component = _component_from_import_path(
        "nonexistent_module.does_not_exist", "hydrate_fallback"
    )

    assert component is None
    assert (
        len([
            r
            for r in caplog.records
            if r.name == "reflex.app" and r.levelno == logging.ERROR
        ])
        == 1
    )


def test_component_from_import_path_non_callable_returns_none(
    mocker: MockerFixture, caplog: pytest.LogCaptureFixture
):
    """A path resolving to a non-callable attribute should return None."""
    from reflex.app import _component_from_import_path

    mocker.patch("reflex.compiler.utils.save_error", return_value="/tmp/error.log")

    # ``reflex.constants`` is a module, not a callable returning a component.
    component = _component_from_import_path("reflex.constants", "hydrate_fallback")

    assert component is None
    assert (
        len([
            r
            for r in caplog.records
            if r.name == "reflex.app" and r.levelno == logging.ERROR
        ])
        == 1
    )


def test_compile_with_radix_component_auto_enables_radix_plugin(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """Using a Radix Themes component should enable the plugin with a warning."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    mock_deprecate = mocker.patch("reflex_base.utils.console.deprecate")

    app.add_page(lambda: rx.box("Index"), route="/")
    app.add_page(lambda: rx.el.div("404"), route=constants.Page404.SLUG)
    app._compile()

    root_stylesheet = (
        web_dir
        / constants.Dirs.STYLES
        / f"{constants.PageNames.STYLESHEET_ROOT}{constants.Ext.CSS}"
    ).read_text()
    app_root = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()

    assert "@radix-ui/themes/styles.css" in root_stylesheet
    assert 'RadixThemesTheme,{accentColor:"blue"' in app_root
    mock_deprecate.assert_called_once()
    assert (
        mock_deprecate.call_args.kwargs["feature_name"]
        == "Implicit Radix Themes enablement"
    )


def test_compile_with_legacy_app_theme_warns_and_enables_radix_plugin(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """``App(theme=...)`` should continue to work with a deprecation warning."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    mock_deprecate = mocker.patch("reflex_base.utils.console.deprecate")

    app.theme = rx.theme(accent_color="plum")
    app.add_page(lambda: rx.el.div("Index"), route="/")
    app.add_page(lambda: rx.el.div("404"), route=constants.Page404.SLUG)
    app._compile()

    root_stylesheet = (
        web_dir
        / constants.Dirs.STYLES
        / f"{constants.PageNames.STYLESHEET_ROOT}{constants.Ext.CSS}"
    ).read_text()
    app_root = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()

    assert "@radix-ui/themes/styles.css" in root_stylesheet
    assert 'RadixThemesTheme,{accentColor:"plum"' in app_root
    mock_deprecate.assert_called_once()
    assert mock_deprecate.call_args.kwargs["feature_name"] == "App(theme=...)"


def test_legacy_app_theme_wins_over_explicit_radix_plugin(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context,
):
    """Deprecated App.theme keeps working (and winning) until its removal.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        clean_registration_context: Fresh registration context so the
            `_get_config` mock below is not masked by a cached config.
    """
    conf = rx.Config(
        app_name="testing",
        plugins=[rx.plugins.RadixThemesPlugin(theme=rx.theme(accent_color="green"))],
    )
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    mock_deprecate = mocker.patch("reflex_base.utils.console.deprecate")

    app.theme = rx.theme(accent_color="plum")
    app.add_page(lambda: rx.el.div("Index"), route="/")
    app.add_page(lambda: rx.el.div("404"), route=constants.Page404.SLUG)
    app._compile()

    app_root = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()

    assert 'RadixThemesTheme,{accentColor:"plum"' in app_root
    assert 'RadixThemesTheme,{accentColor:"green"' not in app_root
    mock_deprecate.assert_called_once()
    assert mock_deprecate.call_args.kwargs["feature_name"] == "App(theme=...)"


def test_default_explicit_radix_plugin_adopts_legacy_app_theme(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """A bare RadixThemesPlugin() (default theme) should adopt deprecated App.theme."""
    conf = rx.Config(
        app_name="testing",
        plugins=[rx.plugins.RadixThemesPlugin()],
    )
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    mock_deprecate = mocker.patch("reflex_base.utils.console.deprecate")

    app.theme = rx.theme(accent_color="plum")
    app.add_page(lambda: rx.el.div("Index"), route="/")
    app.add_page(lambda: rx.el.div("404"), route=constants.Page404.SLUG)
    app._compile()

    app_root = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()

    assert 'RadixThemesTheme,{accentColor:"plum"' in app_root
    assert 'RadixThemesTheme,{accentColor:"blue"' not in app_root
    mock_deprecate.assert_called_once()
    assert mock_deprecate.call_args.kwargs["feature_name"] == "App(theme=...)"


def test_compile_writes_app_wrap_memo_components(
    compilable_app: tuple[App, Path],
    mocker,
) -> None:
    """App-wrap memo components mirror to their defining module's output file."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app

    app.add_page(rx.box("Index"), route="/")
    # A toaster the app configures is in the chain whether or not a toast is sent.
    app.toaster = rx.toast.provider()
    app._compile()

    # The overlay/toast app wraps are framework ``@memo`` functions, so they
    # mirror to their defining module under .web/app_components/ (rather than a
    # shared file). Their export must land in some mirrored module there.
    memo_sources = "\n".join(
        path.read_text()
        for path in (web_dir / constants.Dirs.APP_COMPONENTS).rglob(
            f"*{constants.Ext.JSX}"
        )
    )
    # Each overlay memo mirrors to its defining module, so its export carries a
    # per-module symbol derived from that module.
    overlay_symbol = memo_paths.mirrored_symbol(
        "DefaultOverlayComponents", default_overlay_component.__module__
    )
    toast_symbol = memo_paths.mirrored_symbol(
        "MemoizedToastProvider", _compile_app.__module__
    )
    assert f"const {overlay_symbol} = memo" in memo_sources
    assert f"const {toast_symbol} = memo" in memo_sources


def test_compile_dry_run_does_not_prune_or_write_manifest(
    compilable_app: tuple[App, Path],
    mocker,
) -> None:
    """A ``--dry`` compile must not delete memo files or rewrite the manifest."""
    from reflex.compiler import utils as compiler_utils

    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    app.add_page(rx.box("Index"), route="/")

    # Seed a stale memo file plus a manifest entry that a real compile would
    # prune (it is no longer emitted).
    stale_rel = f"{constants.Dirs.COMPONENTS_PATH}/Stale{constants.Ext.JSX}"
    stale = web_dir / stale_rel
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("// stale", encoding="utf-8")
    manifest = web_dir / compiler_utils._MEMO_MANIFEST_FILENAME
    manifest.write_text(json.dumps([stale_rel]), encoding="utf-8")
    manifest_before = manifest.read_text(encoding="utf-8")
    # A real compile removes a leftover ``utils/context.js`` (the module is now
    # emitted as ``.jsx``); a dry run must leave it alone too.
    stale_context = Path(compiler_utils.get_context_path()).with_suffix(
        constants.Ext.JS
    )
    stale_context.parent.mkdir(parents=True, exist_ok=True)
    stale_context.write_text("// stale", encoding="utf-8")

    app._compile(dry_run=True)

    assert stale.exists(), "dry run must not delete stale memo files"
    assert stale_context.exists(), "dry run must not delete the old context module"
    assert manifest.read_text(encoding="utf-8") == manifest_before, (
        "dry run must not rewrite the memo manifest"
    )


def test_compile_page_is_idempotent_for_component_state(
    compilable_app: tuple[App, Path],
    mocker,
) -> None:
    """Re-evaluating a stateful page in one process must not duplicate states.

    In prod, granian forks workers that re-run the stateful-pages marker after
    the parent process already compiled the page. Because ``ComponentState.create``
    mutates a process-global counter and registry, an unguarded re-evaluation
    creates a second set of dynamic state classes (the "2x states" bug).
    """
    import reflex.istate.dynamic as dynamic_mod

    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, _ = compilable_app

    class DupCounter(rx.ComponentState):
        count: int = 0

        @classmethod
        def get_component(cls, **props):
            return rx.el.div(**props)

    app.add_page(lambda: rx.vstack(DupCounter.create(), DupCounter.create()), route="/")
    route = next(iter(app._unevaluated_pages))

    # Parent process: full compile evaluates the page once.
    app._compile(dry_run=True)
    assert DupCounter._per_component_state_instance_count == 2

    # Forked worker: re-running the stateful-pages marker via _compile_page must
    # reuse the already-created state classes instead of creating new ones.
    app._compile_page(route, save_page=False)
    assert DupCounter._per_component_state_instance_count == 2
    assert not hasattr(dynamic_mod, "DupCounter_n3")

    # A save_page=True call for an already-compiled route must still leave the
    # component in _pages (the skip must honour the save_page contract) without
    # duplicating states.
    assert route in app._pages
    app._compile_page(route, save_page=True)
    assert route in app._pages
    assert DupCounter._per_component_state_instance_count == 2


def test_compile_writes_upload_files_provider_app_wrap(
    compilable_app: tuple[App, Path],
    mocker,
) -> None:
    """Upload pages emit the UploadFilesProvider app wrap into the app root."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app

    app.add_page(
        lambda: rx.upload.root(
            rx.vstack(
                rx.button("Select File"),
                rx.text("Drag and drop files here or click to select files"),
            ),
        ),
        route="/",
    )
    app._compile()

    root_js = web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    root_contents = root_js.read_text()

    assert "UploadFilesProvider" in root_contents


def test_stateful_app_wrap_is_memoized(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
) -> None:
    """Stateful app wraps compile into their own memo modules.

    The ``AppWrap`` function body also renders the ``StateProvider`` context
    provider, so a state hook hoisted into ``AppWrap`` can never resolve its
    context. The auto-memoize pass must extract state-bearing app wraps into
    their own memo components, which render below the provider in the React
    tree.
    """
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app

    class AppWrapState(State):
        banner: str = "hello"

    app.extra_app_wraps[50, "StatefulBanner"] = lambda _: rx.el.div(AppWrapState.banner)
    app.add_page(rx.box("Index"), route="/")
    app._compile()

    root_contents = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()
    app_wrap_fn = root_contents[root_contents.index("function AppWrap") :]
    # No state hooks may remain in the AppWrap function body.
    assert "useStateContext(" not in app_wrap_fn
    # The route children still flow through the (memoized) wrap chain, which
    # renders inside the state provider.
    assert "jsx(StateProvider" in app_wrap_fn
    assert "children" in app_wrap_fn[app_wrap_fn.index("jsx(StateProvider") :]

    # The extracted memo module carries the state hook instead.
    memo_dir = web_dir / constants.Dirs.COMPONENTS_PATH
    assert any(
        "useStateContext(" in memo_file.read_text()
        for memo_file in memo_dir.glob(f"*{constants.Ext.JSX}")
    )


def test_app_wrap_event_hook_requires_state_providers(mocker: MockerFixture) -> None:
    """App-root chain components with event triggers pull state/event providers.

    An error boundary given a handler pulls ``StateProvider`` and
    ``EventLoopProvider`` into the app root via the event-trigger app-wrap
    path. ``addEvents`` itself reaches its call sites through the
    module-level import — no ``useContext`` hoist.
    """
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app = App(theme=None, enable_state=False)
    app.app_wraps = {
        (55, "ErrorBoundary"): lambda stateful: Boundary.create(
            on_error=rx.console_log("caught")
        )
    }

    root_contents = compile_app_root_from_page_wraps(app, {})

    assert EVENT_LOOP_CONTEXT_HOOK not in root_contents
    assert "jsx(StateProvider" in root_contents
    assert "jsx(EventLoopProvider" in root_contents


def test_event_provider_app_wrap_order(mocker: MockerFixture) -> None:
    """StateProvider wraps EventLoopProvider, and both wrap AppWrap."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    page_ctx = compile_page_context_for_app_wraps(
        rx.button("ping", on_click=rx.console_log("ping"))
    )
    app = App(theme=None, enable_state=False)

    root_contents = compile_app_root_from_page_wraps(app, page_ctx.app_wrap_components)

    # The provider chain is rendered inside the ``AppWrap`` function body;
    # ``ReflexProviders`` references ``jsx(AppWrap, {}, children)`` earlier in
    # the file, so scope the search to the chain to avoid matching that.
    chain = root_contents[root_contents.index("function AppWrap({children})") :]
    state_index = chain.index("jsx(StateProvider")
    event_loop_index = chain.index("jsx(EventLoopProvider")
    children_index = chain.rindex("children")
    assert state_index < event_loop_index < children_index


ERROR_BOUNDARY_MEMO_HASH = re.compile(r"(?<=Errorboundary_errorboundary_)[0-9a-f]{32}")

# What every app root imports after the imports of its app wraps.
APP_ROOT_TEMPLATE_IMPORTS = [
    'import { defaultColorMode } from "$/utils/context";',
    "import { ThemeProvider } from '$/utils/react-theme';",
    "import { Layout as AppLayout } from './_document';",
    "import { Outlet } from 'react-router';",
    'import * as React from "react";',
    'import * as utils_context from "$/utils/context";',
    'import * as utils_context_registry from "$/utils/context-registry";',
    'import * as utils_state from "$/utils/state";',
    'import * as utils_refs from "$/utils/refs";',
]


def _imports(code: str) -> list[str]:
    """Get the import statements of a compiled module.

    Args:
        code: The source of the module.

    Returns:
        Its import statements in order, with the hash that names the error
        boundary memo replaced by a placeholder.
    """
    return [
        ERROR_BOUNDARY_MEMO_HASH.sub("<hash>", line)
        for line in code.splitlines()
        if line.startswith("import ")
    ]


def test_stateless_app_imports_no_backend_connection(mocker: MockerFixture) -> None:
    """An app without state imports neither the socket, the toaster nor the event runtime.

    Its root and context module load no utils/state.js, unless it renders a
    dynamic component; a toast call in a page adds the toaster, and the
    providers of its event loop, which run without utils/state.js.
    """
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    mocker.patch("reflex.compiler.compiler.is_prod_mode", return_value=True)
    app = App(theme=None, enable_state=False)
    stateless_root_template_imports = [
        line
        for line in APP_ROOT_TEMPLATE_IMPORTS
        if line != 'import * as utils_state from "$/utils/state";'
    ]

    assert _imports(
        compile_app_root_from_page_wraps(app, {}, dynamic_components=False)
    ) == [
        'import {Fragment,StrictMode,createElement as jsx,useEffect} from "react"',
        'import {ErrorBoundary} from "react-error-boundary"',
        'import {Link as ReactRouterLink} from "react-router"',
        *stateless_root_template_imports,
    ]
    # A dynamic component is evaluated with the event runtime on the window.
    assert _imports(
        compile_app_root_from_page_wraps(app, {}, dynamic_components=True)
    ) == [
        'import {Fragment,StrictMode,createElement as jsx,useEffect} from "react"',
        'import {ErrorBoundary} from "react-error-boundary"',
        'import {Link as ReactRouterLink} from "react-router"',
        *APP_ROOT_TEMPLATE_IMPORTS,
    ]
    assert _imports(_compile_contexts(None, None)) == [
        'import { useContext, useMemo, useState, createElement, useEffect } from "react"',
        'import { refs } from "$/utils/refs"',
        'import { useLocalEventLoop as useEventLoop } from "$/utils/event_loop"',
        (
            "import { ColorModeContext, UploadFilesContext, DispatchContext, "
            "EventLoopContext, StateStoreContext, registerApp, eventLoop } "
            'from "$/utils/context-registry"'
        ),
    ]

    toast_page = rx.el.button("Notify", on_click=rx.toast("Hello"))
    toast_symbol = memo_paths.mirrored_symbol(
        "MemoizedToastProvider", _compile_app.__module__
    )
    assert _imports(
        compile_app_root_from_page_wraps(
            app, collect_subtree_app_wraps(toast_page), dynamic_components=False
        )
    ) == [
        'import {Fragment,StrictMode,createElement as jsx,useEffect} from "react"',
        'import {EventLoopProvider,StateProvider} from "$/utils/context"',
        'import {ErrorBoundary} from "react-error-boundary"',
        'import {Link as ReactRouterLink} from "react-router"',
        f'import {{{toast_symbol}}} from "$/app_components/reflex/compiler/compiler"',
        *stateless_root_template_imports,
    ]


def test_a_page_imports_the_event_runtime_only_with_an_event_handler():
    """A page registers the ref of an element with an id without the event runtime."""
    quiet = rx.el.div(
        rx.el.section("Docs", id="docs"), rx.el.a("Pricing", href="/pricing")
    )
    assert _imports(compiler.compile_page("quiet", quiet)[1]) == [
        'import {useRegisteredRef} from "$/utils/refs"',
        'import {Link as ReactRouterLink} from "react-router"',
        'import {Fragment,createElement as jsx,useEffect} from "react"',
    ]
    handler = rx.el.button("Go", id="go", on_click=rx.redirect("/quiet"))
    assert _imports(compiler.compile_page("handler", handler)[1]) == [
        'import {useRegisteredRef} from "$/utils/refs"',
        'import {addEvents} from "$/utils/context"',
        'import {ReflexEvent,applyEventActions} from "$/utils/state"',
        'import {Fragment,createElement as jsx,useEffect} from "react"',
    ]


@pytest.mark.usefixtures("clean_registration_context")
def test_stateful_app_imports_the_backend_connection(mocker: MockerFixture) -> None:
    """An app with state imports the socket, and plain notices for the toaster.

    A toaster the app configures takes the place of the plain notices.
    """
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    mocker.patch("reflex.compiler.compiler.is_prod_mode", return_value=True)

    # The only state of the app, so that no handler sends a toast.
    class CountState(rx.State):
        count: int = 0

        @rx.event
        def increment(self):
            self.count += 1

    app = App(theme=None)
    app_wrap_imports = [
        'import {Fragment,StrictMode,createElement as jsx,useEffect} from "react"',
        'import {EventLoopProvider,StateProvider} from "$/utils/context"',
        (
            "import {Errorboundary_errorboundary_<hash>} "
            'from "$/utils/components/Errorboundary_errorboundary_<hash>"'
        ),
    ]
    overlay_symbol = memo_paths.mirrored_symbol(
        "DefaultOverlayComponents", default_overlay_component.__module__
    )
    overlay_import = f'import {{{overlay_symbol}}} from "$/app_components/reflex/app"'

    assert _imports(compile_app_root_from_page_wraps(app, {})) == [
        *app_wrap_imports,
        'import {refs} from "$/utils/refs"',
        'import plainToast from "$/utils/helpers/plain_toast"',
        overlay_import,
        *APP_ROOT_TEMPLATE_IMPORTS,
    ]
    assert _imports(_compile_contexts(app._state, None)) == [
        'import { useContext, useMemo, useState, createElement, useEffect } from "react"',
        'import { applyDelta, ReflexEvent } from "$/utils/state"',
        'import { refs } from "$/utils/refs"',
        'import { hydrateClientStorage, useEventLoop } from "$/utils/socket"',
        (
            "import { ColorModeContext, UploadFilesContext, DispatchContext, "
            "EventLoopContext, StateStoreContext, registerApp, eventLoop } "
            'from "$/utils/context-registry"'
        ),
    ]

    app.toaster = rx.toast.provider()
    toast_symbol = memo_paths.mirrored_symbol(
        "MemoizedToastProvider", _compile_app.__module__
    )
    assert _imports(compile_app_root_from_page_wraps(app, {})) == [
        *app_wrap_imports,
        f'import {{{toast_symbol}}} from "$/app_components/reflex/compiler/compiler"',
        overlay_import,
        *APP_ROOT_TEMPLATE_IMPORTS,
    ]


def test_minimal_static_app_wrap_omits_state_providers(
    mocker: MockerFixture,
) -> None:
    """An app-root chain with no event/state hooks avoids state providers."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app = App(theme=None, enable_state=False)
    app.app_wraps = {}
    app.extra_app_wraps = {}
    app.toaster = None

    root_contents = compile_app_root_from_page_wraps(app, {})

    assert EVENT_LOOP_CONTEXT_HOOK not in root_contents
    assert "jsx(StateProvider" not in root_contents
    assert "jsx(EventLoopProvider" not in root_contents


def test_sticky_badge_wrap_keeps_lower_priority_wrap_renderable(
    mocker: MockerFixture,
) -> None:
    """The badge and the lower-priority portal must be Fragment siblings.

    ``_app_root`` nests each lower-priority wrap inside the previous one, and
    the badge compiles to a memo that never reads ``props.children``. A wrap
    below it -- ``rx.data_editor`` registers its ``<div id="portal">`` at
    priority -1 -- would therefore be emitted into the app root but never
    reach the DOM, so the badge wrap has to keep it as a sibling.
    """
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app = App(theme=None, enable_state=False)
    app._setup_sticky_badge()
    app.extra_app_wraps[-1, "DataEditorPortal"] = lambda _: rx.el.div(id="portal")

    root_contents = compile_app_root_from_page_wraps(app, {})
    chain = root_contents[root_contents.index("function AppWrap({children})") :]
    badge_symbol = _find_mirrored_memo_symbol(chain, "MemoizedBadge")

    # Neither the badge nor the portal may become the other's parent.
    assert (
        f"jsx(Fragment,{{}},jsx({badge_symbol},{{}},),"
        'jsx("div",{id:"portal",ref:ref_portal},))'
    ) in chain


def test_event_triggers_collect_state_providers_via_var_app_wrap() -> None:
    """A component with event triggers collects ``StateProvider`` and
    ``EventLoopProvider`` into the page-level app_wrap registry through the
    Var-driven path attached to ``Hooks.EVENTS``.

    Uses the page-walk pipeline directly (not ``app._compile()``) so the
    assertion is robust against ``rx.State`` registration leaks between
    tests in this file.
    """
    component = rx.button("ping", on_click=rx.console_log("ping"))

    page_ctx = PageContext(name="page", route="/page", root_component=component)
    page_hooks = CompilerHooks(plugins=default_page_plugins(style=None))
    compile_ctx = CompileContext(pages=[], hooks=page_hooks)

    with compile_ctx, page_ctx:
        page_ctx.root_component = page_hooks.compile_component(
            page_ctx.root_component,
            page_context=page_ctx,
            compile_context=compile_ctx,
        )
        page_hooks.compile_page(page_ctx, compile_context=compile_ctx)

    keys = page_ctx.app_wrap_components.keys()
    # ``from_state`` priorities: StateProvider outer (100), EventLoopProvider
    # inner (90). Both must be present whenever a component carries event
    # triggers, since the ``useContext(EventLoopContext)`` hook hoisted at
    # ``AppWrap`` level requires both providers as React-tree ancestors.
    assert (100, "StateProvider") in keys
    assert (90, "EventLoopProvider") in keys


def test_no_event_triggers_omits_state_providers() -> None:
    """A static page with no event triggers does not pull state providers in.

    Validates that the migration is *conditional* — apps that don't use
    state machinery don't pay for unused providers in the app root.
    """
    component = rx.text("hello")

    page_ctx = PageContext(name="page", route="/page", root_component=component)
    page_hooks = CompilerHooks(plugins=default_page_plugins(style=None))
    compile_ctx = CompileContext(pages=[], hooks=page_hooks)

    with compile_ctx, page_ctx:
        page_ctx.root_component = page_hooks.compile_component(
            page_ctx.root_component,
            page_context=page_ctx,
            compile_context=compile_ctx,
        )
        page_hooks.compile_page(page_ctx, compile_context=compile_ctx)

    keys = page_ctx.app_wrap_components.keys()
    assert (100, "StateProvider") not in keys
    assert (90, "EventLoopProvider") not in keys


def test_compile_writes_upload_files_provider_via_var_app_wrap(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
) -> None:
    """A page that uses ``selected_files`` *without* an Upload component still
    pulls the UploadFilesProvider in via the Var-declared app_wrap path.
    """
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app

    app.add_page(
        lambda: rx.text(selected_files("custom-id").to_string()),
        route="/",
    )
    app._compile()

    root_js = web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    root_contents = root_js.read_text()
    assert "UploadFilesProvider" in root_contents


def test_selected_files_collects_upload_provider_without_upload_component() -> None:
    """``selected_files`` alone pulls in UploadFilesProvider."""
    page_ctx = compile_page_context_for_app_wraps(
        rx.text(selected_files("custom-id").to_string())
    )

    assert (5, "UploadFilesProvider") in page_ctx.app_wrap_components
    assert (100, "StateProvider") not in page_ctx.app_wrap_components
    assert (90, "EventLoopProvider") not in page_ctx.app_wrap_components


def test_no_upload_usage_omits_upload_provider() -> None:
    """A page that never references upload Vars omits ``UploadFilesProvider``.

    The provider rides only on ``selected_files`` / ``upload_files`` Var data
    (or an ``Upload`` component). A page that uses state and events but no
    upload must not pull it into the registry — the complement of
    :func:`test_selected_files_collects_upload_provider_without_upload_component`.
    """
    page_ctx = compile_page_context_for_app_wraps(
        rx.button("ping", on_click=rx.console_log("ping"))
    )
    keys = page_ctx.app_wrap_components.keys()

    # Event triggers pull in the state/event providers...
    assert (100, "StateProvider") in keys
    assert (90, "EventLoopProvider") in keys
    # ...but nothing references upload, so its provider stays out.
    assert (5, "UploadFilesProvider") not in keys


def test_upload_root_collects_upload_and_event_providers() -> None:
    """Upload root requires both upload context and event-loop providers."""
    page_ctx = compile_page_context_for_app_wraps(
        rx.upload.root(rx.button("Select file"))
    )

    assert (5, "UploadFilesProvider") in page_ctx.app_wrap_components
    assert (100, "StateProvider") in page_ctx.app_wrap_components
    assert (90, "EventLoopProvider") in page_ctx.app_wrap_components


def test_memo_body_collects_app_wraps_from_nested_children() -> None:
    """A page reaches the app wraps buried inside an ``@rx.memo`` body.

    The body compiles into its own module and never enters the page tree, so
    the wrapper standing in for it has to report what the body requires --
    otherwise an upload (or any other provider-backed component) inside a memo
    silently loses its provider.
    """

    @rx.memo
    def memoized_upload() -> Component:
        return rx.box(rx.upload.root(rx.button("Select file")))

    page_ctx = compile_page_context_for_app_wraps(rx.box(memoized_upload()))

    assert (5, "UploadFilesProvider") in page_ctx.app_wrap_components


def test_recursive_memo_body_app_wraps_compile(
    compilable_app: tuple[App, Path],
) -> None:
    """A self-referencing memo body compiles and still surfaces its providers.

    The memoize pass hashes a memo call site through ``_component_artifacts``,
    which asks it for its app wraps. On a memo whose body holds an instance of
    itself that walk has to terminate -- it blew the stack here before, and the
    Playwright memo suite was the only thing that caught it.
    """
    app, web_dir = compilable_app

    class TreeState(rx.State):
        nodes: list[int] = [1, 2]

    @rx.memo
    def tree_node(items: rx.Var[list[int]]) -> Component:
        return rx.box(
            rx.foreach(items, lambda _item: tree_node(items=items)),
            rx.upload(rx.button("pick"), id="in-recursive-memo"),
        )

    app.add_page(lambda: rx.box(tree_node(items=TreeState.nodes)), route="/tree")
    app._compile()

    app_root = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()
    assert "UploadFilesProvider" in app_root


@pytest.mark.parametrize(
    "react_strict_mode",
    [True, False],
)
def test_app_wrap_priority(
    react_strict_mode: bool,
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context,
):
    """Test that the app wrap components are wrapped in the correct order.

    Args:
        react_strict_mode: Whether to use React Strict Mode.
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        clean_registration_context: Fresh registration context so the
            `_get_config` mock below is not masked by a cached config.
    """
    conf = rx.Config(app_name="testing", react_strict_mode=react_strict_mode)
    mocker.patch("reflex_base.config._get_config", return_value=conf)

    app, web_dir = compilable_app

    class Fragment1(Component):
        tag = "Fragment1"

        def _get_app_wrap_components(self) -> dict[tuple[int, str], Component]:  # pyright: ignore [reportIncompatibleMethodOverride]
            return {(99, "Box"): rx.box()}

    class Fragment2(Component):
        tag = "Fragment2"

        def _get_app_wrap_components(self) -> dict[tuple[int, str], Component]:  # pyright: ignore [reportIncompatibleMethodOverride]
            return {(50, "Text"): rx.text()}

    class Fragment3(Component):
        tag = "Fragment3"

        def _get_app_wrap_components(self) -> dict[tuple[int, str], Component]:  # pyright: ignore [reportIncompatibleMethodOverride]
            return {(10, "Fragment2"): Fragment2.create()}

    def page():
        return Fragment1.create(Fragment3.create())

    app.add_page(page)
    # A toaster the app configures is in the chain whether or not a toast is sent.
    app.toaster = rx.toast.provider()
    app._compile()
    app_js_contents = (
        web_dir / constants.Dirs.PAGES / constants.PageNames.APP_ROOT
    ).read_text()
    # AppWrap renders the priority-ordered chain inside its body.
    # ``addEvents`` is reached via module-level import so the events hook
    # block is empty.
    function_app_definition = app_js_contents[
        app_js_contents.index("function AppWrap") : app_js_contents.index(
            "export function Layout"
        )
    ].strip()
    error_boundary_tag = _find_error_boundary_memo_tag(function_app_definition)
    toast_provider_tag = _find_mirrored_memo_symbol(
        function_app_definition, "MemoizedToastProvider"
    )
    overlay_tag = _find_mirrored_memo_symbol(
        function_app_definition, "DefaultOverlayComponents"
    )
    expected = (
        "function AppWrap({children}) {\n\n"
        "return ("
        + ("jsx(StrictMode,{}," if react_strict_mode else "")
        + "jsx(StateProvider,{},"
        + "jsx(RadixThemesBox,{},"
        + "jsx(EventLoopProvider,{},"
        + f"jsx({error_boundary_tag},{{}},"
        # ErrorBoundary memoized: on_error trigger -> own memo module.
        + 'jsx(RadixThemesText,{as:"p"},'
        + "jsx(RadixThemesColorModeProvider,{},"
        + "jsx(Fragment,{},"
        + f"jsx({toast_provider_tag},{{}},),"
        + "jsx(Fragment2,{},"
        + "jsx(Fragment,{},"
        + f"jsx({overlay_tag},{{}},),"
        + "jsx(Fragment,{},"
        + "children"
        + "))))))))))"
        + (")" if react_strict_mode else "")
        + ")\n}"
    )
    assert expected.split(",") == function_app_definition.split(",")


def test_get_frontend_packages_maps_subpath_imports_to_installable_package_names(
    mocker: MockerFixture,
):
    """Subpath imports should install the base npm package."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex.app.get_config", return_value=conf)
    install_frontend_packages = mocker.patch(
        "reflex.app.js_runtimes.install_frontend_packages"
    )

    app = App(theme=None)
    app._get_frontend_packages({
        "react-map-gl/maplibre": {ImportVar(tag="Map")},
        "@scope/pkg/subpath": {ImportVar(tag="Widget")},
        "react": {ImportVar(tag="useEffect")},
    })

    install_set, _ = install_frontend_packages.call_args.args
    assert "react-map-gl" in install_set
    assert "@scope/pkg" in install_set
    assert "react-map-gl/maplibre" not in install_set
    assert "@scope/pkg/subpath" not in install_set


def test_get_frontend_packages_keeps_https_imports_unchanged(
    mocker: MockerFixture,
):
    """URL-based imports should be passed through unchanged."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex.app.get_config", return_value=conf)
    install_frontend_packages = mocker.patch(
        "reflex.app.js_runtimes.install_frontend_packages"
    )

    app = App(theme=None)
    app._get_frontend_packages({
        "https://cdn.skypack.dev/some-lib": {ImportVar(tag="SomeTag")}
    })

    install_set, _ = install_frontend_packages.call_args.args
    assert "https://cdn.skypack.dev/some-lib" in install_set
    assert "https:" not in install_set


def test_get_frontend_packages_maps_versioned_subpath_imports_to_pinned_base(
    mocker: MockerFixture,
):
    """Versioned subpath imports should install the base package with its version."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex.app.get_config", return_value=conf)
    install_frontend_packages = mocker.patch(
        "reflex.app.js_runtimes.install_frontend_packages"
    )

    app = App(theme=None)
    app._get_frontend_packages({
        "react-map-gl@1.0.0/maplibre": {ImportVar(tag="Map")},
        "@scope/pkg@2.0.0/subpath": {ImportVar(tag="Widget")},
    })

    install_set, _ = install_frontend_packages.call_args.args
    assert "react-map-gl@1.0.0" in install_set
    assert "@scope/pkg@2.0.0" in install_set
    assert "react-map-gl@1.0.0/maplibre" not in install_set
    assert "@scope/pkg@2.0.0/subpath" not in install_set


def test_get_frontend_packages_installs_the_package_of_pinned_subpaths(
    mocker: MockerFixture,
):
    """Imports of subpaths of a pinned package install the package once, pinned."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex.app.get_config", return_value=conf)
    install_frontend_packages = mocker.patch(
        "reflex.app.js_runtimes.install_frontend_packages"
    )

    App(theme=None)._get_frontend_packages({
        "@ui-sdk/react@0.1.0-beta.17/tabs": {ImportVar(tag="Tabs")},
        "@ui-sdk/react@0.1.0-beta.17/dialog": {ImportVar(tag="Dialog")},
        "@ui-sdk/core@0.1.0-beta.17": {ImportVar(tag=None, render=False)},
    })

    install_set, _ = install_frontend_packages.call_args.args
    assert install_set == {"@ui-sdk/react@0.1.0-beta.17", "@ui-sdk/core@0.1.0-beta.17"}


def test_get_frontend_packages_keeps_local_and_git_specifiers_intact(
    mocker: MockerFixture,
):
    """Location specifiers must reach the package manager unmodified.

    Local paths, ``file:`` URLs and git references contain slashes that are
    part of the location, not a package subpath, so they must not be
    truncated at the first slash (reflex-dev/reflex#7117).
    """
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex.app.get_config", return_value=conf)
    install_frontend_packages = mocker.patch(
        "reflex.app.js_runtimes.install_frontend_packages"
    )

    specifiers = [
        "@masenf/hello-react@../hello-react",
        "@masenf/hello-react@../hello-react.tgz",
        "@masenf/hello-react@./vendor/hello-react",
        "@masenf/hello-react@/opt/hello-react",
        "@masenf/hello-react@~/hello-react",
        "@masenf/hello-react@file:../hello-react",
        "@masenf/hello-react@github:masenf/hello-react",
        "@masenf/hello-react@masenf/hello-react#main",
        "local-pkg@../local-pkg",
    ]

    app = App(theme=None)
    app._get_frontend_packages({
        specifier: {ImportVar(tag="Counter")} for specifier in specifiers
    })

    install_set, _ = install_frontend_packages.call_args.args
    assert install_set == set(specifiers)


def test_get_frontend_packages_maps_subpath_of_local_package_to_its_specifier(
    mocker: MockerFixture,
):
    """A subpath import of a locally sourced package installs the local package once."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex.app.get_config", return_value=conf)
    install_frontend_packages = mocker.patch(
        "reflex.app.js_runtimes.install_frontend_packages"
    )

    app = App(theme=None)
    app._get_frontend_packages({
        "@masenf/hello-react@../hello-react": {ImportVar(tag="Counter")},
        "@masenf/hello-react/dist/style.css": {ImportVar(tag="")},
    })

    install_set, _ = install_frontend_packages.call_args.args
    assert install_set == {"@masenf/hello-react@../hello-react"}


def test_get_frontend_packages_maps_scoped_subpath_import_of_local_package(
    mocker: MockerFixture,
):
    """A library subpath pinned to a local path installs the base package."""
    conf = rx.Config(app_name="testing")
    mocker.patch("reflex.app.get_config", return_value=conf)
    install_frontend_packages = mocker.patch(
        "reflex.app.js_runtimes.install_frontend_packages"
    )

    app = App(theme=None)
    app._get_frontend_packages({
        "@scope/pkg/subpath@../pkg": {ImportVar(tag="Widget")},
    })

    install_set, _ = install_frontend_packages.call_args.args
    assert install_set == {"@scope/pkg@../pkg"}


def test_app_state_determination():
    """Test that the stateless status of an app is determined correctly."""
    a1 = App()
    assert a1._state is not None

    with RegistrationContext.get().fork():
        a2 = App(enable_state=False)
    assert a2._state is None


async def test_setup_event_processor_passes_blocking_threshold(
    monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    """Forward the app config threshold to its event processor."""
    app = App()
    config = rx.Config(app_name="blockingthreshold", event_loop_blocking_threshold=0.35)
    mocker.patch("reflex.app.get_config", return_value=config)
    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.PROD.value)

    async with app._setup_event_processor():
        assert app.event_processor.event_loop_blocking_threshold == pytest.approx(0.35)


def test_raise_on_state():
    """Test that the state is set."""
    # state kwargs is deprecated, we just make sure the app is created anyway.
    app = App(_state=State)
    assert app._state is not None
    assert issubclass(app._state, State)


def test_call_app():
    """Test that the app can be called."""
    app = App()
    app._compile = unittest.mock.Mock()
    api = app()
    assert isinstance(api, _RootMiddleware)
    assert isinstance(api.app, CORSMiddleware)
    assert isinstance(api.app.app, SessionMiddleware)
    assert api.app.app.app is app._api


class _GateMiddleware(Middleware):
    """A middleware a plugin installs from post_compile."""

    async def preprocess(self, app: App, state: BaseState, event: Event) -> None:
        """Let every event through.

        Args:
            app: The app.
            state: The state.
            event: The event.
        """


@dataclasses.dataclass
class _GatePlugin(Plugin):
    """Installs a middleware and a route from post_compile, failing its first calls."""

    failures: int = 0
    calls: int = 0

    def post_compile(self, **context: Unpack[PostCompileContext]) -> None:
        """Install the gate, unless this call is one of the configured failures.

        Args:
            context: The hook context.

        Raises:
            ValueError: While ``failures`` calls have not yet been made.
        """
        self.calls += 1
        if self.calls <= self.failures:
            msg = "misconfigured"
            raise ValueError(msg)
        app = context["app"]
        assert app._api is not None
        app.add_middleware(_GateMiddleware())
        app._api.add_route("/_gate", ping, methods=["GET"])


def _app_with_plugins(mocker: MockerFixture, *plugins: Plugin) -> App:
    """Create an app whose config lists the given plugins.

    Args:
        mocker: The pytest-mock fixture.
        plugins: The plugins to configure.

    Returns:
        An app with ``_compile`` mocked out.
    """
    conf = rx.Config(app_name="testing", plugins=list(plugins))
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app = App()
    app._compile = unittest.mock.Mock()
    return app


def _plugin_mutations(app: App) -> tuple[int, list[tuple[str, str]]]:
    """Summarize what plugin post_compile hooks added to the app.

    Args:
        app: The app.

    Returns:
        The number of gate middlewares, and the gate and upload routes in order.
    """
    assert app._api is not None
    return (
        sum(isinstance(middleware, _GateMiddleware) for middleware in app._middlewares),
        [
            (type(route).__name__, route.path)
            for route in app._api.routes
            if isinstance(route, (Mount, Route))
            and route.path in ("/_gate", "/_upload")
        ],
    )


@pytest.mark.usefixtures("upload_enabled")
def test_call_app_builds_asgi_app_once(mocker: MockerFixture):
    """A second call returns the first ASGI app, without compiling or running hooks.

    Compiling again without the hooks would leave plugins unaware of what the
    second compile found; running the hooks again would repeat what they add.
    """
    plugin = _GatePlugin()
    app = _app_with_plugins(mocker, plugin)
    compile_mock = mocker.patch.object(app, "_compile")

    first = app()
    second = app()

    assert second is first
    assert compile_mock.call_count == 1
    assert plugin.calls == 1
    assert _plugin_mutations(app) == (
        1,
        [("Route", "/_upload"), ("Mount", "/_upload"), ("Route", "/_gate")],
    )


@pytest.mark.usefixtures("upload_enabled")
def test_call_app_resumes_post_compile_after_failure(mocker: MockerFixture):
    """A hook that raised runs again; the hooks before it, the implicit one too, do not."""
    first_plugin = _GatePlugin()
    failing_plugin = _GatePlugin(failures=1)
    app = _app_with_plugins(mocker, first_plugin, failing_plugin)

    with pytest.raises(ValueError, match=r"^misconfigured$"):
        app()
    app()

    assert (first_plugin.calls, failing_plugin.calls) == (1, 2)
    assert _plugin_mutations(app) == (
        2,
        [
            ("Route", "/_upload"),
            ("Mount", "/_upload"),
            ("Route", "/_gate"),
            ("Route", "/_gate"),
        ],
    )


def _probe_worker_token_identity(app: App, redis: AsyncMock, sender: Connection):
    """Run the server startup path in a forked worker and report its identities and delta routing.

    Args:
        app: The application created before the fork.
        redis: The mock Redis connection carrying another worker's socket record.
        sender: The pipe used to report the worker's result.
    """

    async def probe():
        """Start event processing and publish a delta to the socket owner."""
        async with app._setup_event_processor():
            assert app.event_namespace is not None
            manager = app.event_namespace._token_manager
            assert isinstance(manager, RedisTokenManager)
            state_manager = app.state_manager
            assert isinstance(state_manager, StateManagerRedis)
            published = await manager.emit_lost_and_found(
                "client", StateUpdate(delta={"state": {"count": 1}})
            )
            sender.send((
                manager.instance_id,
                state_manager._instance_id,
                published,
                redis.publish.call_args.args if published else None,
            ))

    try:
        asyncio.run(probe())
    finally:
        sender.close()


@pytest.mark.skipif(
    "fork" not in multiprocessing.get_all_start_methods(),
    reason="Requires a server that forks after importing the app",
)
def test_forked_workers_publish_deltas_to_the_socket_owner():
    """Give forked workers distinct identities before routing backend deltas.

    Each worker's state manager also gets its own identity, by which the other
    workers tell its redis lock waiters from theirs.
    """
    app = App()
    state_manager = app._state_manager = StateManagerRedis(redis=mock_redis())
    supervisor_state_manager_id = state_manager._instance_id
    redis = AsyncMock()
    manager = RedisTokenManager(redis)
    assert app.event_namespace is not None
    app.event_namespace._token_manager = manager
    owner_id = manager.instance_id
    redis.get.return_value = pickle.dumps(
        SocketRecord(instance_id=owner_id, sid="remote")
    )
    workers = multiprocessing.get_context("fork")
    worker_ids = set()
    worker_state_manager_ids = {supervisor_state_manager_id}

    for _ in range(2):
        receiver, sender = workers.Pipe(duplex=False)
        process = workers.Process(  # pyright: ignore[reportAttributeAccessIssue]
            target=_probe_worker_token_identity, args=(app, redis, sender)
        )
        process.start()
        sender.close()
        try:
            assert receiver.poll(10), "The forked worker did not report a result"
            worker_id, state_manager_id, published, publish_args = receiver.recv()
            process.join(timeout=10)
            assert process.exitcode == 0
            assert published, "A live socket owned by another worker was discarded"
            assert worker_id != owner_id
            assert worker_id not in worker_ids
            worker_ids.add(worker_id)
            assert state_manager_id not in worker_state_manager_ids
            worker_state_manager_ids.add(state_manager_id)
            assert publish_args[0] == f"channel:token_manager_lost_and_found_{owner_id}"
            record = pickle.loads(publish_args[1])
            assert record.token == "client"
            assert record.update.delta == {"state": {"count": 1}}
        finally:
            receiver.close()
            if process.is_alive():
                process.terminate()
                process.join(timeout=10)
            process.close()

    assert manager.instance_id == owner_id
    assert state_manager._instance_id == supervisor_state_manager_id


@pytest.fixture
def upload_enabled(monkeypatch):
    """Fixture that enables Upload and cleans up afterward."""
    from reflex_components_core.core.upload import Upload

    monkeypatch.setattr(Upload, "is_used", True)
    yield
    monkeypatch.setattr(Upload, "is_used", False)


@pytest.mark.parametrize("dry_run", [False, True])
def test_frontend_compile_runs_post_frontend_compile_unless_dry(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context: RegistrationContext,
    dry_run: bool,
):
    """A frontend compile tells plugins it evaluated every page, unless a dry run.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        clean_registration_context: Fresh registration context, entered after the
            app's, so the `_get_config` mock below is not masked by a cached config.
        dry_run: Whether the compile is a dry run.
    """
    plugin = rx.plugins.Plugin()
    post_frontend_compile = mocker.patch.object(plugin, "post_frontend_compile")
    conf = rx.Config(app_name="testing", plugins=[plugin])
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)

    app._compile(dry_run=dry_run)

    assert post_frontend_compile.call_args_list == (
        [] if dry_run else [mocker.call(app=app)]
    )


@pytest.mark.usefixtures("clean_registration_context")
def test_the_implicit_upload_plugin_runs_before_configured_plugins(
    mocker: MockerFixture,
):
    """The upload route precedes any route a configured plugin adds.

    Args:
        mocker: pytest mocker object.
    """
    from reflex_components_core.plugin import _ImplicitUploadPlugin

    sitemap = rx.plugins.SitemapPlugin()
    conf = rx.Config(app_name="testing", plugins=[sitemap])
    mocker.patch("reflex_base.config._get_config", return_value=conf)

    assert App._lifecycle_plugins() == [_ImplicitUploadPlugin(), sitemap]


@pytest.mark.parametrize(
    ("used_in", "dry_run", "stale_marker", "marked"),
    [
        (None, False, True, False),
        ("app_wrap", False, False, True),
        ("initial_state", False, False, True),
        (None, True, True, True),
    ],
    ids=[
        "no-uploads-drops-the-stale-marker",
        "upload-in-an-app-wrap",
        "upload-in-the-initial-state",
        "dry-run",
    ],
)
def test_frontend_compile_records_uploads_for_a_backend_start(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    used_in: str | None,
    dry_run: bool,
    stale_marker: bool,
    marked: bool,
):
    """The upload marker follows what the last frontend compile built.

    That includes the app wraps and the initial state, which a backend start
    that builds no frontend never sees.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        monkeypatch: pytest monkeypatch object.
        clean_registration_context: Fresh registration context, entered after the
            app's, so the `_get_config` mock below is not masked by a cached config.
        used_in: The part of the frontend that uses uploads, if any.
        dry_run: Whether the compile is a dry run.
        stale_marker: Whether an earlier compile left the upload marker.
        marked: Whether the upload marker exists after the compile.
    """
    from reflex_components_core.core.upload import Upload

    from reflex.compiler import utils as compiler_utils

    conf = rx.Config(app_name="testing")
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    monkeypatch.setenv("REFLEX_WEB_WORKDIR", str(web_dir))
    monkeypatch.setattr(Upload, "is_used", False)
    marker = web_dir / constants.Dirs.BACKEND / constants.Dirs.UPLOAD_IS_USED
    if stale_marker:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()
    if used_in == "app_wrap":
        app.extra_app_wraps[10, "Uploader"] = lambda _: rx.upload(id="upload")
    serialized = []
    if used_in == "initial_state":
        compile_initial_state = compiler_utils._compile_initial_state

        def initial_state_using_uploads(*args, **kwargs):
            """Serialize the initial state as one whose computed var builds an upload URL.

            Args:
                *args: The serializer's arguments.
                **kwargs: The serializer's keyword arguments.

            Returns:
                The serialized initial state.
            """
            rx.get_upload_url("avatar.png")
            serialized.append(True)
            return compile_initial_state(*args, **kwargs)

        mocker.patch.object(
            compiler_utils,
            "_compile_initial_state",
            side_effect=initial_state_using_uploads,
        )

    app._compile(dry_run=dry_run)

    assert serialized == ([True] if used_in == "initial_state" else [])
    assert marker.exists() is marked


def test_frontend_compile_refuses_an_upload_in_an_app_wrap_with_uploads_disabled(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
):
    """An ``rx.upload`` built only by an app wrap still meets a disabled UploadPlugin.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        monkeypatch: pytest monkeypatch object.
        clean_registration_context: Fresh registration context, entered after the
            app's, so the `_get_config` mock below is not masked by a cached config.
    """
    from reflex_components_core.core.upload import Upload

    conf = rx.Config(app_name="testing", disable_plugins=[rx.plugins.UploadPlugin])
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    monkeypatch.setattr(Upload, "is_used", False)
    app.extra_app_wraps[10, "Uploader"] = lambda _: rx.upload(id="upload")

    with pytest.raises(exceptions.ConfigError) as error:
        app._compile()

    assert str(error.value) == (
        "rx.upload needs the upload endpoint, /_upload, but UploadPlugin is in "
        "disable_plugins. Remove the rx.upload call, or remove UploadPlugin from "
        "disable_plugins."
    )


@pytest.mark.parametrize(
    "plugins",
    [[], [rx.plugins.UploadPlugin()]],
    ids=["implicit-upload-plugin", "configured-upload-plugin"],
)
@pytest.mark.usefixtures("upload_enabled", "clean_registration_context")
def test_calling_the_app_serves_upload_once_through_the_upload_plugin(
    tmp_path: Path, mocker: MockerFixture, plugins: list[Plugin]
):
    """An app that uses uploads serves the endpoint once, configured plugin or not.

    Args:
        tmp_path: The directory the app runs in.
        mocker: pytest mocker object.
        plugins: The configured plugins.
    """
    from starlette.routing import Mount, Route

    conf = rx.Config(app_name="testing", plugins=plugins)
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    with chdir(tmp_path):
        app = App()
        app._compile = unittest.mock.Mock()
        app()

    assert app._api is not None
    upload_path = str(constants.Endpoint.UPLOAD)
    assert [
        (type(route).__name__, route.name)
        for route in app._api.routes
        if isinstance(route, (Mount, Route)) and route.path == upload_path
    ] == [("Route", "upload_file"), ("Mount", "uploaded_files")]


def test_app_state_manager():
    app = App(enable_state=False)
    with pytest.raises(ValueError):
        app.state_manager
    app._enable_state()
    assert app.state_manager is not None
    assert isinstance(
        app.state_manager, (StateManagerMemory, StateManagerDisk, StateManagerRedis)
    )


def test_generate_component():
    def index():
        return rx.box("Index")

    def index_mismatch():
        return rx.match(
            1,
            (1, rx.box("Index")),
            (2, "About"),
            "Bar",
        )

    comp = App._generate_component(index)
    assert isinstance(comp, Component)

    with pytest.raises(exceptions.MatchTypeError):
        App._generate_component(index_mismatch)


def test_add_page_component_returning_tuple():
    """Test that a component or render method returning a
    tuple is unpacked in a Fragment.
    """
    app = App()

    def index():
        return rx.text("first"), rx.text("second")

    def page2():
        return (rx.text("third"),)

    app.add_page(index)
    app.add_page(page2)

    app._compile_page("index")
    app._compile_page("page2")

    fragment_wrapper = app._pages["index"].children[0]
    assert isinstance(fragment_wrapper, Fragment)
    first_text = fragment_wrapper.children[0]
    assert isinstance(first_text, Text)
    assert isinstance(first_text.children[0], Bare)
    assert str(first_text.children[0].contents) == '"first"'
    second_text = fragment_wrapper.children[1]
    assert isinstance(second_text, Text)
    assert isinstance(second_text.children[0], Bare)
    assert str(second_text.children[0].contents) == '"second"'

    # Test page with trailing comma.
    page2_fragment_wrapper = app._pages["page2"].children[0]
    assert isinstance(page2_fragment_wrapper, Fragment)
    third_text = page2_fragment_wrapper.children[0]
    assert isinstance(third_text, Text)
    assert isinstance(third_text.children[0], Bare)
    assert str(third_text.children[0].contents) == '"third"'


def test_app_with_valid_var_dependencies(compilable_app: tuple[App, Path]):
    app, _ = compilable_app

    class ValidDepState(BaseState):
        base: int = 0
        _backend: int = 0

        @computed_var()
        def foo(self) -> str:
            return "foo"

        @computed_var(deps=["_backend", "base", foo])
        def bar(self) -> str:
            return "bar"

    class Child1(ValidDepState):
        @computed_var(deps=["base", ValidDepState.bar])
        def other(self) -> str:
            return "other"

    class Child2(ValidDepState):
        @computed_var(deps=["base", Child1.other])
        def other(self) -> str:
            return "other"

    app._state = ValidDepState
    app._compile()


def test_app_with_invalid_var_dependencies(compilable_app: tuple[App, Path]):
    app, _ = compilable_app

    class InvalidDepState(BaseState):
        @computed_var(deps=["foolksjdf"])
        def bar(self) -> str:
            return "bar"

    app._state = InvalidDepState
    with pytest.raises(exceptions.VarDependencyError):
        app._compile()


# Test custom exception handlers


def valid_custom_handler(exception: Exception, logger: str = "test"):
    print("Custom Backend Exception")
    print(exception)


def custom_exception_handler_with_wrong_arg_order(
    logger: str,
    exception: Exception,  # Should be first
):
    print("Custom Backend Exception")
    print(exception)


def custom_exception_handler_with_wrong_argspec(
    exception: str,  # Should be Exception
):
    print("Custom Backend Exception")
    print(exception)


class DummyExceptionHandler:
    """Dummy exception handler class."""

    def handle(self, exception: Exception):
        """Handle the exception.

        Args:
            exception: The exception.

        """
        print("Custom Backend Exception")
        print(exception)


custom_exception_handlers = {
    "lambda": lambda exception: print("Custom Exception Handler", exception),
    "wrong_argspec": custom_exception_handler_with_wrong_argspec,
    "wrong_arg_order": custom_exception_handler_with_wrong_arg_order,
    "valid": valid_custom_handler,
    "partial": functools.partial(valid_custom_handler, logger="test"),
    "method": DummyExceptionHandler().handle,
}


class CustomAppError(Exception):
    """An exception class defined outside reflex.app."""


def custom_exception_handler_with_custom_error(exception: CustomAppError):
    """Custom exception handler annotated with an application exception.

    Args:
        exception: The exception to handle.
    """
    print("Custom Backend Exception")
    print(exception)


def test_exception_handler_annotation_resolves_outside_reflex_app():
    """String annotations resolve in the handler's module, not reflex.app."""
    rx.App(
        # A narrower annotation than ``Exception`` is the case under test.
        frontend_exception_handler=custom_exception_handler_with_custom_error,  # pyright: ignore[reportArgumentType]
        backend_exception_handler=custom_exception_handler_with_custom_error,  # pyright: ignore[reportArgumentType]
    )


class ClassBasedDecorator:
    """Decorator that keeps ``__wrapped__`` on itself and forwards through ``__call__``."""

    def __init__(self, fn):
        """Mirror the function's metadata onto the decorator instance.

        Args:
            fn: The function to wrap.
        """
        functools.update_wrapper(self, fn)

    def __call__(self, *args, **kwargs):
        """Call the wrapped function.

        Args:
            *args: Positional arguments for the wrapped function.
            **kwargs: Keyword arguments for the wrapped function.

        Returns:
            The value returned by the wrapped function.
        """
        return self.__wrapped__(*args, **kwargs)  # pyright: ignore[reportAttributeAccessIssue]


class ClassCustomExceptionHandler:
    """Handler provided as a class instead of a function or an instance."""

    def __call__(self, exception: CustomAppError):
        """Handle the exception.

        Args:
            exception: The exception to handle.
        """
        print("Custom Backend Exception")
        print(exception)


def test_exception_handler_unwraps_class_based_decorator():
    """A decorator instance forwards to its function through ``__wrapped__``."""
    handler = ClassBasedDecorator(custom_exception_handler_with_custom_error)
    rx.App(frontend_exception_handler=handler, backend_exception_handler=handler)


def test_exception_handler_rejects_class():
    """A class is rejected because its signature is the one of its constructor."""
    with pytest.raises(ValueError, match="does not take the required argument"):
        rx.App(frontend_exception_handler=ClassCustomExceptionHandler)  # pyright: ignore[reportArgumentType] - the class itself is the case under test


@logged
def decorated_custom_exception_handler(exception: CustomAppError):
    """Handler decorated in another module.

    Args:
        exception: The exception to handle.
    """
    print("Custom Backend Exception")
    print(exception)


def quoted_custom_exception_handler(exception: "CustomAppError"):  # noqa: UP037  # the quotes are the case under test
    """Handler with an explicitly quoted forward reference.

    Args:
        exception: The exception to handle.
    """
    print("Custom Backend Exception")
    print(exception)


class CallableCustomExceptionHandler:
    """Handler provided as a callable instance."""

    def __call__(self, exception: CustomAppError):
        """Handle the exception.

        Args:
            exception: The exception to handle.
        """
        print("Custom Backend Exception")
        print(exception)


class DecoratedCallableCustomExceptionHandler:
    """Handler provided as a callable instance whose ``__call__`` is decorated."""

    @logged
    def __call__(self, exception: CustomAppError):
        """Handle the exception.

        Args:
            exception: The exception to handle.
        """
        print("Custom Backend Exception")
        print(exception)


@pytest.mark.parametrize(
    "handler_fn",
    [
        pytest.param(decorated_custom_exception_handler, id="decorated"),
        pytest.param(quoted_custom_exception_handler, id="quoted"),
        pytest.param(CallableCustomExceptionHandler(), id="callable_instance"),
        pytest.param(
            DecoratedCallableCustomExceptionHandler(),
            id="decorated_callable_instance",
        ),
    ],
)
def test_exception_handler_annotation_resolves_in_handler_module(handler_fn):
    """Annotations resolve for decorated, quoted and callable-instance handlers.

    Args:
        handler_fn: The exception handler to validate.
    """
    rx.App(frontend_exception_handler=handler_fn, backend_exception_handler=handler_fn)


def backend_exception_handler_with_invalid_string_return_annotation(
    exception: CustomAppError,
) -> int:
    """Backend handler whose string return annotation resolves to an invalid type.

    Args:
        exception: The exception to handle.

    Returns:
        int: The wrong return type.
    """
    print("Custom Backend Exception")
    print(exception)
    return 0


class BackendCallableExceptionHandlerWithStringReturnAnnotation:
    """Backend handler whose decorated ``__call__`` has a string return annotation."""

    @logged
    def __call__(self, exception: CustomAppError) -> EventSpec | None:
        """Handle the exception.

        Args:
            exception: The exception to handle.
        """
        print("Custom Backend Exception")
        print(exception)


def test_backend_exception_handler_return_annotation_is_resolved():
    """A string return annotation is resolved before it is validated."""
    rx.App(
        backend_exception_handler=BackendCallableExceptionHandlerWithStringReturnAnnotation()
    )


def test_backend_exception_handler_rejects_invalid_resolved_return_annotation():
    """An invalid return annotation is rejected after resolution."""
    # An ``int`` return type is the case under test.
    handler = backend_exception_handler_with_invalid_string_return_annotation
    with pytest.raises(ValueError, match="has the wrong return type"):
        rx.App(backend_exception_handler=handler)  # pyright: ignore[reportArgumentType]


def frontend_handler_with_type_checking_only_return(
    exception: Exception,
) -> TypeCheckingOnlyError | None:
    """Frontend handler whose return annotation is defined only for type checkers.

    Args:
        exception: The exception to handle.
    """
    print(exception)


def frontend_handler_with_type_checking_only_exception(
    exception: TypeCheckingOnlyError,
):
    """Frontend handler whose exception annotation is defined only for type checkers.

    Args:
        exception: The exception to handle.
    """
    print(exception)


def test_exception_handler_allows_type_checking_only_return_annotation():
    """A name imported only under TYPE_CHECKING does not stop the validation."""
    handler = frontend_handler_with_type_checking_only_return
    rx.App(frontend_exception_handler=handler)  # pyright: ignore[reportArgumentType]


def test_exception_handler_rejects_type_checking_only_exception_annotation():
    """An exception annotation that cannot be resolved is rejected, not crashed on."""
    with pytest.raises(ValueError, match="has the wrong type for exception argument"):
        handler = frontend_handler_with_type_checking_only_exception
        rx.App(frontend_exception_handler=handler)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize(
    ("handler_fn", "expected"),
    [
        pytest.param(
            custom_exception_handlers["partial"],
            pytest.raises(ValueError),
            id="partial",
        ),
        pytest.param(
            custom_exception_handlers["lambda"],
            pytest.raises(ValueError),
            id="lambda",
        ),
        pytest.param(
            custom_exception_handlers["wrong_argspec"],
            pytest.raises(ValueError),
            id="wrong_argspec",
        ),
        pytest.param(
            custom_exception_handlers["wrong_arg_order"],
            pytest.raises(ValueError),
            id="wrong_arg_order",
        ),
        pytest.param(
            custom_exception_handlers["valid"],
            does_not_raise(),
            id="valid_handler",
        ),
        pytest.param(
            custom_exception_handlers["method"],
            does_not_raise(),
            id="valid_class_method",
        ),
    ],
)
def test_frontend_exception_handler_validation(handler_fn, expected):
    """Test that the custom frontend exception handler is properly validated.

    Args:
        handler_fn: The handler function.
        expected: The expected result.

    """
    with expected:
        rx.App(frontend_exception_handler=handler_fn)._validate_exception_handlers()


def backend_exception_handler_with_wrong_return_type(exception: Exception) -> int:
    """Custom backend exception handler with wrong return type.

    Args:
        exception: The exception.

    Returns:
        int: The wrong return type.

    """
    print("Custom Backend Exception")
    print(exception)

    return 5


@pytest.mark.parametrize(
    ("handler_fn", "expected"),
    [
        pytest.param(
            backend_exception_handler_with_wrong_return_type,
            pytest.raises(ValueError),
            id="wrong_return_type",
        ),
        pytest.param(
            custom_exception_handlers["partial"],
            pytest.raises(ValueError),
            id="partial",
        ),
        pytest.param(
            custom_exception_handlers["lambda"],
            pytest.raises(ValueError),
            id="lambda",
        ),
        pytest.param(
            custom_exception_handlers["wrong_argspec"],
            pytest.raises(ValueError),
            id="wrong_argspec",
        ),
        pytest.param(
            custom_exception_handlers["wrong_arg_order"],
            pytest.raises(ValueError),
            id="wrong_arg_order",
        ),
        pytest.param(
            custom_exception_handlers["valid"],
            does_not_raise(),
            id="valid_handler",
        ),
        pytest.param(
            custom_exception_handlers["method"],
            does_not_raise(),
            id="valid_class_method",
        ),
    ],
)
def test_backend_exception_handler_validation(handler_fn, expected):
    """Test that the custom backend exception handler is properly validated.

    Args:
        handler_fn: The handler function.
        expected: The expected result.

    """
    with expected:
        rx.App(backend_exception_handler=handler_fn)._validate_exception_handlers()


@pytest.mark.parametrize(
    ("substate", "frontend"),
    [
        pytest.param(False, True, id="root_state_frontend"),
        pytest.param(False, False, id="root_state_backend"),
        pytest.param(True, True, id="substate_frontend"),
        pytest.param(True, False, id="substate_backend"),
    ],
)
@pytest.mark.asyncio
async def test_app_modify_state_clean(token: str, substate: bool, frontend: bool):
    """Test that modify_state does not leave dirty_vars or dirty_substates.

    Args:
        token: A client token.
        substate: Whether to modify a substate.
        frontend: Whether to modify a frontend or backend var.
    """

    class Base(BaseState):
        count: int = 0
        _backend: int = 0

    class Sub(Base):
        sub_count: int = 0
        _sub_backend: int = 0

    app = App(_state=Base)
    app._event_namespace = AsyncMock()

    async with app.modify_state(
        token=BaseStateToken(ident=token, cls=Sub)
    ) as root_state:
        sub = root_state.substates[Sub.get_name()]
        if substate:
            if frontend:
                sub.sub_count = 1
            else:
                sub._sub_backend = 1
        else:
            if frontend:
                root_state.count = 1
            else:
                root_state._backend = 1

    assert not root_state.dirty_vars
    assert not root_state.dirty_substates
    if substate:
        assert sub._was_touched
        assert not root_state._was_touched
    else:
        assert root_state._was_touched
        assert not sub._was_touched

    if frontend:
        assert app._event_namespace.emit_update.call_count == 1
        if substate:
            exp_delta = {Sub.get_full_name(): {"sub_count_rx_state_": 1}}
        else:
            exp_delta = {Base.get_full_name(): {"count_rx_state_": 1}}
        assert app._event_namespace.emit_update.call_args.kwargs == {
            "update": StateUpdate(delta=exp_delta),
            "token": token,
            "suppress_warnings": True,
        }
    else:
        assert app._event_namespace.emit_update.call_count == 0


@pytest.fixture
def app_with_processor() -> App:
    """Create an App with a mocked event processor that has a root context.

    Returns:
        An App instance with a mock event processor and root context.
    """
    app = App(_state=EmptyState)
    root_context = EventContext(
        token="",
        state_manager=StateManagerMemory(),
        enqueue_impl=AsyncMock(),
    )
    processor = Mock()
    processor._root_context = root_context
    app._event_processor = processor
    return app


@pytest.fixture
def isolated_context() -> contextvars.Context:
    """Create a fresh empty contextvars.Context.

    Returns:
        A new Context with no variables set.
    """
    return contextvars.Context()


@pytest.fixture(
    params=[False, True],
    ids=["unset_registration_context", "preset_registration_context"],
)
def pre_set_registration_context(
    isolated_context: contextvars.Context,
    request: pytest.FixtureRequest,
) -> RegistrationContext | None:
    """Optionally pre-set a RegistrationContext in the isolated context.

    Args:
        isolated_context: The empty context to optionally populate.
        request: The pytest fixture request with the param value.

    Returns:
        The pre-set RegistrationContext, or None if unset.
    """
    if request.param:
        ctx = RegistrationContext()
        isolated_context.run(RegistrationContext.set, ctx)
        return ctx
    return None


@pytest.fixture(
    params=[False, True], ids=["unset_event_context", "preset_event_context"]
)
def pre_set_event_context(
    isolated_context: contextvars.Context,
    request: pytest.FixtureRequest,
) -> EventContext | None:
    """Optionally pre-set an EventContext in the isolated context.

    Args:
        isolated_context: The empty context to optionally populate.
        request: The pytest fixture request with the param value.

    Returns:
        The pre-set EventContext, or None if unset.
    """
    if request.param:
        ctx = EventContext(
            token="pre-existing",
            state_manager=StateManagerMemory(),
            enqueue_impl=AsyncMock(),
        )
        isolated_context.run(EventContext.set, ctx)
        return ctx
    return None


def test_set_contexts(
    app_with_processor: App,
    pre_set_registration_context: RegistrationContext | None,
    pre_set_event_context: EventContext | None,
    isolated_context: contextvars.Context,
):
    """set_contexts sets absent contexts, preserves existing ones, and resets on exit."""

    def _test():
        with app_with_processor.set_contexts():
            # Pre-existing contexts are preserved; absent ones are filled in.
            if pre_set_registration_context is not None:
                assert RegistrationContext.get() is pre_set_registration_context
            else:
                assert (
                    RegistrationContext.get()
                    is app_with_processor._registration_context
                )

            if pre_set_event_context is not None:
                assert EventContext.get() is pre_set_event_context
            else:
                assert app_with_processor._event_processor is not None
                assert (
                    EventContext.get()
                    is app_with_processor._event_processor._root_context
                )

        # After exit: pushed contexts are reset, pre-existing ones remain.
        if pre_set_registration_context is not None:
            assert RegistrationContext.get() is pre_set_registration_context
        else:
            with pytest.raises(LookupError):
                RegistrationContext.get()

        if pre_set_event_context is not None:
            assert EventContext.get() is pre_set_event_context
        else:
            with pytest.raises(LookupError):
                EventContext.get()

    isolated_context.run(_test)


async def test_modify_state_rebinds_event_context_to_token(
    app_with_processor: App,
):
    """modify_state(token) rebinds EventContext.token to the modified token.

    Out-of-band ``modify_state`` (e.g. the shared-state fan-out that recomputes
    another client's delta) runs in a task that copied the triggering event's
    EventContext. Without rebinding, code inside (``get_delta``, computed vars)
    would read the *actor's* token, not the token whose state is being modified.
    """
    app_with_processor._state_manager = StateManagerMemory()
    app_with_processor._event_namespace = AsyncMock()
    assert app_with_processor._event_processor is not None
    root_context = app_with_processor._event_processor._root_context
    assert root_context is not None

    # Simulate the actor (token-A) event context the way the processor sets it
    # (via ``set``, which the fan-out task then inherits by copying the context).
    actor_token = EventContext.set(root_context.fork(token="token-A"))
    try:
        assert EventContext.get().token == "token-A"
        async with app_with_processor.modify_state(
            BaseStateToken(ident="token-B", cls=EmptyState)
        ):
            assert EventContext.get().token == "token-B"
        # The actor's context is restored after modify_state exits.
        assert EventContext.get().token == "token-A"
    finally:
        EventContext.reset(actor_token)


@pytest.mark.parametrize(
    "authorization", ["inherited", "explicit", "system", "anonymous", "foreign"]
)
async def test_modify_state_session_authorization(
    app_with_processor: App,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
    authorization: str,
):
    """Out-of-band state access validates inherited and explicit sessions before reads.

    Args:
        app_with_processor: The application fixture.
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
        authorization: How the caller supplies its session.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    app_with_processor._state_manager = StateManagerMemory()
    app_with_processor._event_namespace = AsyncMock()
    manager = SessionTokenManager("modify", secrets=(b"s" * 32,))
    session = manager.create()
    token = manager.create_client_token(session)
    assert app_with_processor._event_processor is not None
    root = app_with_processor._event_processor._root_context
    assert root is not None
    root = dataclasses.replace(
        root,
        session_token=session if authorization == "inherited" else SessionToken.SYSTEM,
        # The lock is taken through the event context, with its state manager.
        state_manager=app_with_processor.state_manager,
    )
    kwargs = (
        {}
        if authorization == "inherited"
        else {
            "session_token": {
                "explicit": session,
                "system": SessionToken.SYSTEM,
                "anonymous": None,
                "foreign": manager.create(),
            }[authorization],
        }
    )
    modify = mocker.spy(app_with_processor.state_manager, "modify_state_with_links")
    with root:
        if authorization in {"anonymous", "foreign"}:
            with pytest.raises(exceptions.SessionAuthorizationError):
                async with app_with_processor.modify_state(
                    BaseStateToken(ident=token, cls=EmptyState), **kwargs
                ):
                    pytest.fail("Unauthorized state access was permitted")
            modify.assert_not_called()
        else:
            async with app_with_processor.modify_state(
                BaseStateToken(ident=token, cls=EmptyState), **kwargs
            ):
                assert EventContext.get().session_token is (
                    SessionToken.SYSTEM if authorization == "system" else session
                )
                assert EventContext.get().token == token
            modify.assert_called_once()
        assert EventContext.get() is root


NO_SESSION_ERROR = (
    "No session authorizes this client token: the code runs outside any "
    "request or event, such as in a plain thread or an executor, or its "
    "request has no valid session cookie. Pass the session that owns the "
    "client token as session_token, or SessionToken.SYSTEM for trusted "
    "server-side work."
)


def run_outside_any_context(coro: Coroutine[Any, Any, Any]) -> asyncio.Task:
    """Run a coroutine in an empty contextvars scope.

    A plain thread, an executor, a worker script, or ``loop.call_soon_threadsafe``
    from another thread runs its coroutine in such a scope.

    Args:
        coro: The coroutine to run.

    Returns:
        The task running it.
    """
    return asyncio.create_task(coro, context=contextvars.Context())


async def test_modify_state_outside_request_or_event_has_no_session(
    monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    """Code outside any request or event reaches client state only when it names a session.

    A plain thread, an executor, or ``loop.call_soon_threadsafe`` from another
    thread schedules its coroutine in an empty contextvars scope, as the tasks
    below are. There, ``app.modify_state`` and event enqueueing fall back to the
    event processor's root context, which has no session, so enforcement
    rejects a client token. The context that started the processor, where the
    server runs its lifespan tasks, runs as ``SessionToken.SYSTEM``.

    Args:
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    app = App(_state=EmptyState)
    app._state_manager = StateManagerMemory()
    app._event_namespace = AsyncMock()
    manager = SessionTokenManager("outside", secrets=(b"s" * 32,))
    token = BaseStateToken(
        ident=manager.create_client_token(manager.create()), cls=EmptyState
    )
    processor = app._event_processor = EventProcessor()
    processor.configure(state_manager=app.state_manager)
    modify = mocker.spy(app.state_manager, "modify_state_with_links")

    async def session_in_modify_state(**kwargs: Any) -> SessionToken | None:
        """Enter ``app.modify_state`` for the client token.

        Args:
            **kwargs: The arguments passed to ``app.modify_state``.

        Returns:
            The session of the event context inside the block.
        """
        async with app.modify_state(token, **kwargs):
            return EventContext.get().session_token

    async with processor:
        assert await session_in_modify_state() is SessionToken.SYSTEM
        assert modify.call_count == 1

        with pytest.raises(exceptions.SessionAuthorizationError) as error:
            await run_outside_any_context(session_in_modify_state())
        assert str(error.value) == NO_SESSION_ERROR
        with pytest.raises(exceptions.SessionAuthorizationError) as error:
            await run_outside_any_context(
                processor.enqueue(token.ident, Event(name="noop"))
            )
        assert str(error.value) == NO_SESSION_ERROR
        assert modify.call_count == 1

        assert (
            await run_outside_any_context(
                session_in_modify_state(session_token=SessionToken.SYSTEM)
            )
            is SessionToken.SYSTEM
        )
        assert modify.call_count == 2


async def test_modify_state_without_event_processor_needs_a_session(
    monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
):
    """A process that never started the server checks the session too.

    Without an event processor there is no context to fork, so
    ``app.modify_state`` checks the session itself, before it loads the state.

    Args:
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    app = App(_state=EmptyState)
    app._state_manager = StateManagerMemory()
    app._event_namespace = AsyncMock()
    assert app._event_processor is None
    manager = SessionTokenManager("no-processor", secrets=(b"s" * 32,))
    session = manager.create()
    token = BaseStateToken(ident=manager.create_client_token(session), cls=EmptyState)
    modify = mocker.spy(app.state_manager, "modify_state_with_links")

    async def modify_state(**kwargs: Any) -> None:
        """Enter ``app.modify_state`` for the client token.

        Args:
            **kwargs: The arguments passed to ``app.modify_state``.
        """
        async with app.modify_state(token, **kwargs):
            pass

    async def rejection(**kwargs: Any) -> str:
        """Enter ``app.modify_state`` and return the rejection.

        Args:
            **kwargs: The arguments passed to ``app.modify_state``.

        Returns:
            The message of the SessionAuthorizationError.
        """
        with pytest.raises(exceptions.SessionAuthorizationError) as error:
            await modify_state(**kwargs)
        return str(error.value)

    assert await run_outside_any_context(rejection()) == NO_SESSION_ERROR
    assert (
        await run_outside_any_context(rejection(session_token=None)) == NO_SESSION_ERROR
    )
    assert (
        await run_outside_any_context(rejection(session_token=manager.create()))
        == "The session does not authorize this client token."
    )
    modify.assert_not_called()
    await run_outside_any_context(modify_state(session_token=session))
    await run_outside_any_context(modify_state(session_token=SessionToken.SYSTEM))
    assert modify.call_count == 2


async def test_modify_state_emits_only_to_connected_tokens(
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    caplog: pytest.LogCaptureFixture,
):
    """Modify state emits only to tokens that a browser connected with.

    A shared state token has no socket: its linked clients get the update
    through the shared state fan-out. A browser token whose state expired while
    it stayed connected still gets the emit.
    Modify state logs no warning for a token without a socket, while a regular
    emit to a browser that disconnected still does.

    Args:
        monkeypatch: Restore root metadata changed by defining a shared state.
        clean_registration_context: Isolate the temporary shared state class.
        caplog: Capture the warnings of the app.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )

    class CounterState(rx.SharedState):
        count: int = 0

    app = App(_state=State)
    state_manager = app._state_manager = StateManagerMemory()
    app._event_processor = Mock(
        _root_context=EventContext(
            token="", state_manager=state_manager, enqueue_impl=AsyncMock()
        )
    )
    event_namespace = app._event_namespace = EventNamespace("/event", app)
    event_namespace._token_manager = LocalTokenManager()
    emit = event_namespace.emit = AsyncMock()
    with app.set_contexts():
        for token in ("client", "expired", "gone"):
            await event_namespace.link_token_to_sid(f"{token}-sid", token)
    await event_namespace._token_manager.disconnect_token("gone", "gone-sid")

    async def modify(
        token: str | BaseStateToken, count: int | None = None, link: str = ""
    ) -> list:
        """Modify the counter of a token and wait for the shared state fan-out.

        Args:
            token: The client token, or the state token of a shared state, to modify.
            count: The count to set, if any.
            link: The token to link the counter to, if any.

        Returns:
            The socket ids the updates were emitted to.
        """
        emit.reset_mock()
        # Only trusted server code reaches a shared state by its state token.
        session_token = SessionToken.SYSTEM
        if isinstance(token, str):
            token, session_token = BaseStateToken(ident=token, cls=CounterState), None
        async with app.modify_state(token, session_token=session_token) as root_state:
            counter = await root_state.get_state(CounterState)
            if link:
                await counter._link_to(link)
            if count is not None:
                counter.count = count
        await asyncio.gather(*UPDATE_OTHER_CLIENT_TASKS)
        return [call.kwargs["to"] for call in emit.await_args_list]

    def app_warnings() -> list[str]:
        """Get the warnings logged by the app.

        Returns:
            The messages of the reflex.app warning records.
        """
        return [
            record.getMessage()
            for record in caplog.records
            if record.name == "reflex.app" and record.levelno == logging.WARNING
        ]

    with caplog.at_level(logging.WARNING, logger="reflex.app"):
        assert await modify("client", link="shared") == ["client-sid"]
        assert await modify("client", count=1) == ["client-sid"]
        # The shared token gets no emit; its linked client gets the fan-out.
        shared = CounterState.shared_state_token("shared")
        assert await modify(shared, count=2) == ["client-sid"]
        # A shared token that no client linked to yet has no socket either.
        assert await modify(CounterState.shared_state_token("unlinked"), count=3) == []

        # A connected browser whose state expired still gets the emit.
        state_manager._purge_token(BaseStateToken(ident="expired", cls=State))
        assert await modify("expired", count=6) == ["expired-sid"]

        assert await modify("gone", count=7) == []
        assert app_warnings() == []

        await event_namespace.emit_update(StateUpdate(), token="gone")
    assert emit.await_count == 0
    assert app_warnings() == ["Attempting to send delta to disconnected client 'gone'"]


def test_set_contexts_no_event_processor(isolated_context: contextvars.Context):
    """When event processor is None, EventContext should not be touched."""

    def _test():
        app = App(_state=EmptyState)
        assert app._event_processor is None

        with app.set_contexts():
            assert RegistrationContext.get() is app._registration_context
            with pytest.raises(LookupError):
                EventContext.get()

    isolated_context.run(_test)


def test_registered_middleware_are_classes(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """Every middleware registered on a Starlette app must be a class, not a bound method.

    ASGI instrumentation libraries (sentry-sdk's Starlette integration among them)
    wrap every registered middleware by assigning to ``cls.__call__``. A bound
    method has a read-only ``__call__``, so registering one makes that assignment
    raise ``AttributeError`` and takes the app down at startup.
    """
    app, _ = compilable_app
    mocker.patch.object(app, "_compile")

    asgi_app = app()

    assert isinstance(asgi_app, _RootMiddleware)
    assert app._api is not None
    # Mimic the instrumentation's patch on every middleware in the stack.
    for middleware in app._api.user_middleware:
        middleware.cls.__call__ = middleware.cls.__call__


async def test_root_middleware_sets_contexts(app_with_processor: App):
    """The root middleware attaches Reflex contexts before calling the app."""
    seen: list[tuple[RegistrationContext, EventContext]] = []

    async def inner_app(scope: Scope, receive: Receive, send: Send) -> None:  # noqa: RUF029
        seen.append((RegistrationContext.get(), EventContext.get()))

    await _RootMiddleware(inner_app, app_with_processor, contextlib.nullcontext)(
        {"type": "http"}, AsyncMock(), AsyncMock()
    )

    assert app_with_processor._event_processor is not None
    ((registration, event),) = seen
    assert registration is app_with_processor._registration_context
    assert event is app_with_processor._event_processor._root_context


def test_compile_sends_telemetry_when_enabled(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """When telemetry is enabled, ``_compile`` emits one ``compile`` PostHog event."""
    conf = rx.Config(app_name="testing", telemetry_enabled=True)
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)

    mocker.patch("reflex.compiler.compiler.compile_app", return_value=True)
    send_mock = mocker.patch("reflex.utils.telemetry.send")

    app._compile(trigger="initial")

    compile_calls = [c for c in send_mock.call_args_list if c.args[0] == "compile"]
    assert len(compile_calls) == 1
    payload = compile_calls[0].kwargs["properties"]
    for key in (
        "plugins_enabled",
        "plugins_disabled",
        "pages_count",
        "component_counts",
        "states",
        "features_used",
        "duration_ms",
        "trigger",
        "exception",
    ):
        assert key in payload, f"missing key {key} in compile event payload"
    assert payload["exception"] is None
    assert payload["trigger"] == "initial"


def test_compile_skips_telemetry_when_disabled(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context,
):
    """When telemetry is disabled, ``_compile`` does not emit a ``compile`` event.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        clean_registration_context: Fresh registration context so the
            `_get_config` mock below is not masked by a cached config.
    """
    conf = rx.Config(app_name="testing", telemetry_enabled=False)
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)

    mocker.patch("reflex.compiler.compiler.compile_app", return_value=True)
    send_mock = mocker.patch("reflex.utils.telemetry.send")

    app._compile()

    assert all(c.args[0] != "compile" for c in send_mock.call_args_list)


def test_compile_reports_exception_and_reraises(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """A compile exception is sanitized into the event and then re-raised."""
    conf = rx.Config(app_name="testing", telemetry_enabled=True)
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)

    class _BoomError(RuntimeError):
        pass

    mocker.patch(
        "reflex.compiler.compiler.compile_app",
        side_effect=_BoomError("/etc/passwd: secret token foo"),
    )
    send_mock = mocker.patch("reflex.utils.telemetry.send")

    with pytest.raises(_BoomError):
        app._compile()

    compile_calls = [c for c in send_mock.call_args_list if c.args[0] == "compile"]
    assert len(compile_calls) == 1
    payload = compile_calls[0].kwargs["properties"]
    assert payload["exception"] == {"type": "_BoomError"}


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("incremental", [False, True])
def test_compile_defers_full_collections(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    fails: bool,
    incremental: bool,
):
    """A compile runs without automatic full collections and restores them after.

    The incremental collector of CPython 3.14.0 to 3.14.4 paces its old generation
    by threshold1 instead of threshold2, and reports no threshold2 at all, so the
    test checks the thresholds set rather than the ones read back.
    """
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    mocker.patch("reflex.app._INCREMENTAL_GC", incremental)
    original = gc.get_threshold()
    threshold0, threshold1, threshold2 = original
    set_threshold = gc.set_threshold
    calls = []

    def record(*thresholds: int) -> None:
        calls.append(thresholds)
        set_threshold(*thresholds)

    mocker.patch("reflex.app.gc.set_threshold", side_effect=record)
    seen = []

    def compile_app(*args, **kwargs) -> bool:
        seen.append(list(calls))
        if fails:
            raise RuntimeError
        return True

    mocker.patch("reflex.compiler.compiler.compile_app", side_effect=compile_app)

    with pytest.raises(RuntimeError) if fails else contextlib.nullcontext():
        app._compile()

    deferred = _DEFERRED_FULL_COLLECTION_THRESHOLD
    expected = (
        (threshold0, deferred, threshold2)
        if incremental
        else (threshold0, threshold1, deferred)
    )
    assert seen == [[expected]]
    assert calls == [expected, original]
    assert gc.get_threshold() == original


def test_overlapping_compiles_restore_the_thresholds_once(mocker: MockerFixture):
    """Compiles that overlap in threads defer once and restore once, when the last leaves."""
    mocker.patch("reflex.app._INCREMENTAL_GC", False)
    original = gc.get_threshold()
    threshold0, threshold1, _ = original
    set_threshold = gc.set_threshold
    calls = []

    def record(*thresholds: int) -> None:
        calls.append(thresholds)
        set_threshold(*thresholds)

    mocker.patch("reflex.app.gc.set_threshold", side_effect=record)
    first = _defer_full_collections()
    second = _defer_full_collections()
    deferred = (threshold0, threshold1, _DEFERRED_FULL_COLLECTION_THRESHOLD)

    first.__enter__()
    second.__enter__()
    try:
        first.__exit__(None, None, None)
        assert calls == [deferred]
    finally:
        second.__exit__(None, None, None)

    assert calls == [deferred, original]
    assert gc.get_threshold() == original


def test_compile_skips_telemetry_when_compile_app_short_circuits(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """No ``compile`` event when ``compile_app()`` skipped the real compile."""
    conf = rx.Config(app_name="testing", telemetry_enabled=True)
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)

    mocker.patch("reflex.compiler.compiler.compile_app", return_value=False)
    send_mock = mocker.patch("reflex.utils.telemetry.send")

    app._compile(trigger="backend_startup")

    assert all(c.args[0] != "compile" for c in send_mock.call_args_list)


def test_compile_event_features_used_match_populated_app(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """End-to-end compile fills features_used with exact counts from the app.

    Guards against data-malformation regressions like the inherited-field
    double-count: storage vars declared on a parent state must be counted
    once, even when descendants inherit them.
    """
    conf = rx.Config(app_name="testing", telemetry_enabled=True)
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    mocker.patch("reflex.compiler.compiler.compile_app", return_value=True)
    send_mock = mocker.patch("reflex.utils.telemetry.send")

    class _PopulatedRoot(BaseState):
        root_cookie: str = Cookie()
        root_local: str = LocalStorage()

        @rx.event(background=True)
        async def heavy(self):
            """Background handler used to assert detection."""

    class _PopulatedChild(_PopulatedRoot):
        # root_cookie is inherited here and must not be re-counted.
        child_session: str = SessionStorage()

    app._state = _PopulatedRoot

    def about_page():
        return rx.box(rx.text("about"))

    def item_page():
        return rx.box(rx.text("item"))

    app.add_page(about_page, route="/about")
    app.add_page(item_page, route="/items/[id]")

    app._compile(trigger="initial")

    compile_calls = [c for c in send_mock.call_args_list if c.args[0] == "compile"]
    assert len(compile_calls) == 1
    payload = compile_calls[0].kwargs["properties"]
    features = payload["features_used"]
    assert features["cookie_count"] == 1, (
        "inherited cookie field was counted on parent and child"
    )
    assert features["local_storage_count"] == 1
    assert features["session_storage_count"] == 1
    assert features["background_event_handlers_count"] == 1
    assert features["dynamic_routes_count"] == 1
    assert sorted(s["depth_from_root"] for s in payload["states"]) == [0, 1]


def test_compile_event_features_used_stable_across_hot_reload(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
):
    """Recompiling under hot_reload reports the same features_used as the initial compile.

    A bug that accumulated state across compiles (e.g. caching the snapshot
    or re-counting on each pass) would show up here as drift between the
    two payloads.
    """
    conf = rx.Config(app_name="testing", telemetry_enabled=True)
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    mocker.patch("reflex.compiler.compiler.compile_app", return_value=True)
    send_mock = mocker.patch("reflex.utils.telemetry.send")

    class _ReloadRoot(BaseState):
        token: str = Cookie()

    class _ReloadChild(_ReloadRoot):
        session: str = SessionStorage()

    app._state = _ReloadRoot

    def page():
        return rx.box(rx.text("hi"))

    app.add_page(page, route="/items/[id]")

    app._compile(trigger="initial")
    app._compile(trigger="hot_reload")

    compile_calls = [c for c in send_mock.call_args_list if c.args[0] == "compile"]
    assert len(compile_calls) == 2
    first = compile_calls[0].kwargs["properties"]
    second = compile_calls[1].kwargs["properties"]
    assert first["trigger"] == "initial"
    assert second["trigger"] == "hot_reload"
    assert first["features_used"] == second["features_used"]
    assert [s["depth_from_root"] for s in first["states"]] == [
        s["depth_from_root"] for s in second["states"]
    ]
    # Sanity-check the values themselves, not just equality.
    assert first["features_used"]["cookie_count"] == 1
    assert first["features_used"]["session_storage_count"] == 1
    assert first["features_used"]["dynamic_routes_count"] == 1


def test_call_marks_first_dev_backend_worker_as_startup(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    """The first reload-capable backend worker compile is backend startup."""
    monkeypatch.setenv(environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name, "True")

    app, web_dir = compilable_app
    marker = web_dir / exec_utils.DEV_BACKEND_RELOAD_MARKER
    compile_mock = mocker.patch.object(app, "_compile")

    app()

    compile_mock.assert_called_once()
    assert compile_mock.call_args.kwargs["trigger"] == "backend_startup"
    assert marker.exists()


def test_call_marks_later_dev_backend_worker_as_hot_reload(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    """A later reload-capable backend worker compile is a hot reload."""
    monkeypatch.setenv(environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name, "True")

    app, web_dir = compilable_app
    marker = web_dir / exec_utils.DEV_BACKEND_RELOAD_MARKER
    marker.touch()
    compile_mock = mocker.patch.object(app, "_compile")

    app()

    compile_mock.assert_called_once()
    assert compile_mock.call_args.kwargs["trigger"] == "hot_reload"


@pytest.mark.parametrize("managed", [False, True])
def test_asgi_start_with_existing_build_metadata(
    compilable_app: tuple[App, Path], monkeypatch: pytest.MonkeyPatch, managed: bool
):
    """Only a worker started against a known build can reuse its page list.

    Args:
        compilable_app: App and web directory from the previous deployment.
        monkeypatch: Isolates worker settings.
        managed: Whether Reflex explicitly skipped compilation after a build.
    """
    app, web_dir = compilable_app
    monkeypatch.delenv(constants.APP_HARNESS_FLAG, raising=False)
    monkeypatch.delenv(environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name, raising=False)
    monkeypatch.setenv(environment.REFLEX_SKIP_COMPILE.name, str(managed))
    marker = web_dir / constants.Dirs.BACKEND / constants.Dirs.STATEFUL_PAGES
    marker.parent.mkdir(parents=True, exist_ok=True)
    routes = ["index"] if managed else []
    marker.write_text(json.dumps(routes))
    (web_dir / constants.Dirs.BUNDLED_LIBRARIES).write_text("[]")

    def index():
        """Create state on a route that used to be static.

        Returns:
            A component bound to the new local state.
        """

        class FormerlyStaticPageState(rx.State):
            value: int = 0

        return rx.el.div(FormerlyStaticPageState.value)

    app.add_page(index, route="/")
    app.add_page(lambda: rx.el.div("About"), route="/about")
    app()

    assert set(app._stateful_pages) == {"index"}
    assert app._evaluated_pages == (
        {"index"} if managed else {"index", "about", constants.Page404.SLUG}
    )
    assert json.loads(marker.read_text()) == routes
    cast("Mock", app._get_frontend_packages).assert_not_called()


@pytest.mark.parametrize(
    ("compiles_frontend", "nocompile", "route_files", "leftover"),
    [
        pytest.param(None, False, [], [], id="asgi-server"),
        pytest.param("false", False, [], [], id="flag-off"),
        pytest.param(None, True, [], ["nocompile"], id="asgi-server-stale-marker"),
        pytest.param(
            "true", True, [], [".reflex_dev_backend_started"], id="first-dev-worker"
        ),
        pytest.param(
            "harness", False, ["[404]._index.jsx", "_index.jsx"], [], id="app-harness"
        ),
        pytest.param(
            "true", False, ["[404]._index.jsx", "_index.jsx"], [], id="hot-reload"
        ),
    ],
)
def test_call_compiles_frontend_only_when_asked(
    compilable_app: tuple[App, Path],
    monkeypatch: pytest.MonkeyPatch,
    compiles_frontend: str | None,
    nocompile: bool,
    route_files: list[str],
    leftover: list[str],
):
    """Evaluate pages without compiling the frontend unless requested.

    Args:
        compilable_app: App and web directory.
        monkeypatch: Environment overrides.
        compiles_frontend: Initial value of the worker flag.
        nocompile: Whether a marker exists before startup.
        route_files: Expected frontend route files.
        leftover: Expected remaining markers.
    """
    monkeypatch.delenv(environment.REFLEX_SKIP_COMPILE.name, raising=False)
    flag = environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name
    monkeypatch.delenv(constants.APP_HARNESS_FLAG, raising=False)
    if compiles_frontend == "harness":
        monkeypatch.setenv(constants.APP_HARNESS_FLAG, "true")
    if compiles_frontend in (None, "harness"):
        monkeypatch.delenv(flag, raising=False)
    else:
        monkeypatch.setenv(flag, compiles_frontend)
    app, web_dir = compilable_app
    if nocompile:
        (web_dir / constants.NOCOMPILE_FILE).touch()
    app.add_page(lambda: rx.el.div("Index"), route="/")

    app()

    routes_dir = web_dir / constants.Dirs.PAGES / constants.Dirs.ROUTES
    assert sorted(path.name for path in routes_dir.glob("*")) == route_files
    assert cast("Mock", app._get_frontend_packages).called is bool(route_files)
    assert sorted(app._evaluated_pages) == [constants.Page404.SLUG, "index"]
    marker = web_dir / constants.Dirs.BACKEND / constants.Dirs.STATEFUL_PAGES
    if compiles_frontend in (None, "false"):
        assert not marker.exists()
    else:
        assert json.loads(marker.read_text()) == []
    if not route_files:
        # Only the expected markers and fixture files remain outside the backend.
        assert sorted(
            path.relative_to(web_dir).as_posix()
            for path in web_dir.rglob("*")
            if path.is_file() and path.parent.name != constants.Dirs.BACKEND
        ) == [*leftover, "package.json", "postcss.config.js"]


def test_decode_asgi_headers():
    """_decode_asgi_headers decodes raw ASGI header pairs into a str dict."""
    assert _decode_asgi_headers([]) == {}
    assert _decode_asgi_headers([
        (b"host", b"example.com"),
        (b"x-forwarded-for", b"10.0.0.1, 10.0.0.2"),
    ]) == {
        "host": "example.com",
        "x-forwarded-for": "10.0.0.1, 10.0.0.2",
    }
    # Repeated cookie fields are joined with "; " (RFC 9113 section 8.2.3).
    assert _decode_asgi_headers([
        (b"cookie", b"a=1"),
        (b"cookie", b"b=2"),
    ]) == {"cookie": "a=1; b=2"}
    # Any other repeated field is joined in order with ", " (RFC 9110 section 5.3).
    assert _decode_asgi_headers([
        (b"x-forwarded-for", b"10.0.0.1"),
        (b"accept", b"text/html"),
        (b"x-forwarded-for", b"10.0.0.2, 10.0.0.3"),
    ]) == {
        "x-forwarded-for": "10.0.0.1, 10.0.0.2, 10.0.0.3",
        "accept": "text/html",
    }
    # Names and values are decoded as UTF-8.
    assert _decode_asgi_headers([(b"x-name", "café".encode())]) == {"x-name": "café"}
    # Invalid UTF-8 values fall back to Latin-1 instead of aborting the connect.
    assert _decode_asgi_headers([(b"x-name", b"\xe9")]) == {"x-name": "\u00e9"}


def test_static_router_data_keeps_every_repeated_header_field(
    monkeypatch: pytest.MonkeyPatch,
):
    """Repeated cookie and x-forwarded-for fields all reach the router data."""
    monkeypatch.setattr("reflex.app.get_config", lambda: Mock(trusted_proxy_hops=2))
    router_data = EventNamespace("/event", Mock())._build_static_router_data(
        "sid1",
        {
            "asgi.scope": {
                "headers": [
                    (b"cookie", b"sid=1"),
                    (b"x-forwarded-for", b"203.0.113.7"),
                    (b"cookie", b"other=2"),
                    (b"x-forwarded-for", b"10.0.0.2"),
                ],
                "client": ("127.0.0.1", 1234),
            }
        },
    )

    headers = router_data[constants.RouteVar.HEADERS]
    assert headers["cookie"] == "sid=1; other=2"
    assert headers["x-forwarded-for"] == "203.0.113.7, 10.0.0.2"
    # The original client hop comes first, not the proxy that added the second field.
    assert router_data[constants.RouteVar.CLIENT_IP] == "203.0.113.7"
    assert HeaderData.from_router_data(router_data).cookie == "sid=1; other=2"


@pytest.mark.parametrize(
    ("trusted_proxy_hops", "forwarded_for", "peer_ip", "expected_ip"),
    [
        (0, "6.6.6.6, 203.0.113.7", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7", "10.0.0.2", "203.0.113.7"),
        (2, "6.6.6.6, 203.0.113.7, 10.0.0.2", "127.0.0.1", "203.0.113.7"),
        (2, "203.0.113.7", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7:51234", "10.0.0.2", "203.0.113.7"),
        (1, "[2001:db8::1]:443", "10.0.0.2", "2001:db8::1"),
        (1, "[2001:db8::1]", "10.0.0.2", "2001:db8::1"),
        (1, "2001:db8:0:0:0:0:0:1", "10.0.0.2", "2001:db8::1"),
        (1, "6.6.6.6, not an ip <script>", "10.0.0.2", "10.0.0.2"),
        (1, "[2001:db8::1", "10.0.0.2", "10.0.0.2"),
        (1, "[2001:db8::1]junk", "10.0.0.2", "10.0.0.2"),
        (1, "[2001:db8::1]:", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7:garbage", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7:", "10.0.0.2", "10.0.0.2"),
        (1, "203.0.113.7:65536", "10.0.0.2", "10.0.0.2"),
        (1, "[2001:db8::1]:100000", "10.0.0.2", "10.0.0.2"),
        (1, "::ffff:203.0.113.7", "10.0.0.2", "203.0.113.7"),
        (1, "[::ffff:203.0.113.7]:443", "10.0.0.2", "203.0.113.7"),
        (1, "fe80::1%not an ip <script>", "10.0.0.2", "10.0.0.2"),
        (1, "[fe80::1%eth0]:443", "10.0.0.2", "10.0.0.2"),
    ],
)
def test_static_router_data_resolves_client_ip_from_trusted_proxy_hops(
    monkeypatch: pytest.MonkeyPatch,
    trusted_proxy_hops: int,
    forwarded_for: str,
    peer_ip: str,
    expected_ip: str,
):
    """Only configured rightmost forwarded hops determine the client IP."""
    monkeypatch.setattr(
        "reflex.app.get_config",
        lambda: Mock(trusted_proxy_hops=trusted_proxy_hops),
    )
    router_data = EventNamespace("/event", Mock())._build_static_router_data(
        "sid1",
        {
            "asgi.scope": {
                "headers": [(b"x-forwarded-for", forwarded_for.encode())],
                "client": (peer_ip, 1234),
            }
        },
    )

    assert router_data[constants.RouteVar.CLIENT_IP] == expected_ip


def test_static_router_data_logs_ignored_forwarded_client_ip(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """A forwarded entry that is not an IP address is logged and ignored."""
    monkeypatch.setattr("reflex.app.get_config", lambda: Mock(trusted_proxy_hops=1))
    with caplog.at_level(logging.DEBUG, logger="reflex.app"):
        router_data = EventNamespace("/event", Mock())._build_static_router_data(
            "sid1",
            {
                "asgi.scope": {
                    "headers": [(b"x-forwarded-for", b"not an ip <script>")],
                    "client": ("10.0.0.2", 1234),
                }
            },
        )

    assert router_data[constants.RouteVar.CLIENT_IP] == "10.0.0.2"
    assert [
        record.getMessage()
        for record in caplog.records
        if record.name == "reflex.app" and record.levelno == logging.DEBUG
    ] == ["Ignoring X-Forwarded-For entry 'not an ip <script>': not an IP address."]


def test_call_ignores_stale_marker_without_dev_backend_reload(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    """A stale marker alone is not enough to label a compile as hot reload."""
    monkeypatch.delenv(environment.REFLEX_DEV_BACKEND_RELOAD_ACTIVE.name, raising=False)

    app, web_dir = compilable_app
    marker = web_dir / exec_utils.DEV_BACKEND_RELOAD_MARKER
    marker.touch()
    compile_mock = mocker.patch.object(app, "_compile")

    app()

    compile_mock.assert_called_once()
    assert compile_mock.call_args.kwargs["trigger"] == "backend_startup"


def test_add_page_invalidates_router_cache():
    """Adding a page refreshes a router built from the old route set."""
    app = App()
    assert app.router("/late") is None

    app.add_page(lambda: rx.el.div(), route="/late")

    assert app.router("/late") == "late"


def test_compile_registers_plugin_routes(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context,
):
    """Compilation includes pages contributed by configured plugins.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        clean_registration_context: Fresh registration context so the
            `_get_config` mock below is not masked by a cached config.
    """

    class RoutePlugin(Plugin):
        """Plugin contributing one page for the compile test."""

        def register_route(self, *, add_page, **_):
            """Contribute the test page through the staged capability.

            Args:
                add_page: The staged page-adding capability.
                _: Additional hook context.
            """
            add_page(lambda: rx.el.div("plugin page"), route="/from-plugin")

    plugin = RoutePlugin()
    conf = rx.Config(app_name="testing", plugins=[plugin])
    mocker.patch("reflex_base.config._get_config", return_value=conf)
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    app.add_page(lambda: rx.el.div("Index"), route="/")

    app._compile(dry_run=True, use_rich=False)

    assert "from-plugin" in app._unevaluated_pages
    assert "from-plugin" in app._pages
    assert app._plugin_routes_registered


@pytest.fixture
def event_namespace() -> EventNamespace:
    """An EventNamespace with a mock app and one linked client session.

    Returns:
        The event namespace.
    """
    namespace = EventNamespace(namespace="/_event", app=Mock())
    namespace.sid_to_token["known_sid"] = "some_token"
    return namespace


@pytest.fixture
def frontend_errors(event_namespace: EventNamespace) -> list[str]:
    """Capture exceptions routed to the app's frontend exception handler.

    Args:
        event_namespace: The event namespace.

    Returns:
        The captured exception messages.
    """
    errors: list[str] = []
    event_namespace.app.frontend_exception_handler = lambda exc: errors.append(str(exc))
    return errors


@pytest.fixture
def client_error_console() -> Generator[dict[str, list[str]], None, None]:
    """Capture messages logged through the app's logger, keyed by level.

    Yields:
        Captured messages keyed by log level.
    """
    captured: dict[str, list[str]] = {"error": [], "warn": [], "debug": []}
    level_keys = {
        logging.ERROR: "error",
        logging.WARNING: "warn",
        logging.DEBUG: "debug",
    }

    class _CaptureHandler(logging.Handler):
        def emit(self, record: logging.LogRecord):
            key = level_keys.get(record.levelno)
            if key is not None:
                captured[key].append(record.getMessage())

    app_logger = logging.getLogger("reflex.app")
    handler = _CaptureHandler(level=logging.DEBUG)
    previous_level = app_logger.level
    app_logger.addHandler(handler)
    app_logger.setLevel(logging.DEBUG)
    yield captured
    app_logger.removeHandler(handler)
    app_logger.setLevel(previous_level)


@pytest.mark.asyncio
async def test_client_error_dispatch_missing_reports_actionable_error(
    event_namespace: EventNamespace, frontend_errors: list[str]
):
    """A dispatch_function_missing error reports the substate and remediation steps.

    Args:
        event_namespace: The event namespace.
        frontend_errors: Captured frontend exception handler messages.
    """
    await event_namespace.on_client_error(
        "known_sid",
        {
            "error_type": constants.ClientErrorType.DISPATCH_MISSING,
            "message": "Cannot process state update",
            "substate": "reflex___state____state.my___state____my_state",
        },
    )
    assert len(frontend_errors) == 1
    message = frontend_errors[0]
    assert "reflex___state____state.my___state____my_state" in message
    assert "skipped" in message.lower()
    assert "rebuild" in message.lower()


@pytest.mark.asyncio
async def test_client_error_generic_reports_type_and_message(
    event_namespace: EventNamespace, frontend_errors: list[str]
):
    """A generic client error reports the error type and message.

    Args:
        event_namespace: The event namespace.
        frontend_errors: Captured frontend exception handler messages.
    """
    await event_namespace.on_client_error(
        "known_sid",
        {
            "error_type": constants.ClientErrorType.STATE_UPDATE,
            "message": "boom",
        },
    )
    assert len(frontend_errors) == 1
    message = frontend_errors[0]
    assert constants.ClientErrorType.STATE_UPDATE in message
    assert "boom" in message


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", ["not a dict", None, ["list"], 42])
async def test_client_error_malformed_payload_is_ignored(
    event_namespace: EventNamespace,
    frontend_errors: list[str],
    payload: Any,
):
    """Non-dict payloads are dropped without raising or reporting errors.

    Args:
        event_namespace: The event namespace.
        frontend_errors: Captured frontend exception handler messages.
        payload: The malformed payload to send.
    """
    await event_namespace.on_client_error("known_sid", payload)
    assert not frontend_errors


@pytest.mark.asyncio
@pytest.mark.parametrize("sid", ["known_sid", "unknown_sid"])
async def test_client_error_no_argument_emit_is_ignored(
    event_namespace: EventNamespace,
    frontend_errors: list[str],
    client_error_console: dict[str, list[str]],
    sid: str,
):
    """A payload-less client_error emit is dropped like any malformed payload.

    python-socketio dispatches ``emit("client_error")`` without a payload as
    ``on_client_error(sid)``, so a missing ``data`` argument must not raise a
    TypeError before the anti-abuse guards run.

    Args:
        event_namespace: The event namespace.
        frontend_errors: Captured frontend exception handler messages.
        client_error_console: Captured console messages.
        sid: The Socket.IO session id to report from.
    """
    await event_namespace.on_client_error(sid)
    assert not frontend_errors
    assert not client_error_console["error"]
    assert not client_error_console["warn"]


@pytest.mark.asyncio
async def test_client_error_unknown_sid_does_not_report_error(
    event_namespace: EventNamespace,
    frontend_errors: list[str],
    client_error_console: dict[str, list[str]],
):
    """Errors from sockets without a linked token are not reported.

    Args:
        event_namespace: The event namespace.
        frontend_errors: Captured frontend exception handler messages.
        client_error_console: Captured console messages.
    """
    await event_namespace.on_client_error(
        "unknown_sid",
        {
            "error_type": constants.ClientErrorType.STATE_UPDATE,
            "message": "spam from unauthenticated socket",
        },
    )
    assert not frontend_errors
    assert not client_error_console["error"]


@pytest.mark.asyncio
async def test_client_error_values_are_sanitized_and_truncated(
    event_namespace: EventNamespace, frontend_errors: list[str]
):
    """Control characters are stripped and long messages truncated before reporting.

    Args:
        event_namespace: The event namespace.
        frontend_errors: Captured frontend exception handler messages.
    """
    evil = "\x1b[31mINJECT\x1b[0m\nFAKE LOG LINE\t" + "A" * 5000
    await event_namespace.on_client_error(
        "known_sid",
        {"error_type": "custom_type", "message": evil},
    )
    assert len(frontend_errors) == 1
    message = frontend_errors[0]
    assert "\x1b" not in message
    assert "\n" not in message
    assert "\t" not in message
    assert len(message) < 700


@pytest.mark.asyncio
async def test_client_error_reporting_is_rate_limited_per_sid(
    event_namespace: EventNamespace, frontend_errors: list[str]
):
    """A single session cannot flood the backend logs with error reports.

    Args:
        event_namespace: The event namespace.
        frontend_errors: Captured frontend exception handler messages.
    """
    for _ in range(20):
        await event_namespace.on_client_error(
            "known_sid",
            {"error_type": "custom_type", "message": "spam"},
        )
    assert len(frontend_errors) == EventNamespace._MAX_CLIENT_ERRORS_PER_SID
    # Disconnecting removes the counter so the mapping cannot grow unboundedly.
    task = event_namespace.on_disconnect("known_sid")
    if task is not None:
        await task
    assert "known_sid" not in event_namespace._client_error_counts


@pytest.mark.asyncio
async def test_client_error_reporting_bounded_across_reconnects(
    event_namespace: EventNamespace,
    frontend_errors: list[str],
    client_error_console: dict[str, list[str]],
):
    """Reconnecting with fresh SIDs does not grant an unlimited report budget.

    Args:
        event_namespace: The event namespace.
        frontend_errors: Captured frontend exception handler messages.
        client_error_console: Captured console messages.
    """
    for reconnect in range(50):
        sid = f"sid_{reconnect}"
        event_namespace.sid_to_token[sid] = f"token_{reconnect}"
        for _ in range(5):
            await event_namespace.on_client_error(
                sid, {"error_type": "custom_type", "message": "spam"}
            )
    assert len(frontend_errors) == EventNamespace._MAX_CLIENT_ERRORS_PER_WINDOW
    # Suppression is not silent: one warning is logged when the cap trips, so
    # a flooding client cannot invisibly starve reports from other sessions.
    assert (
        len([
            msg for msg in client_error_console["warn"] if "suppressing" in msg.lower()
        ])
        == 1
    )
    # Once the window elapses, errors are reported again (not silenced forever).
    event_namespace._client_error_window_start -= (
        EventNamespace._CLIENT_ERROR_WINDOW_SECONDS + 1
    )
    event_namespace.sid_to_token["sid_fresh"] = "token_fresh"
    await event_namespace.on_client_error(
        "sid_fresh", {"error_type": "custom_type", "message": "after window"}
    )
    assert len(frontend_errors) == EventNamespace._MAX_CLIENT_ERRORS_PER_WINDOW + 1


def test_client_error_event_name_matches_handler():
    """python-socketio dispatches events to on_<event> methods by naming
    convention; this pins the handler to SocketEvent.CLIENT_ERROR.
    """
    assert (
        f"on_{constants.SocketEvent.CLIENT_ERROR}"
        == EventNamespace.on_client_error.__name__
    )


def test_client_error_constants_match_frontend():
    """The socket event and error types are duplicated as literals in socket.js.

    Nothing at runtime keeps the two definitions in sync, so pin them here.
    """
    state_js = (Templates.Dirs.WEB_TEMPLATE / "utils/socket.js").read_text()
    assert (
        f'const CLIENT_ERROR_EVENT = "{constants.SocketEvent.CLIENT_ERROR}"' in state_js
    )
    assert (
        f'const ERROR_TYPE_DISPATCH_MISSING = "{constants.ClientErrorType.DISPATCH_MISSING}"'
        in state_js
    )
    assert (
        f'const ERROR_TYPE_STATE_UPDATE = "{constants.ClientErrorType.STATE_UPDATE}"'
        in state_js
    )


@pytest_asyncio.fixture
async def event_namespace_with_processor_mock(
    attached_mock_event_context: EventContext,
) -> AsyncGenerator[EventNamespace, None]:
    """An EventNamespace whose app has a mocked event processor.

    Args:
        attached_mock_event_context: The active event context.

    Yields:
        The EventNamespace instance.
    """
    app = App()
    # State locks are taken through the event context, so the app shares its
    # state manager, as it does when the event processor creates the context.
    app._state_manager = attached_mock_event_context.state_manager
    app._event_processor = Mock(
        # Resolves to the event's future, whose methods `on_event` calls without
        # awaiting: an AsyncMock's would return coroutines nothing awaits.
        enqueue=AsyncMock(return_value=Mock(spec=asyncio.Future)),
        _root_context=EventContext(
            token="", state_manager=app.state_manager, enqueue_impl=AsyncMock()
        ),
    )
    app._session_token_manager = SessionTokenManager("test", secrets=(b"s" * 32,))
    event_namespace = EventNamespace("/event", app)
    event_namespace.emit = AsyncMock()
    async with managed_tokens(event_namespace._token_manager):
        yield event_namespace


@pytest.mark.parametrize("owner", ["current", "replacement", "remote", "missing"])
async def test_disconnect_only_cancels_current_local_socket(
    event_namespace_with_processor_mock: EventNamespace,
    owner: str,
):
    """A stale disconnect must not cancel a replacement connection's page load.

    Args:
        event_namespace_with_processor_mock: Namespace with a mocked processor.
        owner: The socket currently owning the client token.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace._token_manager
    manager.sid_to_token["old-sid"] = "token"
    if owner != "missing":
        manager.token_to_socket["token"] = SocketRecord(
            instance_id="remote" if owner == "remote" else manager.instance_id,
            sid="new-sid" if owner == "replacement" else "old-sid",
        )
    manager.disconnect_token = AsyncMock()
    cleanup = namespace.on_disconnect("old-sid")
    assert cleanup is not None
    await cleanup
    cancel = cast(Mock, namespace.app.event_processor._on_disconnect)
    if owner == "current":
        cancel.assert_called_once_with("token")
    else:
        cancel.assert_not_called()
    assert namespace.on_disconnect("unknown-sid") is None


def _connect_environ() -> dict[str, Any]:
    return {
        "asgi.scope": {
            "headers": [
                (b"origin", b"http://localhost:3000"),
                (b"user-agent", b"test-agent"),
            ],
            "client": ("127.0.0.1", 1234),
        },
    }


_LONGEST_BACKEND_URL = "https://app.example.com/" + "a" * 2023 + "/"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reported", "recorded"),
    [
        ("https://app.example.com/", "https://app.example.com/"),
        ("http://10.0.0.5:8000/api/", "http://10.0.0.5:8000/api/"),
        ("http://[::1]:8000/", "http://[::1]:8000/"),
        (_LONGEST_BACKEND_URL, _LONGEST_BACKEND_URL),
        (_LONGEST_BACKEND_URL + "a/", ""),
        ("https://app.example.com", ""),
        ("https://app.example.com/api", ""),
        ("https://app.example.com/?next=1", ""),
        ("https://app.example.com/#top", ""),
        ("https://app.example.com/?", ""),
        (None, ""),
        (8000, ""),
        ("", ""),
        ("/api/", ""),
        ("javascript:alert(1)//", ""),
        ("ws://app.example.com/", ""),
        ("https://user:pw@app.example.com/", ""),
        ("https:///api/", ""),
        ("http://[::1/", ""),
        ("http://app.example.com:65536/", ""),
        ("https://@app.example.com/", ""),
        ("https://app.example.com/\nforged log line", ""),
        ("https://app.example.com/a b", ""),
        ("https://app.ex\u00e4mple.com/", ""),
    ],
)
async def test_on_connect_records_reported_backend_url(
    token: str,
    event_namespace_with_processor_mock: EventNamespace,
    reported: Any,
    recorded: str,
):
    """The backend url the browser reports at connect reaches every event.

    Only an absolute http(s) url without credentials, as `URL.href` gives it,
    is kept; anything else records no url. An event's own router data cannot
    replace the url its connection reported.

    Args:
        token: A token.
        event_namespace_with_processor_mock: The event namespace fixture.
        reported: The backend url in the CONNECT auth packet, None for none.
        recorded: The backend url the events' router data carries.
    """
    event_namespace = event_namespace_with_processor_mock
    auth: dict[str, Any] = {"token": token}
    if reported is not None:
        auth[constants.CompileVars.CONNECT_AUTH_BACKEND_URL] = reported
    await event_namespace.on_connect("sid1", _connect_environ(), auth)

    payload = _client_event_payload()
    payload["router_data"][constants.RouteVar.BACKEND_URL] = "https://forged.example/"
    await event_namespace.on_event("sid1", payload)

    enqueue_mock = cast(AsyncMock, event_namespace.app.event_processor.enqueue)
    _, event = enqueue_mock.call_args[0]
    assert event.router_data[constants.RouteVar.BACKEND_URL] == recorded


def _client_event_payload() -> dict[str, Any]:
    return {
        "name": "state.hydrate",
        "router_data": {"pathname": "/", "query": {}, "asPath": "/"},
        "payload": {},
    }


@pytest.mark.asyncio
async def test_on_event_uses_connect_time_router_data(
    token: str,
    event_namespace_with_processor_mock: EventNamespace,
):
    """on_event merges the connection-scoped router_data gathered at connect.

    Headers, client IP, and session id are computed once in on_connect; the
    per-event path must not re-read the connection environ at all.

    Args:
        token: A token.
        event_namespace_with_processor_mock: The event namespace fixture.
    """
    event_namespace = event_namespace_with_processor_mock
    await event_namespace.on_connect("sid1", _connect_environ(), {"token": token})
    assert "sid1" in event_namespace._static_router_data

    # The per-event path must not re-read the connection environ.
    event_namespace.app.sio = Mock(
        get_environ=Mock(side_effect=AssertionError("environ must not be consulted"))
    )
    await event_namespace.on_event("sid1", _client_event_payload())

    enqueue_mock = cast(AsyncMock, event_namespace.app.event_processor.enqueue)
    enqueue_mock.assert_called_once()
    assert (
        enqueue_mock.call_args.kwargs["session_token"]
        is event_namespace._sessions["sid1"].session
    )
    enqueued_token, event = enqueue_mock.call_args[0]
    assert enqueued_token == token
    assert event.router_data[constants.RouteVar.CLIENT_TOKEN] == token
    assert event.router_data[constants.RouteVar.SESSION_ID] == "sid1"
    assert event.router_data[constants.RouteVar.CLIENT_IP] == "127.0.0.1"
    assert event.router_data[constants.RouteVar.HEADERS] == {
        "origin": "http://localhost:3000",
        "user-agent": "test-agent",
        "asgi-scope-client": "127.0.0.1",
    }
    assert event.router_data[constants.RouteVar.PATH] == "/404"
    assert event.router_data[constants.RouteVar.QUERY] == {}

    # Disconnect drops the cached connection data.
    event_namespace.on_disconnect("sid1")
    assert "sid1" not in event_namespace._static_router_data


def test_result_event_matches_handler_and_frontend():
    """The result socket event reaches on_result, under the name socket.js emits."""
    assert f"on_{constants.SocketEvent.RESULT}" == EventNamespace.on_result.__name__
    socket_js = (Templates.Dirs.WEB_TEMPLATE / "utils/socket.js").read_text()
    (frontend_name,) = re.findall(
        r'^const RESULT_EVENT = "(.*)";$', socket_js, re.MULTILINE
    )
    assert frontend_name == constants.SocketEvent.RESULT


def test_connect_page_key_matches_frontend():
    """The page id rides in the CONNECT auth packet under the key on_connect reads."""
    socket_js = (Templates.Dirs.WEB_TEMPLATE / "utils/socket.js").read_text()
    assert re.findall(r"^ {6}(\w+): PAGE_ID,$", socket_js, re.MULTILINE) == [
        constants.CompileVars.CONNECT_AUTH_PAGE
    ]


@pytest.mark.asyncio
async def test_on_result_settles_a_call_by_its_request_id(
    event_namespace_with_processor_mock: EventNamespace,
):
    """A result goes to the call with its rid from any socket; a malformed one is dropped.

    Args:
        event_namespace_with_processor_mock: Namespace with a mocked processor.
    """
    namespace = event_namespace_with_processor_mock
    resolve = cast(Mock, namespace.app.event_processor._browser_calls.resolve)
    outcome = {"rid": "r1", "json": "1"}
    # The tab may have been given a new token since, so the sid is not consulted.
    await namespace.on_result("unknown-sid", outcome)
    resolve.assert_called_once_with("r1", outcome)

    resolve.reset_mock()
    await namespace.on_result("sid1")
    await namespace.on_result("sid1", ["r1"])
    await namespace.on_result("sid1", {"rid": 1, "json": "1"})
    resolve.assert_not_called()


def test_page_of_only_for_a_live_socket_on_this_instance(
    event_namespace_with_processor_mock: EventNamespace,
):
    """Browser calls go only to a tab whose socket is live on this instance.

    Args:
        event_namespace_with_processor_mock: Namespace with a mocked processor.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace._token_manager
    manager.token_to_socket["local"] = SocketRecord(
        instance_id=manager.instance_id, sid="sid1"
    )
    manager.token_to_socket["remote"] = SocketRecord(instance_id="other", sid="sid2")
    namespace._sid_pages["sid1"] = PageId("p1")
    tokens = [ClientToken(token) for token in ("local", "remote", "missing")]
    assert [namespace._page_of(token) for token in tokens] == ["p1", None, None]
    # A socket that disconnected has no page, before its token is unlinked.
    namespace.on_disconnect("sid1")
    assert namespace._page_of(tokens[0]) is None


async def _start_browser_call(
    namespace: EventNamespace, processor: EventProcessor
) -> tuple[asyncio.Task[Any], RequestId]:
    """Start an awaited browser call to token ``tok`` and wait for its event to reach the socket.

    Args:
        namespace: The namespace the event is emitted on.
        processor: The event processor that makes the call.

    Returns:
        The task awaiting the call, and its request id.
    """
    sent = asyncio.Event()
    emit = cast(AsyncMock, namespace.emit)
    emit.reset_mock(side_effect=True)
    emit.side_effect = lambda *_args, **_kwargs: sent.set()
    assert processor._root_context is not None
    call_frontend = processor._root_context.call_frontend_impl
    assert call_frontend is not None
    task = asyncio.create_task(
        call_frontend(ClientToken("tok"), Event(name="_call_script", payload={}), None)
    )
    await sent.wait()
    (update,) = [call.args[1] for call in emit.await_args_list]
    return task, update.events[0].payload["rid"]


def _namespace_with_browser_calls() -> tuple[EventNamespace, EventProcessor]:
    """Make an event namespace whose app awaits browser calls with a real event processor.

    Returns:
        The namespace, with a recording emit, and the processor.
    """
    app = App()
    namespace = EventNamespace("/event", app)
    namespace._token_manager = LocalTokenManager()
    namespace.emit = AsyncMock()
    processor = app._event_processor = EventProcessor(browser_call_grace_period=5)
    processor.configure(event_namespace=namespace)
    return namespace, processor


async def _disconnect(namespace: EventNamespace, sid: str) -> None:
    """Disconnect a socket and wait for its token to be unlinked.

    Args:
        namespace: The event namespace.
        sid: The Socket.IO session id.
    """
    cleanup = namespace.on_disconnect(sid)
    assert cleanup is not None
    await cleanup


async def _refused_connect(
    namespace: EventNamespace,
    sid: str,
    page: str,
    during_boot: Callable[[], Awaitable[Any]] | None = None,
) -> None:
    """Connect token ``tok`` from a page with a boot event that fails, refusing the connect.

    Args:
        namespace: The event namespace.
        sid: The Socket.IO session id.
        page: The page load the socket connects from.
        during_boot: Run while the boot event is processed, before it fails.
    """

    async def refuse(sid: str, data: Any) -> None:
        if during_boot is not None:
            await during_boot()
        msg = "bad boot event"
        raise ValueError(msg)

    namespace.on_event = AsyncMock(side_effect=refuse)
    boot = {"name": "state.hydrate_and_load", "payload": {}, "router_data": {}}
    with pytest.raises(ValueError, match=r"^bad boot event$"):
        await namespace.on_connect(
            sid, {}, {"token": "tok", "page": page, "event": boot}
        )


@pytest.mark.asyncio
async def test_browser_calls_follow_their_page_across_socket_connects():
    """An awaited call survives its page reconnecting, and fails at once when the page is gone.

    The socket's connect and disconnect handlers tell the event processor
    which page load each token's socket belongs to.
    """
    namespace, processor = _namespace_with_browser_calls()

    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok", "page": "p1"})
        reconnected, rid = await _start_browser_call(namespace, processor)
        # Another tab connecting with the token while its socket is live is a
        # duplicate, given a new token: it does not fail the first tab's call.
        await namespace.on_connect("dup", {}, {"token": "tok", "page": "p9"})
        assert namespace.sid_to_token["dup"] != "tok"
        await _disconnect(namespace, "sid1")
        await namespace.on_connect("sid2", {}, {"token": "tok", "page": "p1"})
        await namespace.on_result("sid2", {"rid": rid, "json": "1"})
        assert await reconnected == 1

        reloaded, _ = await _start_browser_call(namespace, processor)
        await _disconnect(namespace, "sid2")
        await namespace.on_connect("sid3", {}, {"token": "tok", "page": "p2"})
        with pytest.raises(exceptions.BrowserDisconnectedError) as exc_info:
            await reloaded
        assert str(exc_info.value) == PAGE_REPLACED

        # A reload connecting before its dropped socket is unlinked from the
        # token is given a new token, but its page is gone all the same.
        reloaded_early, _ = await _start_browser_call(namespace, processor)
        cleanup = namespace.on_disconnect("sid3")
        await namespace.on_connect("sid4", {}, {"token": "tok", "page": "p3"})
        assert namespace.sid_to_token["sid4"] != "tok"
        assert await _disconnected(reloaded_early) == (
            exceptions.BrowserDisconnectedError,
            PAGE_REPLACED,
        )
        assert cleanup is not None
        await cleanup
    assert processor._browser_calls._tabs == {}


async def _disconnected(task: asyncio.Task[Any]) -> tuple[type[BaseException], str]:
    """Wait for a browser call to fail, without hanging on one that never does.

    Args:
        task: The task awaiting the call.

    Returns:
        The type and message of the exception the call raised.
    """
    done, _ = await asyncio.wait([task], timeout=1)
    assert done == {task}
    exc = task.exception()
    assert exc is not None
    return type(exc), str(exc)


@pytest.mark.asyncio
async def test_a_frontend_without_a_page_id_fails_browser_calls_at_once():
    """A tab whose frontend predates awaited calls sends no page id, and a call to it fails at once.

    That frontend runs the script but never sends its result back, so the call
    would otherwise wait out its whole timeout.
    """
    namespace, processor = _namespace_with_browser_calls()
    assert processor._root_context is not None
    call_frontend = processor._root_context.call_frontend_impl
    assert call_frontend is not None
    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok"})
        emit = cast(AsyncMock, namespace.emit)
        emit.reset_mock()
        call = call_frontend(
            ClientToken("tok"), Event(name="_call_script", payload={}), None
        )
        with pytest.raises(exceptions.BrowserDisconnectedError) as exc_info:
            await asyncio.wait_for(call, 1)
    assert str(exc_info.value) == (
        "`_call_script` cannot run in the browser tab: the page runs a frontend "
        "built by an older version of Reflex, which cannot return a result. "
        "Rebuild the frontend (restart `reflex run`, or export the app again) "
        "and reload the page."
    )
    emit.assert_not_awaited()
    assert processor._browser_calls._futures == {}


@pytest.mark.asyncio
async def test_a_refused_reconnect_keeps_browser_calls_waiting_for_their_page():
    """A connect whose boot event fails counts as a disconnect for the tab's calls.

    A call can start while the boot event runs, but a refused connect never
    reaches on_disconnect: the calls must still fail once another page
    connects with the token.
    """
    namespace, processor = _namespace_with_browser_calls()
    during_boot: list[asyncio.Task[Any]] = []

    async def start_call() -> None:
        during_boot.append((await _start_browser_call(namespace, processor))[0])

    replaced = (exceptions.BrowserDisconnectedError, PAGE_REPLACED)
    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok", "page": "p1"})
        before_drop, _ = await _start_browser_call(namespace, processor)
        await _disconnect(namespace, "sid1")
        await _refused_connect(namespace, "sid2", "p1")
        await namespace.on_connect("sid3", {}, {"token": "tok", "page": "p2"})
        assert await _disconnected(before_drop) == replaced

        await _disconnect(namespace, "sid3")
        await _refused_connect(namespace, "sid4", "p2", during_boot=start_call)
        await namespace.on_connect("sid5", {}, {"token": "tok", "page": "p3"})
        assert await _disconnected(during_boot[0]) == replaced
    assert processor._browser_calls._tabs == {}


@pytest.mark.asyncio
async def test_refused_reconnects_do_not_extend_the_grace_period():
    """The grace period runs from the disconnect until a connect is accepted.

    A tab whose connects keep being refused retries faster than the grace
    period: restarting it on each would keep its calls waiting forever.
    """
    namespace, processor = _namespace_with_browser_calls()
    tabs = processor._browser_calls._tabs
    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok", "page": "p1"})
        call, rid = await _start_browser_call(namespace, processor)
        await _disconnect(namespace, "sid1")
        timer = tabs[ClientToken("tok")].grace_timer
        assert timer is not None
        for sid in ("sid2", "sid3"):
            await _refused_connect(namespace, sid, "p1")
            assert tabs[ClientToken("tok")].grace_timer is timer
            assert not timer.cancelled()
        # A socket without a token is no tab coming back.
        await namespace.on_connect("no-token", {}, {"page": "p1"})
        assert not timer.cancelled()
        await namespace.on_connect("sid4", {}, {"token": "tok", "page": "p1"})
        assert timer.cancelled()
        assert tabs[ClientToken("tok")].grace_timer is None
        await namespace.on_result("sid4", {"rid": rid, "json": "1"})
        assert await call == 1
    assert tabs == {}


@pytest.mark.asyncio
async def test_a_tab_reconnecting_under_a_new_token_keeps_its_browser_calls():
    """A tab whose old socket lingers half-open reconnects under a new token; reaping the old socket does not fail its calls.

    The server still links the token to the old socket, so the reconnect of
    the same page load is given a new token, and the old socket disconnects
    only when its pings time out.
    """
    namespace, processor = _namespace_with_browser_calls()
    processor.browser_call_grace_period = 0
    async with processor:
        await namespace.on_connect("sid1", {}, {"token": "tok", "page": "p1"})
        call, rid = await _start_browser_call(namespace, processor)
        await namespace.on_connect("sid2", {}, {"token": "tok", "page": "p1"})
        assert namespace.sid_to_token["sid2"] != "tok"
        await _disconnect(namespace, "sid1")
        await asyncio.sleep(0)
        assert not call.done()
        await namespace.on_result("sid2", {"rid": rid, "json": b"1"})
        assert await call == 1
    assert processor._browser_calls._tabs == {}


@pytest.mark.asyncio
async def test_link_token_to_sid_records_the_connecting_identity(
    token: str,
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
):
    """The session var carries the token the state was loaded under.

    Duplicate-token handling hands back a fresh token, and the state is loaded
    under it. Leaving `rx_router_session.client_token` empty until the first event
    would let anything reading it in between -- a background task, a
    shared-state link -- address the wrong state tree.

    Args:
        token: A token.
        event_namespace_with_processor_mock: The event namespace fixture.
        mocker: pytest-mock fixture.
    """
    event_namespace = event_namespace_with_processor_mock
    state = Mock()
    state.router_data = {}
    mocker.patch.object(
        event_namespace.app.state_manager,
        "modify_state",
        Mock(return_value=AsyncMock(__aenter__=AsyncMock(return_value=state))),
    )

    # No duplicate: the connecting token is recorded.
    await event_namespace.link_token_to_sid("sid1", token)
    assert state.router_data[constants.RouteVar.CLIENT_TOKEN] == token
    assert state.rx_router_session.client_token == token
    assert state.rx_router_session.session_id == "sid1"

    # Duplicate: the *new* token is recorded, not the one the client sent.
    # The duplicate branch emits the replacement token to the client, which
    # needs a server the bare namespace does not have.
    event_namespace.emit = AsyncMock()  # pyright: ignore[reportAttributeAccessIssue]
    new_token = "a-fresh-token"
    mocker.patch.object(
        event_namespace._token_manager,
        "link_token_to_sid",
        AsyncMock(return_value=new_token),
    )
    await event_namespace.link_token_to_sid("sid2", token)
    assert state.router_data[constants.RouteVar.CLIENT_TOKEN] == new_token
    assert state.rx_router_session.client_token == new_token
    assert state.rx_router_session.session_id == "sid2"


@pytest.mark.asyncio
async def test_link_token_to_sid_updates_a_state_an_earlier_event_held(
    token: str,
    event_namespace_with_processor_mock: EventNamespace,
):
    """Reconnecting updates the session of a state an earlier event had locked.

    The in-memory state manager hands back the same instance, still bound to
    the event context that last held its lock.

    Args:
        token: A token.
        event_namespace_with_processor_mock: The event namespace fixture.
    """
    event_namespace = event_namespace_with_processor_mock
    app = event_namespace.app
    assert app._state is not None
    state_token = BaseStateToken(ident=token, cls=app._state)
    async with app._event_processor._root_context.fork(token=token).modify_state(  # pyright: ignore[reportOptionalMemberAccess]
        state_token
    ):
        pass

    await event_namespace.link_token_to_sid("sid1", token)

    # Read as the next event does: with oplock, a lease holder writes back
    # lazily, so `get_state` could still read the stored copy.
    async with app.state_manager.modify_state(state_token) as state:
        assert state.rx_router_session.session_id == "sid1"
        assert state.rx_router_session.client_token == token


@pytest.mark.asyncio
async def test_on_event_does_not_share_the_cached_headers(
    token: str,
    event_namespace_with_processor_mock: EventNamespace,
):
    """Each event gets its own headers mapping, not the cached one.

    The headers reach `state.router_data`, a plain mutable dict, so sharing
    the cached mapping would let a handler mutating it corrupt the connection
    cache for every later event on the socket.

    Args:
        token: A token.
        event_namespace_with_processor_mock: The event namespace fixture.
    """
    event_namespace = event_namespace_with_processor_mock
    await event_namespace.on_connect("sid1", _connect_environ(), {"token": token})
    cached_headers = event_namespace._static_router_data["sid1"][
        constants.RouteVar.HEADERS
    ]

    await event_namespace.on_event("sid1", _client_event_payload())
    enqueue_mock = cast(AsyncMock, event_namespace.app.event_processor.enqueue)
    _, event = enqueue_mock.call_args[0]
    event_headers = event.router_data[constants.RouteVar.HEADERS]

    assert event_headers == cached_headers
    assert event_headers is not cached_headers
    # Mutating what the handler sees must not reach the connection cache.
    event_headers["user-agent"] = "mutated"
    assert cached_headers["user-agent"] == "test-agent"

    enqueue_mock.reset_mock()
    await event_namespace.on_event("sid1", _client_event_payload())
    _, next_event = enqueue_mock.call_args[0]
    assert (
        next_event.router_data[constants.RouteVar.HEADERS]["user-agent"] == "test-agent"
    )


@pytest.mark.asyncio
async def test_on_event_falls_back_to_environ_without_connect(
    token: str,
    event_namespace_with_processor_mock: EventNamespace,
):
    """on_event computes and caches the static router_data if connect was missed.

    Args:
        token: A token.
        event_namespace_with_processor_mock: The event namespace fixture.
    """
    event_namespace = event_namespace_with_processor_mock
    await event_namespace._token_manager.link_token_to_sid(token, "sid1")
    event_namespace.app.sio = Mock(get_environ=Mock(return_value=_connect_environ()))

    await event_namespace.on_event("sid1", _client_event_payload())
    await event_namespace.on_event("sid1", _client_event_payload())

    # The environ is only consulted once; the result is cached for the sid.
    event_namespace.app.sio.get_environ.assert_called_once()
    enqueue_mock = cast(AsyncMock, event_namespace.app.event_processor.enqueue)
    assert enqueue_mock.call_count == 2
    for call in enqueue_mock.call_args_list:
        assert call.kwargs["session_token"] is None
        _, event = call[0]
        assert event.router_data[constants.RouteVar.SESSION_ID] == "sid1"
        assert (
            event.router_data[constants.RouteVar.HEADERS]["user-agent"] == "test-agent"
        )


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
@pytest.mark.parametrize("cookie", ["missing", "invalid", "valid"])
@pytest.mark.parametrize("client", ["missing", "bound", "foreign", "shared"])
async def test_connect_session_authorization(
    event_namespace_with_processor_mock: EventNamespace,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
    mode: str,
    cookie: str,
    client: str,
):
    """Connection tokens are replaced before state access when enforcement requires it.

    A token in the namespace of shared states is replaced in every mode, so a
    client never connects to the state of a shared token.

    Args:
        event_namespace_with_processor_mock: The connected namespace fixture.
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
        mode: The authorization policy.
        cookie: The cookie validity.
        client: The incoming client token's binding.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    browser_session = manager.create()
    if client == "missing":
        incoming = ""
    elif client == "shared":
        incoming = f"{SHARED_TOKEN_PREFIX}lobby"
    else:
        incoming = manager.create_client_token(
            browser_session if client == "bound" else manager.create()
        )
    state = Mock(router_data={})
    accesses = []

    @contextlib.asynccontextmanager
    async def modify_state(token):
        """Check authorization at the first state access.

        Args:
            token: The requested state token.

        Yields:
            A minimal mutable state.
        """
        context = EventContext.get()
        assert context.token == token.ident
        socket_session = namespace._sessions.get("sid")
        assert context.session_token is (
            socket_session.session if socket_session is not None else None
        )
        if mode == "enforce":
            assert context.session_token is not None
            assert context.session_token.authorizes(token.ident)
        accesses.append(token.ident)
        yield state

    mocker.patch.object(namespace.app.state_manager, "modify_state", modify_state)
    scope = _connect_environ()["asgi.scope"]
    scope["type"] = "websocket"
    if cookie != "missing":
        credential = manager.encode(browser_session) if cookie == "valid" else "invalid"
        scope["headers"].append((
            b"cookie",
            f"__Host-{manager.cookie_name}={credential}".encode(),
        ))

    async def connect(scope, receive, send):
        """Pass the validated handshake into Socket.IO."""
        await namespace.on_connect("sid", {"asgi.scope": scope}, {"token": incoming})

    await SessionMiddleware(connect, manager)(scope, AsyncMock(), AsyncMock())
    emitted = {
        call.args[0]: call.args[1]
        for call in cast(AsyncMock, namespace.emit).call_args_list
    }
    replacement_expected = client in ("missing", "shared") or (
        mode == "enforce" and (cookie != "valid" or client != "bound")
    )
    assert ("new_token" in emitted) is replacement_expected
    assert ("session_token" in emitted) is (mode != "off" and cookie != "valid")
    if mode != "off":
        session = namespace._sessions["sid"].session
        if cookie == "valid":
            assert session.id == browser_session.id
        if "session_token" in emitted:
            issued = manager.decode(emitted["session_token"], exchange=True)
            assert issued is not None
            assert issued.id == session.id
    else:
        assert not namespace._sessions
    token = emitted.get("new_token", incoming)
    assert accesses == ([token] if token else [])
    if token:
        assert namespace.sid_to_token["sid"] == token


async def test_link_rejects_foreign_client_before_state_access(
    event_namespace_with_processor_mock: EventNamespace,
    monkeypatch: pytest.MonkeyPatch,
    mocker: MockerFixture,
):
    """Direct token linking must not load or register an unauthorized client.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        monkeypatch: Environment fixture.
        mocker: Mock fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    namespace._sessions["sid"] = _SocketSession(manager.create(), 0, False)
    foreign_token = manager.create_client_token(manager.create())
    link = mocker.patch.object(
        namespace._token_manager, "link_token_to_sid", new_callable=AsyncMock
    )
    modify = mocker.patch.object(namespace.app.state_manager, "modify_state")
    with pytest.raises(exceptions.SessionAuthorizationError):
        await namespace.link_token_to_sid("sid", foreign_token)
    link.assert_not_called()
    modify.assert_not_called()


async def test_duplicate_client_stays_bound_to_session(
    event_namespace_with_processor_mock: EventNamespace,
    monkeypatch: pytest.MonkeyPatch,
):
    """Duplicate-tab replacement tokens retain the requesting session's binding.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        monkeypatch: Environment fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    session = manager.create()
    token = manager.create_client_token(session)
    environ = _connect_environ()
    environ["asgi.scope"]["reflex.session"] = session
    await namespace.on_connect("sid1", environ, {"token": token})
    await namespace.on_connect("sid2", environ, {"token": token})
    replacement = namespace.sid_to_token["sid2"]
    assert replacement != token
    assert session.authorizes(replacement)
    assert namespace.sid_to_token["sid1"] == token
    cast(AsyncMock, namespace.emit).assert_awaited_once_with(
        "new_token", replacement, to="sid2"
    )


async def test_session_refresh_notice_is_throttled(
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
):
    """A connection requests cookie refresh at the interval, preserving event context.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        mocker: Mock fixture.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    session = manager.create()
    token = manager.create_client_token(session)
    environ = _connect_environ()
    environ["asgi.scope"]["reflex.session"] = session
    await namespace.on_connect("sid", environ, {"token": token})
    now = mocker.patch(
        "reflex.app.time.time",
        return_value=session.issued_at + manager.refresh_interval - 1,
    )
    await namespace.on_event("sid", _client_event_payload())
    cast(AsyncMock, namespace.emit).assert_not_called()
    now.return_value += 2
    await namespace.on_event("sid", _client_event_payload())
    await namespace.on_event("sid", _client_event_payload())
    cast(AsyncMock, namespace.emit).assert_awaited_once_with(
        "session_refresh", to="sid"
    )
    enqueue = cast(AsyncMock, namespace.app.event_processor.enqueue)
    assert all(
        call.kwargs["session_token"] is session for call in enqueue.call_args_list
    )
    task = namespace.on_disconnect("sid")
    if task is not None:
        await task
    assert "sid" not in namespace._sessions


async def test_socket_without_cookie_renews_its_session_in_band(
    event_namespace_with_processor_mock,
    mocker,
):
    """A socket that connected without a cookie renews through an exchange credential."""
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    # A cookie lifetime below the maximum session age leaves room to renew.
    mocker.patch.object(manager, "ttl", 100)
    await namespace.on_connect("sid", _connect_environ())
    session = namespace._sessions["sid"].session
    token = namespace.sid_to_token["sid"]
    emitted = cast(AsyncMock, namespace.emit)
    mocker.patch("reflex_base.session.time.time", return_value=session.expires_at + 1)
    assert manager.decode(manager.encode(session)) is None
    await namespace.on_session_refresh("sid")
    credential = emitted.call_args.args[1]
    # The socket credential is for one exchange and is not valid as a cookie.
    assert manager.decode(credential) is None
    renewed = manager.decode(credential, exchange=True)
    assert renewed is not None
    assert renewed.id == session.id
    assert renewed.authorizes(token)
    # The stored session has the full lifetime; the credential has one minute.
    stored = namespace._sessions["sid"].session
    assert stored.id == renewed.id
    assert stored.expires_at > renewed.expires_at
    emitted.reset_mock()
    task = namespace.on_disconnect("sid")
    if task is not None:
        await task
    await namespace.on_session_refresh("sid")
    emitted.assert_not_called()


async def test_socket_with_cookie_never_gets_a_credential(
    event_namespace_with_processor_mock,
    mocker,
):
    """A socket that connected with a cookie renews over HTTP, also after expiry.

    The backend keeps the session as it was at connect and cannot see later
    renewals of the cookie. The session endpoint can: it renews a valid cookie
    and issues a new session for an expired one.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    mocker.patch.object(manager, "ttl", 100)
    session = manager.create()
    environ = _connect_environ()
    environ["asgi.scope"]["reflex.session"] = session
    await namespace.on_connect(
        "sid", environ, {"token": manager.create_client_token(session)}
    )
    emitted = cast(AsyncMock, namespace.emit)
    emitted.reset_mock()
    mocker.patch("reflex.app.time.time", return_value=session.expires_at + 1)

    await namespace.on_session_refresh("sid")

    emitted.assert_awaited_once_with("session_token", None, to="sid")
    assert namespace._sessions["sid"].session is session


@pytest.mark.parametrize("cookie", [True, False])
async def test_session_refresh_sends_credential_only_without_a_valid_cookie(
    event_namespace_with_processor_mock: EventNamespace,
    cookie: bool,
):
    """A socket that connected with a valid cookie renews it over HTTP.

    The browser holds that credential in an HttpOnly cookie, so the socket does
    not send it to page scripts. A socket that connected without a cookie gets
    the credential in-band, because the browser has no other copy.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        cookie: Whether the socket connected with a valid session cookie.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    environ = _connect_environ()
    session = manager.create() if cookie else None
    environ["asgi.scope"]["reflex.session"] = session
    await namespace.on_connect("sid", environ)
    emitted = cast(AsyncMock, namespace.emit)
    emitted.reset_mock()

    await namespace.on_session_refresh("sid")

    emitted.assert_awaited_once()
    event, credential = emitted.call_args.args
    assert event == "session_token"
    if cookie:
        assert credential is None
        assert namespace._sessions["sid"].session is session
    else:
        renewed = manager.decode(credential, exchange=True)
        assert renewed is not None
        assert renewed.id == namespace._sessions["sid"].session.id
    task = namespace.on_disconnect("sid")
    if task is not None:
        await task
    assert "sid" not in namespace._sessions


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
async def test_shared_state_link_never_reaches_client_state(
    monkeypatch: pytest.MonkeyPatch,
    clean_registration_context: RegistrationContext,
    mode: str,
):
    """A shared state link reaches the shared state of its token, never a client's.

    Shared states are stored apart from client states, so a link to a client
    token, signed, a legacy UUID or any other string a client used, gets an
    empty shared state of that name and leaves the client's state alone.
    Tokens that differ only by encoding stay apart.

    Args:
        monkeypatch: Environment fixture; restores root metadata.
        clean_registration_context: Isolate the temporary shared state class.
        mode: The session token mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)
    monkeypatch.setattr(
        State, "_always_dirty_substates", State._always_dirty_substates.copy()
    )

    class DraftState(rx.SharedState):
        draft: str = ""

    app = App(_state=State)
    state_manager = app._state_manager = StateManagerMemory()
    app._event_processor = Mock(
        _root_context=EventContext(
            token="",
            session_token=SessionToken.SYSTEM,
            state_manager=state_manager,
            enqueue_impl=AsyncMock(),
        )
    )
    app._event_namespace = AsyncMock()
    manager = SessionTokenManager("link", secrets=(b"s" * 32,))
    attacker_session = manager.create()
    attacker = manager.create_client_token(attacker_session)
    # A signed client token, the UUID token of an older Reflex or of the off
    # mode, and a token that a client chose under warn or off.
    victims = (
        manager.create_client_token(manager.create()),
        str(uuid.uuid4()),
        "lobby",
    )
    for victim in victims:
        async with app.modify_state(
            BaseStateToken(ident=victim, cls=DraftState),
            session_token=SessionToken.SYSTEM,
        ) as root_state:
            (await root_state.get_state(DraftState)).draft = "secret"
    targets = (*victims, "room_1", "room%5F1", "r" * 300)

    for target in targets:
        async with app.modify_state(
            BaseStateToken(ident=attacker, cls=DraftState),
            session_token=attacker_session,
        ) as root_state:
            linked = await (await root_state.get_state(DraftState))._link_to(target)
            assert linked.draft == ""
            assert linked._linked_to == target
            linked.draft = f"written to {target}"

    for victim in victims:
        async with app.modify_state(
            BaseStateToken(ident=victim, cls=DraftState),
            session_token=SessionToken.SYSTEM,
        ) as root_state:
            assert (await root_state.get_state(DraftState)).draft == "secret"
    for target in targets:
        async with app.modify_state(
            DraftState.shared_state_token(target), session_token=SessionToken.SYSTEM
        ) as root_state:
            assert (
                await root_state.get_state(DraftState)
            ).draft == f"written to {target}"
    await asyncio.gather(*UPDATE_OTHER_CLIENT_TASKS)


async def test_socket_sends_a_session_past_its_maximum_age_to_the_endpoint(
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
):
    """A socket whose session reached the maximum age renews at the session endpoint.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        mocker: Mock fixture.
    """
    namespace = event_namespace_with_processor_mock
    manager = namespace.app._session_token_manager
    await namespace.on_connect("sid", _connect_environ())
    session = namespace._sessions["sid"].session
    emitted = cast(AsyncMock, namespace.emit)
    emitted.reset_mock()
    mocker.patch(
        "reflex.app.time.time", return_value=session.created_at + manager.max_age
    )

    await namespace.on_session_refresh("sid")

    # The session endpoint issues the new session; the socket sends no credential.
    emitted.assert_awaited_once_with("session_token", None, to="sid")
    assert namespace._sessions["sid"].session is session


async def test_failed_token_link_leaves_no_socket_session(
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
):
    """A connect that fails while linking its token keeps no session record.

    A refused connect never reaches on_disconnect, so nothing else removes it.

    Args:
        event_namespace_with_processor_mock: The namespace fixture.
        mocker: Mock fixture.
    """
    namespace = event_namespace_with_processor_mock
    mocker.patch.object(
        namespace, "link_token_to_sid", side_effect=RuntimeError("link failed")
    )
    with pytest.raises(RuntimeError) as error:
        await namespace.on_connect("sid", _connect_environ())
    assert str(error.value) == "link failed"
    assert namespace._sessions == {}


def test_session_manager_uses_the_configured_lifetimes(
    monkeypatch: pytest.MonkeyPatch,
):
    """The app passes each session lifetime setting to its session manager.

    Args:
        monkeypatch: Config override fixture.
    """
    config = rx.Config(
        app_name="lifetimes",
        session_token_ttl=100,
        session_token_refresh_interval=25,
        session_token_max_age=300,
    )
    monkeypatch.setattr("reflex.app.get_config", lambda: config)
    app = App()
    app._api = Starlette()
    app._add_default_endpoints()
    manager = app._session_token_manager
    assert (manager.ttl, manager.refresh_interval, manager.max_age) == (100, 25, 300)


@pytest.mark.parametrize("mode", ["off", "warn", "enforce"])
async def test_connect_needs_no_event_context(
    monkeypatch: pytest.MonkeyPatch, mode: str
):
    """A socket connects when no event context is set.

    A harness that drives the namespace directly, such as the benchmarks, has
    no request scope.

    Args:
        monkeypatch: Environment fixture.
        mode: The session token mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    app = App(_state=State)
    app._state_manager = StateManagerMemory()
    app._session_token_manager = SessionTokenManager("connect", secrets=(b"s" * 32,))
    namespace = EventNamespace("/event", app)
    namespace._token_manager = LocalTokenManager()
    namespace.emit = AsyncMock()

    await namespace.on_connect("sid", _connect_environ())

    token = namespace.sid_to_token["sid"]
    assert namespace.token_to_sid == {token: "sid"}
    assert ("sid" in namespace._sessions) is (mode != "off")


def _dropped_result_warning(label: str) -> str:
    """The full warning for a frontend event whose return value is dropped.

    Args:
        label: How the warning names the handler.

    Returns:
        The expected warning message.
    """
    return (
        f"Event handler {label} returned a value, but it was triggered from the "
        "frontend, so the value is dropped: only backend code that awaits the "
        "handler receives its return value. Return None or events to chain from "
        "a handler used as an event trigger."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("outcome", "warns"),
    [
        (42, True),
        ({"rows": []}, True),
        (None, False),
        ([], False),
        ("raise", False),
        ("cancel", False),
    ],
)
async def test_on_event_warns_once_in_dev_when_a_frontend_result_is_dropped(
    token: str,
    clean_registration_context: RegistrationContext,
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
    outcome: Any,
    warns: bool,
):
    """A value returned by a handler the frontend triggered warns, once per handler.

    Only backend code awaiting a handler receives its return value. ``[]`` is
    how a handler said "no events" before return values were results, so it
    does not warn.

    Args:
        token: A token.
        clean_registration_context: Keeps the test's state out of the shared
            registration context; the app below is created inside it.
        event_namespace_with_processor_mock: The event namespace fixture.
        mocker: pytest-mock fixture.
        outcome: What the event's future resolves to, or how it ends.
        warns: Whether the dropped value is warned about.
    """

    class DroppedResultState(rx.State):
        @rx.event
        def handler(self):
            pass

    event_namespace = event_namespace_with_processor_mock
    assert event_namespace.app._registration_context is clean_registration_context
    await event_namespace._token_manager.link_token_to_sid(token, "sid1")
    event_namespace.app.sio = Mock(get_environ=Mock(return_value=_connect_environ()))
    warn = mocker.patch("reflex.app.logger.warning")
    loop = asyncio.get_running_loop()
    futures = [loop.create_future(), loop.create_future()]
    enqueue_mock = cast(AsyncMock, event_namespace.app.event_processor.enqueue)
    enqueue_mock.side_effect = futures
    payload = {
        **_client_event_payload(),
        "name": format.format_event_handler(
            DroppedResultState.event_handlers["handler"]
        ),
    }
    for future in futures:
        await event_namespace.on_event("sid1", payload)
        if outcome == "raise":
            future.set_exception(ValueError("handler failed"))
        elif outcome == "cancel":
            future.cancel()
        else:
            future.set_result(outcome)
    await asyncio.sleep(0)

    if not warns:
        warn.assert_not_called()
        return
    warn.assert_called_once_with(
        _dropped_result_warning(
            "test_on_event_warns_once_in_dev_when_a_frontend_result_is_dropped"
            ".<locals>.DroppedResultState.handler"
        )
    )


@pytest.mark.asyncio
async def test_on_event_does_not_watch_frontend_results_in_prod(
    token: str,
    monkeypatch: pytest.MonkeyPatch,
):
    """In prod, a frontend event's future gets no callback: the check is dev only.

    Args:
        token: A token.
        monkeypatch: pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", constants.Env.PROD.value)
    app = App()
    future = Mock()
    app._event_processor = Mock(enqueue=AsyncMock(return_value=future))
    event_namespace = EventNamespace("/event", app)
    async with managed_tokens(event_namespace._token_manager):
        await event_namespace._token_manager.link_token_to_sid(token, "sid1")
        event_namespace.app.sio = Mock(
            get_environ=Mock(return_value=_connect_environ())
        )
        await event_namespace.on_event("sid1", _client_event_payload())
    cast(AsyncMock, app.event_processor.enqueue).assert_awaited_once()
    future.add_done_callback.assert_not_called()


@pytest.mark.asyncio
async def test_dropped_result_warning_names_an_unregistered_event(  # noqa: RUF029
    event_namespace_with_processor_mock: EventNamespace,
    mocker: MockerFixture,
):
    """An event missing from the app's registry is named by its event name.

    Args:
        event_namespace_with_processor_mock: The event namespace fixture.
        mocker: pytest-mock fixture.
    """
    warn = mocker.patch("reflex.app.logger.warning")
    future = asyncio.get_running_loop().create_future()
    future.set_result(42)
    event_namespace_with_processor_mock._warn_dropped_result(
        "unregistered_state.handler", future
    )
    warn.assert_called_once_with(_dropped_result_warning("unregistered_state.handler"))


@pytest.mark.parametrize("compile_raises", [False, True])
def test_compile_releases_memo_naming_caches(
    mocker: MockerFixture, compile_raises: bool
):
    """``App._compile`` must release the memo-naming caches on every path.

    The CLI and export paths reach ``_compile`` through
    ``prerequisites.get_compiled_app`` and never touch ``App.__call__``, so the
    release has to sit in the compile lifecycle -- and in a ``finally``, so a
    failed compile does not leave the caches behind either.
    """
    from reflex_base.utils.deterministic_hash import (
        _hash_str_encodings,
        clear_hash_caches,
    )

    app = App()

    def fake_compile_app(*_args: Any, **_kwargs: Any) -> bool:
        # Stand in for the naming work a real compile does.
        _hash_str_encodings["probe"] = b"probe"
        if compile_raises:
            msg = "compile blew up"
            raise RuntimeError(msg)
        return True

    mocker.patch("reflex.compiler.compiler.compile_app", side_effect=fake_compile_app)
    clear_hash_caches()

    with pytest.raises(RuntimeError) if compile_raises else contextlib.nullcontext():
        app._compile()

    assert not _hash_str_encodings


@pytest.mark.asyncio
async def test_on_connect_processes_boot_event_from_auth(
    event_namespace_with_processor_mock: EventNamespace,
):
    """The hydrate event carried in the socket.io CONNECT packet is processed on connect.

    As the connection's first event it records the new sid and token on the
    state, so the connect does not load and save the state tree for that
    first; a connect without a boot event still does.

    Args:
        event_namespace_with_processor_mock: The event namespace with session support.
    """
    event_namespace = event_namespace_with_processor_mock
    event_namespace._token_manager = Mock()
    event_namespace._token_manager.link_token_to_sid = AsyncMock(return_value=None)
    event_namespace.on_event = AsyncMock()
    state = Mock(router_data={})
    modify_state = event_namespace.app.state_manager.modify_state = Mock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=state))
    )
    boot_event = {"name": "state.hydrate_and_load", "payload": {}, "router_data": {}}

    await event_namespace.on_connect(
        "new_sid", {}, {"event": boot_event, "token": "abc"}
    )
    event_namespace._token_manager.link_token_to_sid.assert_awaited_once_with(
        "abc", "new_sid", token_factory=unittest.mock.ANY
    )
    event_namespace.on_event.assert_awaited_once_with("new_sid", boot_event)
    modify_state.assert_not_called()

    # Without a boot event nothing is processed, and the connect records the
    # new sid and token on the state itself.
    event_namespace.on_event.reset_mock()
    await event_namespace.on_connect("new_sid", {}, {"token": "abc"})
    await event_namespace.on_connect("new_sid", {}, {"event": None, "token": "abc"})
    event_namespace.on_event.assert_not_awaited()
    assert modify_state.call_count == 2
    assert state.router_data[constants.RouteVar.SESSION_ID] == "new_sid"
    assert state.router_data[constants.RouteVar.CLIENT_TOKEN] == "abc"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("environ", "auth", "kept"),
    [
        # The frontend sends the token in the CONNECT auth payload.
        ({}, {"token": "abc"}, True),
        # A URL token next to it is ignored.
        ({"QUERY_STRING": "token=url"}, {"token": "abc"}, True),
        # A token only in the URL is not read: the client gets a new one.
        ({"QUERY_STRING": "EIO=4&token=abc"}, None, False),
        ({"QUERY_STRING": "token=abc"}, {"event": None}, False),
        # A client-supplied token that is not a string is not used.
        ({}, {"token": 123}, False),
    ],
)
async def test_on_connect_reads_token_from_auth_payload(
    event_namespace_with_processor_mock: EventNamespace,
    monkeypatch: pytest.MonkeyPatch,
    environ: dict[str, str],
    auth: dict[str, Any] | None,
    kept: bool,
):
    """The client token comes from the CONNECT auth payload, never the socket URL.

    Warn mode keeps any presented token, so a replaced token means none was read.

    Args:
        event_namespace_with_processor_mock: The event namespace with session support.
        monkeypatch: The pytest monkeypatch fixture.
        environ: The handshake request information.
        auth: The CONNECT auth payload.
        kept: Whether the connect keeps the token "abc" instead of issuing one.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "warn")
    event_namespace = event_namespace_with_processor_mock
    event_namespace._token_manager = Mock()
    event_namespace._token_manager.link_token_to_sid = AsyncMock(return_value=None)
    event_namespace.app.state_manager.modify_state = Mock(
        return_value=AsyncMock(__aenter__=AsyncMock(return_value=Mock(router_data={})))
    )

    await event_namespace.on_connect("new_sid", environ, auth)

    emitted = cast(AsyncMock, event_namespace.emit).await_args_list
    issued = [call.args[1] for call in emitted if call.args[0] == "new_token"]
    assert [call.args[0] for call in emitted] == (
        ["session_token"] if kept else ["new_token", "session_token"]
    )
    event_namespace._token_manager.link_token_to_sid.assert_awaited_once_with(
        "abc" if kept else issued[0], "new_sid", token_factory=unittest.mock.ANY
    )


@pytest.mark.asyncio
async def test_on_connect_accepts_non_utf8_header_value(
    event_namespace: EventNamespace, monkeypatch: pytest.MonkeyPatch
):
    """A non-UTF-8 request header value does not abort websocket connect.

    Args:
        event_namespace: The event namespace.
        monkeypatch: Pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "off")
    event_namespace._token_manager = Mock()
    event_namespace._token_manager.link_token_to_sid = AsyncMock(return_value=None)
    event_namespace.on_event = AsyncMock()

    await event_namespace.on_connect(
        "new_sid",
        {"asgi.scope": {"headers": [(b"x-name", b"\xe9")]}},
        {"event": {"name": "state.hydrate_and_load", "payload": {}}, "token": "abc"},
    )

    assert (
        event_namespace._static_router_data["new_sid"][constants.RouteVar.HEADERS][
            "x-name"
        ]
        == "é"
    )


def _schema_checking_namespace(
    event_namespace: EventNamespace, backend_schema: str
) -> tuple[AsyncMock, AsyncMock]:
    """Prepare an event namespace for on_connect with a known backend schema.

    Args:
        event_namespace: The event namespace.
        backend_schema: The frontend schema hash the backend's state tree has.

    Returns:
        The mocks installed as the namespace's ``on_event`` and ``emit``.
    """
    event_namespace._token_manager = Mock()
    event_namespace._token_manager.link_token_to_sid = AsyncMock(return_value=None)
    on_event = event_namespace.on_event = AsyncMock()
    emit = event_namespace.emit = AsyncMock()
    cast(Any, event_namespace.app)._state = Mock(
        _to_frontend_schema=Mock(return_value=backend_schema)
    )
    return on_event, emit


@pytest.mark.asyncio
async def test_on_connect_reports_state_schema_mismatch(
    event_namespace: EventNamespace,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    """A frontend compiled for another state tree is told once, and still hydrates.

    Args:
        event_namespace: The event namespace.
        caplog: pytest fixture capturing backend log records.
        monkeypatch: Environment fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "off")
    on_event, emit = _schema_checking_namespace(event_namespace, "backend-schema")
    boot_event = {"name": "state.hydrate_and_load", "payload": {}, "router_data": {}}

    with caplog.at_level(logging.WARNING, logger="reflex"):
        await event_namespace.on_connect(
            "new_sid",
            {},
            {"event": boot_event, "state_schema": "frontend-schema", "token": "abc"},
        )

    emit.assert_awaited_once_with(
        "state_mismatch",
        {"backend": "backend-schema", "reload_cooldown_ms": 10_000},
        to="new_sid",
    )
    on_event.assert_awaited_once_with("new_sid", boot_event)
    app_warnings = [
        r.getMessage()
        for r in caplog.records
        if r.name == "reflex.app" and r.levelno == logging.WARNING
    ]
    assert len(app_warnings) == 1
    assert "frontend-schema" in app_warnings[0]
    assert "backend-schema" in app_warnings[0]
    assert "new_sid" in app_warnings[0]

    # The client-supplied hash is sanitized and bounded before it is logged.
    caplog.clear()
    await event_namespace.on_connect(
        "new_sid",
        {},
        {
            "event": boot_event,
            "state_schema": "x\nforged line [bold]" + "y" * 500,
            "token": "abc",
        },
    )
    (message,) = [
        r.getMessage()
        for r in caplog.records
        if r.name == "reflex.app" and r.levelno == logging.WARNING
    ]
    assert "forged" in message
    assert "\n" not in message
    assert "\\[bold]" in message
    assert "(truncated)" in message
    assert len(message) < 400


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "auth",
    [
        pytest.param(
            {
                "event": {"name": "state.hydrate_and_load"},
                "state_schema": "same",
                "token": "abc",
            },
            id="matching",
        ),
        pytest.param(
            {"event": {"name": "state.hydrate_and_load"}, "token": "abc"},
            id="old-frontend",
        ),
        pytest.param(None, id="no-auth"),
    ],
)
async def test_on_connect_sends_no_mismatch_without_one(
    event_namespace: EventNamespace,
    attached_mock_event_context: EventContext,
    auth: dict[str, Any] | None,
    monkeypatch: pytest.MonkeyPatch,
):
    """A matching or missing frontend schema sends nothing to the client.

    Args:
        event_namespace: The event namespace.
        attached_mock_event_context: The active event context, which takes the state lock.
        auth: The CONNECT auth payload.
        monkeypatch: Environment fixture.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "off")
    on_event, emit = _schema_checking_namespace(event_namespace, "same")
    state = Mock(router_data={})
    cast(Any, event_namespace.app).set_contexts = contextlib.nullcontext
    monkeypatch.setattr(
        attached_mock_event_context.state_manager,
        "modify_state",
        Mock(return_value=AsyncMock(__aenter__=AsyncMock(return_value=state))),
    )

    await event_namespace.on_connect("new_sid", {}, auth)

    # A client without auth only gets a token, never a schema mismatch.
    assert [call.args[0] for call in emit.await_args_list] == (
        [] if auth else ["new_token"]
    )
    assert on_event.await_count == (1 if auth else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("linked_token", "has_processor"), [("abc", True), ("abc", False), (None, True)]
)
async def test_on_connect_unlinks_token_when_boot_event_fails(
    event_namespace_with_processor_mock: EventNamespace,
    linked_token: str | None,
    has_processor: bool,
):
    """A boot event that fails to process drops the sid/token link before refusing the connect.

    The linked token's browser calls wait for its tab again, as after a disconnect.

    Args:
        event_namespace_with_processor_mock: The event namespace with session support.
        linked_token: The token the sid is linked to, if any.
        has_processor: Whether the app has an event processor.
    """
    event_namespace = event_namespace_with_processor_mock
    event_namespace._token_manager = Mock()
    event_namespace._token_manager.link_token_to_sid = AsyncMock(return_value=None)
    event_namespace._token_manager.disconnect_token = AsyncMock()
    event_namespace._token_manager.sid_to_token = (
        {} if linked_token is None else {"new_sid": linked_token}
    )
    event_namespace.on_event = AsyncMock(side_effect=ValueError("bad boot event"))
    processor = Mock(browser_call_grace_period=5) if has_processor else None
    event_namespace.app._event_processor = processor

    with pytest.raises(ValueError, match=r"^bad boot event$"):
        await event_namespace.on_connect(
            "new_sid", {}, {"event": {"name": "x"}, "token": "abc"}
        )
    tokens = [] if linked_token is None else [linked_token]
    assert event_namespace._token_manager.disconnect_token.await_args_list == [
        unittest.mock.call(token, "new_sid") for token in tokens
    ]
    if processor is not None:
        assert processor._browser_calls.disconnect.call_args_list == [
            unittest.mock.call(token, 5) for token in tokens
        ]
    # The connection-scoped router data cached for the refused sid goes too.
    assert "new_sid" not in event_namespace._static_router_data
    assert "new_sid" not in event_namespace._sessions


def test_call_app_wraps_with_otel_asgi_middleware():
    """The app's ASGI callable is wrapped when instrumentation installs a middleware."""
    app = App()
    app._compile = unittest.mock.Mock()
    wrapped = []
    otel.enable(asgi_middleware_factory=lambda asgi: wrapped.append(asgi) or asgi)
    try:
        api = app()
    finally:
        otel.disable()
    assert wrapped == [api]


def test_sio_json_records_message_sizes(otel_metrics):
    """Socket.IO packet serialization records UTF-8 sizes in both directions."""
    data = _sio_dumps({"a": "é"}, separators=(",", ":"))
    assert data == '{"a":"é"}'
    assert _sio_loads(data) == {"a": "é"}
    assert _sio_loads(data.encode()) == {"a": "é"}
    # ASCII payloads take the fast path that sizes without encoding a copy.
    ascii_data = _sio_dumps({"b": "x"}, separators=(",", ":"))
    assert _sio_loads(ascii_data) == {"b": "x"}
    points = {
        p.attributes[otel.ATTR_NETWORK_IO_DIRECTION]: p.sum
        for p in metric_points(otel_metrics, otel.METRIC_WEBSOCKET_MESSAGE_SIZE)
    }
    size = len(data.encode())
    assert size == len(data) + 1
    assert points == {
        "transmit": size + len(ascii_data),
        "receive": 2 * size + len(ascii_data),
    }


@pytest.mark.asyncio
async def test_on_event_uses_frontend_traceparent(otel_exporter):
    """A traceparent in the event payload becomes the parent of the event span."""
    mock_app = unittest.mock.Mock()
    mock_app.router.return_value = "/"
    mock_app.sio.get_environ.return_value = {
        "asgi.scope": {"headers": [], "client": ("127.0.0.1", 1)}
    }
    seen: list = []

    async def enqueue(token, event, request_id=None, *, session_token):
        assert session_token is None
        await asyncio.sleep(0)
        seen.append(trace.get_current_span().get_span_context())
        return Mock()

    mock_app.event_processor.enqueue = enqueue
    ns = EventNamespace(namespace="/", app=mock_app)
    ns._token_manager.sid_to_token["sid"] = "tok"

    traceparent = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
    with active_tracer().start_as_current_span("websocket"):
        await ns.on_event("sid", {"name": "state.h", "traceparent": traceparent})
        await ns.on_event("sid", {"name": "state.h"})
    remote, fresh = seen
    assert f"{remote.trace_id:032x}" == "0af7651916cd43dd8448eb211c80319c"
    assert not fresh.is_valid


def _request_id_namespace() -> tuple[EventNamespace, list[tuple[Event, Any]]]:
    """An event namespace whose processor records each enqueued event and request id.

    Returns:
        The namespace and the list it records into.
    """
    mock_app = unittest.mock.Mock()
    mock_app.router.return_value = "/"
    mock_app.sio.get_environ.return_value = {
        "asgi.scope": {"headers": [], "client": ("127.0.0.1", 1)}
    }
    seen: list[tuple[Event, Any]] = []

    async def enqueue(token, event, request_id=None, *, session_token):  # noqa: RUF029
        seen.append((event, request_id))
        return unittest.mock.Mock()

    mock_app.event_processor.enqueue = enqueue
    ns = EventNamespace(namespace="/", app=mock_app)
    ns._token_manager.sid_to_token["sid"] = "tok"
    return ns, seen


@pytest.mark.asyncio
async def test_on_event_forwards_the_request_id():
    """The frontend's request id reaches the processor and stays off the Event."""
    ns, seen = _request_id_namespace()
    await ns.on_event("sid", {"name": "state.h", "id": "ab12:7"})
    await ns.on_event("sid", {"name": "state.h"})
    (with_id, request_id), (without_id, no_request_id) = seen
    assert request_id == "ab12:7"
    assert no_request_id is None
    assert not hasattr(with_id, "id")
    assert with_id.name == without_id.name == "state.h"


@pytest.mark.asyncio
async def test_on_event_with_request_id_does_not_watch_for_a_dropped_result():
    """A frontend event with a request id gets its value back, so nothing is dropped."""
    ns, _ = _request_id_namespace()
    ns._warn_dropped_results = True
    futures: list[unittest.mock.Mock] = []

    async def enqueue(token, event, request_id=None, *, session_token):  # noqa: RUF029
        futures.append(unittest.mock.Mock())
        return futures[-1]

    ns.app.event_processor.enqueue = enqueue  # pyright: ignore[reportAttributeAccessIssue]
    await ns.on_event("sid", {"name": "state.h", "id": "ab12:7"})
    await ns.on_event("sid", {"name": "state.h"})
    with_id, without_id = futures
    with_id.add_done_callback.assert_not_called()
    without_id.add_done_callback.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("request_id", [7, "", "x" * 65, ["a"]])
async def test_on_event_rejects_a_malformed_request_id(request_id: Any):
    """A request id that is not a short non-empty string is a malformed event.

    Args:
        request_id: The malformed id.
    """
    ns, seen = _request_id_namespace()
    with pytest.raises(exceptions.EventDeserializationError) as raised:
        await ns.on_event("sid", {"name": "state.h", "id": request_id})
    assert str(raised.value) == (
        "Event request id must be a non-empty string of at most 64 characters, "
        f"got {request_id!r}."
    )
    assert not seen


@pytest.mark.asyncio
async def test_upload_handler_span_joins_the_request_trace(
    tmp_path: Path,
    token: str,
    attached_mock_base_state_event_processor: BaseStateEventProcessor,
    mock_root_event_context: EventContext,
    clean_registration_context: RegistrationContext,
):
    """A buffered upload's handler span continues the trace of the request that carried it.

    The endpoint answers with a streaming response whose body runs in its own
    task; the handler it enqueues from there must still nest under the request
    span, which itself continues the browser's traceparent header.

    Args:
        tmp_path: Temporary path.
        token: a Token.
        attached_mock_base_state_event_processor: BaseStateEventProcessor Fixture attached to the app instance to capture emitted events.
        mock_root_event_context: The mocked root event context, for accessing state_manager.
        clean_registration_context: Fixture to ensure clean registration context for each test, preventing cross-test contamination of state subclasses.
    """
    state = FileUploadState
    handler_name = f"{state.get_full_name()}.multi_handle_upload"
    clean_registration_context.register_base_state(state)
    app = Mock(event_processor=attached_mock_base_state_event_processor)
    async with mock_root_event_context.state_manager.modify_state(
        BaseStateToken(ident=token, cls=state)
    ) as root_state:
        (await root_state.get_state(state))._tmp_path = tmp_path
    request_mock = unittest.mock.Mock()
    request_mock.headers = {
        "reflex-client-token": token,
        "reflex-event-handler": handler_name,
    }

    async def form():  # noqa: RUF029
        return FormData([
            ("files", UploadFile(filename="image1.jpg", file=io.BytesIO(b"data")))
        ])

    request_mock.form = form
    upload_fn = upload(app)

    async def asgi_app(scope, receive, send):
        response = await upload_fn(request_mock)
        await response(scope, receive, send)

    finished = asyncio.Event()

    async def receive():
        # The disconnect watcher only hears from the client once the body is sent.
        await finished.wait()
        return {"type": "http.disconnect"}

    async def send(message):  # noqa: RUF029
        if message["type"] == "http.response.body" and not message.get("more_body"):
            finished.set()

    traceparent = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/_upload",
        "raw_path": b"/_upload",
        "query_string": b"",
        "headers": [(b"traceparent", traceparent.encode())],
        "scheme": "http",
        "server": ("localhost", 80),
        "http_version": "1.1",
    }
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    instrumentor = ReflexInstrumentor()
    instrumentor.instrument(tracer_provider=provider)
    try:
        assert otel.asgi_middleware is not None
        await otel.asgi_middleware(asgi_app)(scope, receive, send)
    finally:
        instrumentor.uninstrument()

    spans = {span.name: span for span in exporter.get_finished_spans()}
    (request_span,) = [
        span for span in spans.values() if span.kind is trace.SpanKind.SERVER
    ]
    handler_span = spans[handler_name]
    request_context = request_span.get_span_context()
    request_parent = request_span.parent
    handler_context = handler_span.get_span_context()
    handler_parent = handler_span.parent
    assert request_context is not None
    assert request_parent is not None
    assert handler_context is not None
    assert handler_parent is not None
    # The request span continues the header's trace; the handler nests under it.
    assert request_parent.is_remote
    assert f"{request_parent.span_id:016x}" == "b7ad6b7169203331"
    assert f"{handler_context.trace_id:032x}" == "0af7651916cd43dd8448eb211c80319c"
    assert handler_parent.span_id == request_context.span_id


@pytest.mark.asyncio
@pytest.mark.usefixtures("attached_mock_event_context")
async def test_connect_disconnect_counts_connections(otel_metrics):
    """Connect and disconnect adjust the open connection gauge."""
    mock_app = unittest.mock.Mock()
    mock_app._state = None
    mock_app._session_token_manager = SessionTokenManager(
        "metrics", secrets=(b"s" * 32,)
    )
    ns = EventNamespace(namespace="/", app=mock_app)
    ns.emit = unittest.mock.AsyncMock()
    async with managed_tokens(ns._token_manager):
        await ns.on_connect("sid1", {}, {"token": "t1"})
        await ns.on_connect("sid2", {}, {"token": "t2"})
        task = ns.on_disconnect("sid1")
        if task is not None:
            await task
        (point,) = metric_points(otel_metrics, otel.METRIC_WEBSOCKET_CONNECTIONS)
        assert point.value == 1


def test_compile_installs_browser_plugin(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context,
):
    """A real compile with OtelPlugin ships the browser module and patches the entry.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        clean_registration_context: Fresh registration context so the
            `_get_config` mock below is not masked by a cached config.
    """
    from reflex_base.constants.base import ReactRouter
    from reflex_base.constants.compiler import Embed
    from reflex_otel import OtelPlugin

    plugin = OtelPlugin(endpoint="http://collector/v1/traces", render_timing=True)
    mocker.patch(
        "reflex_base.config._get_config",
        return_value=rx.Config(app_name="testing", plugins=[plugin]),
    )
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    app._compile()
    build.set_env_json()
    assert "window.__reflex_otel" in (web_dir / "utils" / "otel.js").read_text()
    env = json.loads((web_dir / constants.Dirs.ENV_JSON).read_text())
    assert env["OTEL"]["endpoint"] == "http://collector/v1/traces"
    assert env["OTEL"]["service_name"] == "testing-frontend"
    entry = (web_dir / Embed.ENTRY_PATH).read_text()
    assert 'import { OtelRoot } from "$/utils/otel";' in entry
    assert "createElement(OtelRoot, null, createElement(HydratedRouter))" in entry
    vite_config = (web_dir / ReactRouter.VITE_CONFIG_FILE).read_text()
    assert "react-dom/profiling" in vite_config


def test_compile_emits_stage_spans(
    compilable_app: tuple[App, Path], mocker: MockerFixture, otel_exporter
):
    """A real compile runs inside `reflex.compile` with the stages as children.

    Args:
        compilable_app: compilable_app fixture.
        mocker: pytest mocker object.
        otel_exporter: In-memory span exporter with tracing enabled.
    """
    mocker.patch(
        "reflex_base.config._get_config", return_value=rx.Config(app_name="testing")
    )
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    app._compile(trigger="hot_reload")
    spans = {span.name: span for span in otel_exporter.get_finished_spans()}
    root = spans[otel.COMPILE_SPAN_NAME]
    assert root.parent is None
    assert root.attributes[otel.ATTR_COMPILE_TRIGGER] == "hot_reload"
    assert root.attributes[otel.ATTR_COMPILE_DRY_RUN] is False
    stages = {name for name in spans if name.startswith("reflex.compile.")}
    assert {"reflex.compile.pages", "reflex.compile.write"} <= stages
    for name in stages:
        parent = spans[name].parent
        assert parent is not None
        assert parent.span_id == root.get_span_context().span_id


def test_should_compile_consumes_the_nocompile_marker_under_a_daemon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
):
    """A backend worker consumes its ``nocompile`` marker even while a daemon owns .web.

    Otherwise the marker outlives the worker and the daemon's next compile
    child finds it, consumes it and skips the compile, so the first edit never
    reaches the browser. Daemon processes never touch the marker at all.
    """
    from reflex.utils import compile_daemon, path_ops

    web_dir = tmp_path / ".web"
    web_dir.mkdir()
    monkeypatch.setattr("reflex.utils.prerequisites.get_web_dir", lambda: web_dir)
    daemon_lock = tmp_path / "daemon.lock"
    monkeypatch.setattr(compile_daemon, "_daemon_lock_path", lambda: daemon_lock)
    monkeypatch.delenv(environment.REFLEX_SKIP_COMPILE.name, raising=False)
    monkeypatch.delenv(environment.REFLEX_COMPILE_DAEMON.name, raising=False)
    descriptor = path_ops.try_lock(daemon_lock)
    assert descriptor is not None
    request.addfinalizer(lambda: os.close(descriptor))
    marker = web_dir / constants.NOCOMPILE_FILE
    marker.touch()
    app = App()

    # The worker stands down and takes its marker with it.
    assert app._should_compile() is False
    assert not marker.exists()

    # The daemon (and its compile children) compile regardless of the marker.
    marker.touch()
    monkeypatch.setenv(environment.REFLEX_COMPILE_DAEMON.name, "1")
    assert app._should_compile() is True
    assert marker.exists()


def test_compile_reuses_pages_the_incremental_attempt_already_evaluated(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
):
    """A post-evaluation cache fallback must not evaluate a page twice.

    Evaluating a page registers the states it defines; a second evaluation in
    the same process renames a locally defined state (``LocalState_0``) while
    the backend, which evaluates the page once, knows it as ``LocalState``. The
    full compile therefore adopts the pages the incremental attempt compiled.
    """
    from reflex.compiler import rebuild as incremental
    from reflex.compiler.plugins import default_page_plugins

    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    monkeypatch.setenv("REFLEX_COMPILE_CACHE", "1")
    evaluations: list[str] = []

    def local_state_page():
        evaluations.append("local")

        class AdoptedLocalState(rx.State):
            value: int = 0

        return rx.el.div(AdoptedLocalState.value)

    def other_page():
        evaluations.append("other")
        return rx.el.div("other")

    app.add_page(local_state_page, route="local")
    app.add_page(other_page, route="other")

    # What the incremental attempt did before deciding it must fall back.
    evaluated = CompileContext(
        app=app,
        pages=[app._unevaluated_pages["local"]],
        hooks=CompilerHooks(plugins=default_page_plugins(style=app.style)),
    )
    with evaluated:
        evaluated.compile()
    registered = evaluated.stateful_routes["local"]
    mocker.patch.object(incremental, "try_incremental_rebuild", return_value=evaluated)

    app._compile()

    assert evaluations == ["local", "other"]
    assert app._stateful_pages.keys() >= {"local"}
    assert set(app._pages) >= {"local", "other"}
    routes_dir = web_dir / constants.Dirs.PAGES / constants.Dirs.ROUTES
    assert (routes_dir / "[local]._index.jsx").exists()
    assert (routes_dir / "[other]._index.jsx").exists()
    assert registered[0].endswith("adopted_local_state")
    assert all(not name.endswith("_0") for name in registered)


def test_write_stateful_pages_marker_never_truncates_final_path(
    tmp_path: Path, mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """The marker is swapped into place atomically, never opened for writing."""
    mocker.patch("reflex.utils.prerequisites.get_backend_dir", return_value=tmp_path)
    marker = tmp_path / constants.Dirs.STATEFUL_PAGES
    original_open = Path.open
    write_opens: list[str] = []

    def spy_open(self: Path, mode: str = "r", *args, **kwargs):
        if self == marker and mode != "r":
            write_opens.append(mode)
        return original_open(self, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy_open)
    app = App(_state=rx.State)
    app._stateful_pages = dict.fromkeys(["index", "about"])

    app._write_stateful_pages_marker()

    assert write_opens == []
    assert json.loads(marker.read_text()) == ["index", "about"]
    assert [p.name for p in tmp_path.iterdir()] == [constants.Dirs.STATEFUL_PAGES]


def test_write_stateful_pages_marker_is_always_written(
    tmp_path: Path, mocker: MockerFixture
):
    """Stateless apps write an empty marker so backend workers skip page evaluation."""
    mocker.patch("reflex.utils.prerequisites.get_backend_dir", return_value=tmp_path)
    app = App(enable_state=False)

    app._write_stateful_pages_marker()

    assert json.loads((tmp_path / constants.Dirs.STATEFUL_PAGES).read_text()) == []


@pytest.mark.skipif(os.name == "nt", reason="Unix file permissions")
def test_write_stateful_pages_marker_is_shared_readable(tmp_path, mocker):
    """Backend workers running as another user can read the compiled marker."""
    mocker.patch("reflex.utils.prerequisites.get_backend_dir", return_value=tmp_path)
    app = App(enable_state=False)
    app._write_stateful_pages_marker()
    assert (tmp_path / constants.Dirs.STATEFUL_PAGES).stat().st_mode & 0o777 == 0o644


def test_write_stateful_pages_marker_closes_descriptor_on_open_failure(
    tmp_path, mocker
):
    """Failure to open the temporary marker must not leak its raw descriptor."""
    mocker.patch("reflex.utils.prerequisites.get_backend_dir", return_value=tmp_path)
    created = mocker.spy(tempfile, "mkstemp")
    mocker.patch("os.fdopen", side_effect=OSError("open failed"))
    mocker.patch.object(Path, "open", side_effect=OSError("open failed"))
    with pytest.raises(OSError, match="open failed"):
        App(enable_state=False)._write_stateful_pages_marker()
    descriptor, _ = created.spy_return
    try:
        with pytest.raises(OSError):
            os.fstat(descriptor)
    finally:
        with contextlib.suppress(OSError):
            os.close(descriptor)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("windows", "failures"), [(True, 1), (True, 100), (False, 1)])
def test_write_stateful_pages_marker_sharing_violation(
    tmp_path, mocker, windows, failures
):
    """Windows sharing violations are retried without hiding persistent failures."""
    mocker.patch("reflex.utils.prerequisites.get_backend_dir", return_value=tmp_path)
    mocker.patch("reflex.app.constants.IS_WINDOWS", windows)
    sleep = mocker.patch("reflex.app.time.sleep")
    original_replace = Path.replace
    attempts = 0

    def replace(path, target):
        """Simulate a reader holding the Windows marker open.

        Args:
            path: The temporary marker.
            target: The final marker.

        Returns:
            The replacement path.

        Raises:
            PermissionError: While the simulated reader has the marker open.
        """
        nonlocal attempts
        attempts += 1
        if attempts <= failures:
            msg = "marker is open"
            raise PermissionError(msg)
        return original_replace(path, target)

    mocker.patch.object(Path, "replace", replace)
    app = App(enable_state=False)
    if windows and failures == 1:
        app._write_stateful_pages_marker()
        assert json.loads((tmp_path / constants.Dirs.STATEFUL_PAGES).read_text()) == []
        assert attempts == 2
        sleep.assert_called_once_with(0.01)
    else:
        with pytest.raises(PermissionError, match="marker is open"):
            app._write_stateful_pages_marker()
        assert attempts == (100 if windows else 1)
        assert sleep.call_count == attempts - 1
        assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("existing", [False, True])
def test_compile_dry_run_preserves_stateful_marker(compilable_app, mocker, existing):
    """A dry compile neither creates nor replaces the backend route marker."""
    app, web_dir = compilable_app
    mocker.patch("reflex.utils.prerequisites.get_web_dir", return_value=web_dir)
    marker = web_dir / constants.Dirs.BACKEND / constants.Dirs.STATEFUL_PAGES
    if existing:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text('["previous"]')
    app._compile(dry_run=True)
    assert marker.exists() == existing
    if existing:
        assert marker.read_text() == '["previous"]'


def test_write_stateful_pages_marker_concurrent_readers_see_valid_json(
    tmp_path: Path, mocker: MockerFixture
):
    """Concurrent writers and readers of the marker never observe a partial file."""
    mocker.patch("reflex.utils.prerequisites.get_backend_dir", return_value=tmp_path)
    marker = tmp_path / constants.Dirs.STATEFUL_PAGES
    routes = [f"route-{i}" for i in range(4000)]
    app = App(_state=rx.State)
    app._stateful_pages = dict.fromkeys(routes)
    app._write_stateful_pages_marker()
    round_started = threading.Barrier(8, timeout=10)

    def writer():
        """Repeatedly replace the marker."""
        for _ in range(50):
            round_started.wait()
            app._write_stateful_pages_marker()

    def reader():
        """Check that every observed marker is complete."""
        # Backend workers read on startup; an infinite read storm can starve
        # Windows replacement because its readers do not share delete access.
        for _ in range(50):
            round_started.wait()
            content = _read_stateful_pages_marker()
            if content is None:
                continue
            assert content == routes

    with ThreadPoolExecutor(max_workers=8) as pool:
        readers = [pool.submit(reader) for _ in range(4)]
        writers = [pool.submit(writer) for _ in range(4)]
        try:
            for future in writers:
                future.result()
        except BaseException:
            # Frees the readers at once instead of after the barrier's timeout.
            # Only on failure: once the last round is released, a reader can
            # still be waking up in wait(), and an abort then breaks it.
            round_started.abort()
            raise
        for future in readers:
            future.result()
    assert json.loads(marker.read_text()) == routes


def test_backend_compile_is_marked_serving(mocker):
    """The backend's own compile tells the compiler that it serves the app."""
    app = App()
    compile_ = mocker.patch.object(app, "_compile")
    app()
    assert compile_.call_args.kwargs["serving"] is True


async def test_await_inside_app_modify_state_runs_inline(app_with_processor: App):
    """A handler awaited inside ``modify_state`` runs on the locked state.

    Args:
        app_with_processor: An App with a mock event processor and root context.
    """

    class ModifyAwaitState(BaseState):
        n: int = 0

        @rx.event
        def bump(self, by: int) -> int:
            self.n += by
            return self.n

    app_with_processor._state_manager = StateManagerMemory()
    app_with_processor._event_namespace = AsyncMock()
    async with app_with_processor.modify_state(
        BaseStateToken(ident="token-C", cls=ModifyAwaitState)
    ) as state:
        assert EventContext.get().locked_root is state._get_root_state()
        assert await ModifyAwaitState.bump(2) == 2
        assert await ModifyAwaitState.bump(3) == 5
        assert (await state.get_state(ModifyAwaitState)).n == 5
    with pytest.raises(LookupError):
        EventContext.get()


@pytest.mark.parametrize(
    ("prod", "config_kwargs", "expected"),
    [
        (False, {}, ["*"]),
        (True, {}, None),
        (True, {"deploy_url": "https://example.com/app/"}, ["https://example.com"]),
        (True, {"deploy_url": "https://Example.COM:443/app"}, ["https://example.com"]),
        (True, {"deploy_url": "http://example.com:80"}, ["http://example.com"]),
        (True, {"deploy_url": "http://example.com:8080"}, ["http://example.com:8080"]),
        (True, {"deploy_url": "http://[::1]:3000"}, ["http://[::1]:3000"]),
        (
            True,
            {"cors_allowed_origins": ["https://a.com", "https://b.com"]},
            ["https://a.com", "https://b.com"],
        ),
        (True, {"cors_allowed_origins": ["*"]}, ["*"]),
        (False, {"cors_allowed_origins": ["https://a.com"]}, ["https://a.com"]),
    ],
)
def test_cors_allowed_origins_default_restricts_to_deploy_url_in_prod(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    prod: bool,
    config_kwargs: dict[str, Any],
    expected: list[str] | None,
):
    """The default CORS origins open up in dev mode and narrow to deploy_url in prod mode.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        prod: Whether to resolve in prod mode.
        config_kwargs: Extra config values.
        expected: The expected allowed origins.
    """
    monkeypatch.delenv("REFLEX_CORS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("REFLEX_DEPLOY_URL", raising=False)
    config = rx.Config(app_name="cors_app", **config_kwargs)
    mocker.patch("reflex.app.get_config", return_value=config)
    mocker.patch("reflex.app.is_prod_mode", return_value=prod)

    assert _cors_allowed_origins() == expected


def test_cors_allowed_origins_from_env_is_explicit(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """An env-provided cors_allowed_origins counts as explicit, even in prod mode.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.setenv("REFLEX_CORS_ALLOWED_ORIGINS", "*")
    config = rx.Config(app_name="cors_app")
    mocker.patch("reflex.app.get_config", return_value=config)
    mocker.patch("reflex.app.is_prod_mode", return_value=True)

    assert _cors_allowed_origins() == ["*"]


def test_cors_and_socketio_use_resolved_origins(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """Both the HTTP middleware and the Socket.IO server use the resolved origins.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_CORS_ALLOWED_ORIGINS", raising=False)
    config = rx.Config(app_name="cors_app", deploy_url="https://example.com")
    mocker.patch("reflex.app.get_config", return_value=config)
    mocker.patch("reflex.app.is_prod_mode", return_value=True)

    assert App._cors_options() == {
        "allow_credentials": True,
        "allow_methods": ["*"],
        "allow_headers": ["*"],
        "allow_origins": ["https://example.com"],
    }

    app = App(_state=rx.State)
    app._setup_state()
    assert _socket_accepts(app, "https://example.com", "api.example.com")
    assert not _socket_accepts(app, "https://evil.example", "api.example.com")


@pytest.mark.parametrize(
    ("deploy_url", "origin", "allowed"),
    [
        ("https://example.com:443/app", "https://example.com", True),
        ("https://example.com", "https://evil.example", False),
    ],
)
def test_cors_middleware_enforces_resolved_origins(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    deploy_url: str,
    origin: str,
    allowed: bool,
):
    """A preflight from the frontend origin passes and any other origin is refused.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        deploy_url: The configured deploy_url.
        origin: The Origin header of the request.
        allowed: Whether the preflight should succeed.
    """
    monkeypatch.delenv("REFLEX_CORS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("REFLEX_DEPLOY_URL", raising=False)
    config = rx.Config(app_name="cors_app", deploy_url=deploy_url)
    mocker.patch("reflex.app.get_config", return_value=config)
    mocker.patch("reflex.app.is_prod_mode", return_value=True)

    api = Starlette(routes=[Route("/ping", lambda request: PlainTextResponse("pong"))])
    options = App._cors_options()
    assert options is not None
    response = TestClient(CORSMiddleware(api, **options)).options(
        "/ping",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    assert (response.status_code == 200) is allowed
    assert (response.headers.get("access-control-allow-origin") == origin) is allowed

    app = App(_state=rx.State)
    app._setup_state()
    assert app.sio is not None
    environ = {"HTTP_ORIGIN": origin, "wsgi.url_scheme": "http", "HTTP_HOST": "api"}
    assert (origin in app.sio.eio._cors_allowed_origins(environ)) is allowed


def test_cors_left_unconfigured_in_prod_without_deploy_url(
    mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch
):
    """Without deploy_url in prod mode, only same-origin requests reach the backend.

    No CORS middleware is installed, so browsers refuse cross-origin reads, and
    Socket.IO accepts only the backend's own origin.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
    """
    monkeypatch.delenv("REFLEX_CORS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("REFLEX_DEPLOY_URL", raising=False)
    config = rx.Config(app_name="cors_app")
    mocker.patch("reflex.app.get_config", return_value=config)
    mocker.patch("reflex.app.is_prod_mode", return_value=True)

    assert App._cors_options() is None

    app = App(_state=rx.State)
    app._setup_state()
    assert _socket_accepts(
        app, "https://app.example.com", "app.example.com", "X-Forwarded-Proto: https"
    )
    assert not _socket_accepts(
        app, "https://evil.example", "app.example.com", "X-Forwarded-Proto: https"
    )

    mocker.patch.object(app, "_compile")
    asgi_app = app()
    assert isinstance(asgi_app, _RootMiddleware)
    assert not isinstance(asgi_app.app, CORSMiddleware)


def _socket_app(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    prod: bool = True,
    **config_kwargs: Any,
) -> App:
    """Build an app whose Socket.IO server resolves origins from the given config.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        prod: Whether to resolve in prod mode.
        **config_kwargs: Extra config values.

    Returns:
        The app, with its Socket.IO server set up.
    """
    monkeypatch.delenv("REFLEX_CORS_ALLOWED_ORIGINS", raising=False)
    monkeypatch.delenv("REFLEX_DEPLOY_URL", raising=False)
    monkeypatch.delenv("REFLEX_TRUSTED_PROXY_HOPS", raising=False)
    config = rx.Config(app_name="cors_app", **config_kwargs)
    mocker.patch("reflex.app.get_config", return_value=config)
    mocker.patch("reflex.app.is_prod_mode", return_value=prod)
    app = App(_state=rx.State)
    app._setup_state()
    return app


def _socket_accepts(app: App, origin: str, host: str, *headers: str) -> bool:
    """Whether the app's Socket.IO server accepts a handshake from origin.

    Args:
        app: The app with a set-up Socket.IO server.
        origin: The Origin header of the handshake.
        host: The Host header of the handshake.
        *headers: Extra "Name: value" request headers.

    Returns:
        Whether engine.io lets the origin through.
    """
    environ = {"HTTP_ORIGIN": origin, "HTTP_HOST": host}
    for header in headers:
        name, value = header.split(": ", 1)
        environ["HTTP_" + name.upper().replace("-", "_")] = value
    # engine.io's ASGI driver derives the scheme from X-Forwarded-Proto only.
    environ["wsgi.url_scheme"] = environ.get("HTTP_X_FORWARDED_PROTO", "http")
    assert app.sio is not None
    allowed = app.sio.eio._cors_allowed_origins(environ)
    # None means engine.io allows any origin.
    return allowed is None or origin in allowed


_XFP_HTTPS = "X-Forwarded-Proto: https"
_XFH_APP = "X-Forwarded-Host: app.example.com"


@pytest.mark.parametrize(
    ("origin", "host", "headers", "hops", "accepted"),
    [
        # A TLS-terminating proxy that keeps Host but sends no X-Forwarded-Proto.
        ("https://app.example.com", "app.example.com", (), 0, True),
        ("https://app.example.com", "App.Example.COM", (), 0, True),
        ("https://app.example.com", "app.example.com:443", (), 0, True),
        ("https://app.example.com:8443", "app.example.com:8443", (), 0, True),
        ("http://app.example.com", "app.example.com", (), 0, True),
        ("http://localhost:3000", "localhost:3000", (), 0, True),
        ("http://[::1]:3000", "[::1]:3000", (), 0, True),
        ("https://app.example.com", "app.example.com", (_XFP_HTTPS,), 0, True),
        # Caddy behind another TLS edge replaces the proto with http.
        (
            "https://app.example.com",
            "app.example.com",
            ("X-Forwarded-Proto: http",),
            1,
            True,
        ),
        (
            "https://app.example.com",
            "app.example.com",
            ("X-Forwarded-Proto: wss",),
            1,
            True,
        ),
        # Forwarded headers count only through trusted_proxy_hops proxies.
        ("http://app.example.com", "app.example.com", (_XFP_HTTPS,), 0, True),
        ("http://app.example.com", "app.example.com", (_XFP_HTTPS,), 1, False),
        (
            "http://app.example.com",
            "app.example.com",
            ("X-Forwarded-Proto: wss",),
            1,
            False,
        ),
        (
            "http://app.example.com",
            "app.example.com",
            ("X-Forwarded-Proto: http",),
            1,
            True,
        ),
        (
            "https://app.example.com",
            "origin.internal:8000",
            (_XFP_HTTPS, _XFH_APP),
            0,
            False,
        ),
        (
            "https://app.example.com",
            "origin.internal:8000",
            (_XFP_HTTPS, _XFH_APP),
            1,
            True,
        ),
        # A trusted chain takes the entry trusted_proxy_hops from the right.
        (
            "https://app.example.com",
            "origin.internal:8000",
            ("X-Forwarded-Host: evil.example, app.example.com",),
            1,
            True,
        ),
        (
            "https://evil.example",
            "origin.internal:8000",
            ("X-Forwarded-Host: evil.example, app.example.com",),
            1,
            False,
        ),
        (
            "https://app.example.com",
            "origin.internal:8000",
            ("X-Forwarded-Host: app.example.com, edge.internal",),
            2,
            True,
        ),
        # Proxies set X-Forwarded-Host and -Proto rather than append, so a chain
        # shorter than the trusted hops is read from its leftmost entry.
        ("https://app.example.com", "origin.internal:8000", (_XFH_APP,), 2, True),
        ("http://app.example.com", "app.example.com", (_XFP_HTTPS,), 2, False),
        ("https://evil.example", "origin.internal:8000", (_XFH_APP,), 2, False),
        (
            "https://evil.example",
            "app.example.com",
            (_XFP_HTTPS, "X-Forwarded-Host: evil.example"),
            0,
            False,
        ),
        ("https://app.example.com:8443", "app.example.com", (), 0, False),
        ("https://app.example.com", "app.example.com:8443", (), 0, False),
        ("http://127.0.0.1:3000", "localhost:3000", (), 0, False),
        ("https://app.example.com", "127.0.0.1:8000", (), 0, False),
        ("https://evil.example", "app.example.com", (), 0, False),
        ("https://evil.example", "app.example.com", (_XFP_HTTPS,), 1, False),
        ("https://app.example.com.evil.example", "app.example.com", (), 0, False),
        ("https://evil.example@app.example.com", "app.example.com", (), 0, False),
        ("https://app.example.com/path", "app.example.com", (), 0, False),
        ("null", "app.example.com", (), 0, False),
        ("chrome-extension://app.example.com", "app.example.com", (), 0, False),
        ("https://app.example.com:99999", "app.example.com", (), 0, False),
        ("https://app.example.com", "app.example.com:bad", (), 0, False),
        ("https://[::1", "[::1", (), 0, False),
        ("http://[::1]:3000", "[::1", (), 0, False),
    ],
)
def test_socketio_prod_default_accepts_own_host_behind_tls_proxy(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    origin: str,
    host: str,
    headers: tuple[str, ...],
    hops: int,
    accepted: bool,
):
    """In prod without deploy_url, the websocket accepts the origin naming its own host.

    An https Origin matches a request that arrived over http, as a TLS
    terminator need not send X-Forwarded-Proto. X-Forwarded-Host and
    X-Forwarded-Proto are read only through trusted_proxy_hops proxies; a
    trusted proto of https rejects an http Origin.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        origin: The Origin header of the handshake.
        host: The Host header of the handshake.
        headers: Extra request headers.
        hops: The configured trusted_proxy_hops.
        accepted: Whether the handshake should be accepted.
    """
    app = _socket_app(mocker, monkeypatch, trusted_proxy_hops=hops)
    assert _socket_accepts(app, origin, host, *headers) is accepted


@pytest.mark.parametrize(
    ("hops", "origin", "fetch_site", "status"),
    [
        (1, "https://app.example.com", "same-origin", 200),
        (0, "https://app.example.com", "same-origin", 403),
        # Wildcard CORS lets a page on another origin set X-Forwarded-Host on
        # its fetch, which the browser marks cross-site.
        (1, "https://evil.example", "cross-site", 403),
    ],
)
def test_session_exchange_reads_trusted_forwarded_host(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    hops: int,
    origin: str,
    fetch_site: str,
    status: int,
):
    """The app's session endpoint reads X-Forwarded-Host through trusted_proxy_hops.

    A proxy that rewrites Host sends the page's host as X-Forwarded-Host, here
    the host of the page's own Origin.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        hops: The configured trusted_proxy_hops.
        origin: The Origin header of the exchange.
        fetch_site: The Sec-Fetch-Site header that the browser sends.
        status: The expected response status.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    app = _socket_app(
        mocker, monkeypatch, trusted_proxy_hops=hops, cors_allowed_origins=["*"]
    )
    mocker.patch.object(app, "_compile")
    manager = app._session_token_manager
    with TestClient(app(), base_url="http://origin.internal:8000") as client:
        response = client.post(
            "/_reflex/session",
            json={"session_token": manager.encode(manager.create(), exchange=True)},
            headers={
                "Origin": origin,
                "X-Forwarded-Host": origin.partition("://")[2],
                "Sec-Fetch-Site": fetch_site,
            },
        )
    assert response.status_code == status


@pytest.mark.parametrize(("hops", "plain_cookie"), [(0, True), (1, False)])
def test_session_cookies_read_trusted_forwarded_proto(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    hops: int,
    plain_cookie: bool,
):
    """The app's session middleware reads X-Forwarded-Proto through trusted_proxy_hops.

    A request with an http Origin gets the plain cookie as well only when no
    trusted proxy reports that it arrived over https.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        hops: The configured trusted_proxy_hops.
        plain_cookie: Whether the plain cookie is expected as well.
    """
    monkeypatch.setenv("REFLEX_ENV_MODE", "prod")
    app = _socket_app(mocker, monkeypatch, trusted_proxy_hops=hops)
    mocker.patch.object(app, "_compile")
    manager = app._session_token_manager
    with TestClient(app(), base_url="http://origin.internal:8000") as client:
        response = client.post(
            "/_reflex/session",
            json={},
            headers={"Origin": "http://192.0.2.2:3000", "X-Forwarded-Proto": "https"},
        )
    set_cookies = response.headers.get_list("set-cookie")
    credential = set_cookies[0].partition("=")[2].partition(";")[0]
    session = manager.decode(credential)
    assert session is not None
    attributes = f"Path=/; Max-Age={session.expires_at - session.issued_at}; HttpOnly"
    expected = [
        (
            f"__Host-{manager.cookie_name}={credential}; {attributes}; "
            "SameSite=None; Secure; Partitioned"
        )
    ]
    if plain_cookie:
        expected.append(
            f"{manager.cookie_name}={credential}; {attributes}; SameSite=Lax"
        )
    assert set_cookies == expected


@pytest.mark.parametrize(
    ("prod", "config_kwargs", "origin", "host", "accepted"),
    [
        # deploy_url adds the frontend origin on top of the backend's own one.
        (
            True,
            {"deploy_url": "https://app.example.com"},
            "https://app.example.com",
            "api.example.com",
            True,
        ),
        (
            True,
            {"deploy_url": "https://app.example.com"},
            "http://localhost:3000",
            "localhost:3000",
            True,
        ),
        (
            True,
            {"deploy_url": "https://app.example.com"},
            "https://evil.example",
            "api.example.com",
            False,
        ),
        # An explicit list is used exactly as given.
        (
            True,
            {"cors_allowed_origins": ["https://a.com"]},
            "https://a.com",
            "api.example.com",
            True,
        ),
        (
            True,
            {"cors_allowed_origins": ["https://a.com"]},
            "http://api:8000",
            "api:8000",
            False,
        ),
        (
            False,
            {"cors_allowed_origins": ["https://a.com"]},
            "https://evil.example",
            "a.com",
            False,
        ),
        (
            True,
            {"cors_allowed_origins": ["*"]},
            "https://evil.example",
            "api.example.com",
            True,
        ),
        (False, {}, "https://evil.example", "api.example.com", True),
    ],
)
def test_socketio_origins_with_deploy_url_or_explicit_list(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    prod: bool,
    config_kwargs: dict[str, Any],
    origin: str,
    host: str,
    accepted: bool,
):
    """deploy_url extends the same-origin default; explicit lists and dev mode are unchanged.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        prod: Whether to resolve in prod mode.
        config_kwargs: Extra config values.
        origin: The Origin header of the handshake.
        host: The Host header of the handshake.
        accepted: Whether the handshake should be accepted.
    """
    app = _socket_app(mocker, monkeypatch, prod=prod, **config_kwargs)
    assert _socket_accepts(app, origin, host) is accepted


@pytest.mark.parametrize(
    ("config_kwargs", "origin", "host", "headers", "hint"),
    [
        (
            {},
            "https://cdn.example.com",
            "api.example.com",
            (),
            (
                "if it is your frontend's origin, set REFLEX_DEPLOY_URL on the "
                "backend to the frontend's public URL"
            ),
        ),
        # The origin is named only by an X-Forwarded-Host the backend does not trust.
        (
            {},
            "https://app.example.com",
            "origin.internal:8000",
            ("X-Forwarded-Host: app.example.com",),
            "set trusted_proxy_hops (REFLEX_TRUSTED_PROXY_HOPS)",
        ),
        # Any client can send the first rejected handshake of a worker.
        (
            {},
            "https://evil.example",
            "origin.internal:8000",
            ("X-Forwarded-Host: evil.example",),
            "set trusted_proxy_hops (REFLEX_TRUSTED_PROXY_HOPS)",
        ),
        (
            {"trusted_proxy_hops": 2},
            "https://evil.example",
            "origin.internal:8000",
            ("X-Forwarded-Host: app.example.com",),
            "X-Forwarded-Host 'app.example.com' trusted",
        ),
        # A trusted proxy reports https for a page loaded over http.
        (
            {"trusted_proxy_hops": 1},
            "http://app.example.com",
            "app.example.com",
            (_XFP_HTTPS,),
            "serve the page over https",
        ),
        (
            {"cors_allowed_origins": ["https://a.com"]},
            "https://cdn.example.com",
            "api.example.com",
            (),
            (
                "if it is your frontend's origin, add it to cors_allowed_origins "
                "(REFLEX_CORS_ALLOWED_ORIGINS)"
            ),
        ),
    ],
)
def test_socketio_rejection_warns_once_with_fix(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    config_kwargs: dict[str, Any],
    origin: str,
    host: str,
    headers: tuple[str, ...],
    hint: str,
):
    """A rejected origin logs one warning naming the origin and the setting to change.

    The warning never puts the rejected origin into a setting's value, since
    any client can send the rejected handshake.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
        config_kwargs: Extra config values.
        origin: The Origin header of the handshake.
        host: The Host header of the handshake.
        headers: Extra request headers.
        hint: Text the warning must contain.
    """
    app = _socket_app(mocker, monkeypatch, **config_kwargs)
    with caplog.at_level(logging.WARNING, logger="reflex.app"):
        assert not _socket_accepts(app, origin, host, *headers)
        assert not _socket_accepts(app, origin, host, *headers)
    warnings = [r.getMessage() for r in caplog.records if r.name == "reflex.app"]
    assert len(warnings) == 1
    assert repr(origin) in warnings[0]
    assert hint in warnings[0]
    assert f"={origin}" not in warnings[0]
    if not config_kwargs:
        assert repr(host) in warnings[0]


def test_socketio_rejection_names_forwarded_proto_mismatch(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """An http origin rejected only for a trusted https X-Forwarded-Proto is named as such.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    app = _socket_app(mocker, monkeypatch, trusted_proxy_hops=1)
    with caplog.at_level(logging.WARNING, logger="reflex.app"):
        assert not _socket_accepts(
            app, "http://app.test:3341", "app.test:3341", _XFP_HTTPS
        )
    warnings = [r.getMessage() for r in caplog.records if r.name == "reflex.app"]
    assert warnings == [
        (
            "Rejected an event websocket from origin 'http://app.test:3341': in prod "
            "mode the backend accepts only its own origin (request Host "
            "'app.test:3341', X-Forwarded-Host None trusted, X-Forwarded-Proto "
            "'https' trusted); the page was loaded over http but the trusted "
            "X-Forwarded-Proto says https, so fix the reverse proxy's "
            "X-Forwarded-Proto or serve the page over https. This warning is logged "
            "once per worker."
        )
    ]


@pytest.mark.parametrize(
    ("config_kwargs", "origin", "accepted"),
    [
        ({}, "https://app.example.com", True),
        ({}, "https://evil.example", False),
        # engine.io skips its origin check for an empty list, as before #7641.
        ({"cors_allowed_origins": []}, "https://evil.example", True),
    ],
)
def test_event_websocket_handshake_behind_tls_proxy(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    config_kwargs: dict[str, Any],
    origin: str,
    accepted: bool,
):
    """The prod event websocket opens for its own https origin without X-Forwarded-Proto.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        config_kwargs: Extra config values.
        origin: The Origin header of the handshake.
        accepted: Whether the handshake should be accepted.
    """
    app = _socket_app(mocker, monkeypatch, **config_kwargs)
    mocker.patch.object(app, "_compile")
    # The proxy forwards plain ws with the public Host and no forwarded headers.
    client = TestClient(app())
    headers = {"Origin": origin, "Upgrade": "websocket"}
    url = f"ws://app.example.com{constants.Endpoint.EVENT}/?EIO=4&transport=websocket"
    if accepted:
        with client.websocket_connect(url, headers=headers) as ws:
            assert ws.receive_text().startswith("0")
    else:
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(url, headers=headers),
        ):
            pass


def test_socketio_rejection_warning_bounds_logged_headers(
    mocker: MockerFixture,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """The rejection warning cuts oversized Origin and Host values.

    Args:
        mocker: The pytest mocker fixture.
        monkeypatch: The pytest monkeypatch fixture.
        caplog: The pytest log capture fixture.
    """
    app = _socket_app(mocker, monkeypatch)
    long_host = "h" * 5000
    with caplog.at_level(logging.WARNING, logger="reflex.app"):
        assert not _socket_accepts(app, f"https://{long_host}.evil", long_host)
    (warning,) = [r.getMessage() for r in caplog.records if r.name == "reflex.app"]
    assert len(warning) < 2000


def _polling_engine_app(max_size: int):
    """Build the socket ASGI app the way ``App._setup_state`` mounts it.

    Args:
        max_size: Value for engine.io's ``max_http_buffer_size``.

    Returns:
        A (socket.io ASGI app, engine.io server) pair for a fresh engine.io
        server.
    """
    sio = AsyncServer(
        async_mode="asgi",
        max_http_buffer_size=max_size,
        async_handlers=False,
    )
    return EngineIOApp(sio, socketio_path=""), sio.eio


async def _asgi_http_call(
    app,
    method: str,
    query_string: str,
    body: bytes = b"",
    chunk_size: int = 65536,
    path: str = "/",
):
    """Drive one HTTP request through an ASGI app with a chunked body.

    Args:
        app: The ASGI app to call.
        method: The HTTP method.
        query_string: The raw query string.
        body: The request body.
        chunk_size: Size of each http.request message body chunk.
        path: The request path.

    Returns:
        A tuple of (status, response body, request bytes consumed from receive).
    """
    chunks = [body[i : i + chunk_size] for i in range(0, len(body), chunk_size)] or [
        b""
    ]
    sent = []
    consumed = 0
    index = 0

    async def receive():  # noqa: RUF029
        """Yield the request body one chunk at a time, then disconnect.

        Returns:
            http.request messages for each chunk, then http.disconnect.
        """
        nonlocal consumed, index
        if index < len(chunks):
            chunk = chunks[index]
            index += 1
            consumed += len(chunk)
            return {
                "type": "http.request",
                "body": chunk,
                "more_body": index < len(chunks),
            }
        return {"type": "http.disconnect"}

    async def send(message):  # noqa: RUF029
        """Record an outgoing ASGI message.

        Args:
            message: The ASGI message sent by the app.
        """
        sent.append(message)

    headers = []
    if method == "POST":
        headers.append((b"content-length", str(len(body)).encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query_string.encode("latin-1"),
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8000),
    }
    await app(scope, receive, send)
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    response_body = b"".join(
        m.get("body", b"") for m in sent if m["type"] == "http.response.body"
    )
    return status, response_body, consumed


async def _polling_handshake(app, path: str = "/") -> str:
    """Open an engine.io polling session.

    Args:
        app: The ASGI app serving engine.io.
        path: The request path.

    Returns:
        The query string that addresses the new session.
    """
    status, response_body, _ = await _asgi_http_call(
        app, "GET", "EIO=4&transport=polling", path=path
    )
    assert status == 200
    sid = re.search(r'"sid":"([^"]+)"', response_body.decode())
    assert sid is not None
    return f"EIO=4&transport=polling&sid={sid.group(1)}"


async def _oversized_post(app, query_string: str, path: str = "/"):
    """POST a 1000-byte body in 100-byte chunks, failing after 10 seconds.

    Args:
        app: The ASGI app serving engine.io.
        query_string: The query string that addresses the session.
        path: The request path.

    Returns:
        A tuple of (status, response body, request bytes consumed from receive).
    """
    return await asyncio.wait_for(
        _asgi_http_call(
            app, "POST", query_string, b"x" * 1000, chunk_size=100, path=path
        ),
        timeout=10,
    )


async def test_engineio_rejects_oversized_polling_post_without_draining_body():
    """Document the engine.io behavior _DrainOversizedBodyMiddleware works around.

    engine.io rejects a polling POST larger than max_http_buffer_size with 400
    without reading the request body, stranding the client mid-send.
    """
    app, _ = _polling_engine_app(max_size=100)
    query = await _polling_handshake(app)

    # Park a poll so engine.io can deliver its CLOSE packet and answer the POST.
    poll_task = asyncio.create_task(_asgi_http_call(app, "GET", query))
    await asyncio.sleep(0.1)

    status, _, consumed = await _oversized_post(app, query)
    poll_status, _, _ = await asyncio.wait_for(poll_task, timeout=5)
    assert status == 400
    assert poll_status == 200
    assert consumed < 1000


async def test_drain_oversized_body_middleware_drains_and_rejects_oversized_post():
    """Oversized polling POST bodies are drained so the client can finish sending."""
    socket_app, eio = _polling_engine_app(max_size=100)
    app = _DrainOversizedBodyMiddleware(socket_app, eio)
    query = await _polling_handshake(app)

    # A parked poll still receives the CLOSE packet of the rejected session.
    poll_task = asyncio.create_task(_asgi_http_call(app, "GET", query))
    await asyncio.sleep(0.1)

    status, _, consumed = await _oversized_post(app, query)
    poll_status, _, _ = await asyncio.wait_for(poll_task, timeout=5)
    assert status == 400
    assert poll_status == 200
    assert consumed == 1000

    # The reconnect handshake is served normally after the rejected POST.
    await _polling_handshake(app)


async def test_drain_oversized_body_middleware_answers_post_without_parked_poll():
    """The oversized POST is answered even when no poll is in flight.

    The rejection must not wait for a poll to consume the session CLOSE packet.
    """
    socket_app, eio = _polling_engine_app(max_size=100)
    app = _DrainOversizedBodyMiddleware(socket_app, eio)
    query = await _polling_handshake(app)

    status, response_body, consumed = await _oversized_post(app, query)
    assert status == 400
    assert response_body == b'"Bad Request"'
    assert consumed == 1000

    # A later poll learns the session is gone instead of the POST hanging.
    poll_status, _, _ = await asyncio.wait_for(
        _asgi_http_call(app, "GET", query), timeout=5
    )
    assert poll_status == 400


async def test_drain_oversized_body_middleware_closes_session_for_non_utf8_query():
    """A query string that is not UTF-8 still closes the rejected session."""
    socket_app, eio = _polling_engine_app(max_size=100)
    app = _DrainOversizedBodyMiddleware(socket_app, eio)
    query = await _polling_handshake(app)

    status, _, _ = await _oversized_post(app, f"{query}&x=\xff")
    assert status == 400
    assert eio.sockets[query.rpartition("=")[2]].closed


async def test_app_event_endpoint_drains_oversized_polling_post():
    """The App's event endpoint drains and answers an oversized polling POST."""
    app = App(
        enable_state=False,
        sio=AsyncServer(async_mode="asgi", max_http_buffer_size=100),
    )
    app._enable_state()
    assert app._api is not None
    path = f"{constants.Endpoint.EVENT}/"
    query = await _polling_handshake(app._api, path)

    status, _, consumed = await _oversized_post(app._api, query, path)
    assert status == 400
    assert consumed == 1000


async def test_drain_oversized_body_middleware_passes_regular_requests_through():
    """Requests within the size limit reach the downstream app untouched."""
    received = []

    async def echo_app(scope, receive, send):
        """Echo app that records the first request body and replies 200.

        Args:
            scope: The ASGI connection scope.
            receive: The ASGI receive callable.
            send: The ASGI send callable.
        """
        received.append(await receive())
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    app = _DrainOversizedBodyMiddleware(echo_app, _polling_engine_app(100)[1])
    status, response_body, _ = await _asgi_http_call(app, "POST", "", b"hello")
    assert status == 200
    assert response_body == b"ok"
    assert received[0]["body"] == b"hello"

    status, _, _ = await _asgi_http_call(app, "GET", "", b"")
    assert status == 200


def test_client_state_conflicting_defaults_fail_the_compile(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context: RegistrationContext,
) -> None:
    """One name declared on two pages with two defaults fails the compile.

    Regression: this compiled, and whichever page mounted first decided the
    value silently. Creating the vars must still work (hot reload declares again
    them), so the error comes from the compile and names both declarations.
    """
    mocker.patch(
        "reflex_base.config._get_config",
        return_value=rx.Config(app_name="testing"),
    )
    app, _ = compilable_app
    closed = rx.client_state(False, name="open_app")
    opened = rx.client_state(True, name="open_app")
    app.add_page(lambda: rx.text(closed.value), route="/a")
    app.add_page(lambda: rx.text(opened.value), route="/b")

    with pytest.raises(exceptions.ClientStateConflictError, match="'open_app'") as err:
        app._compile(dry_run=True)
    # A compile error, like the compiler's other app-level errors.
    assert isinstance(err.value, exceptions.ReflexError)
    message = str(err.value)
    assert "`false`" in message
    assert "`true`" in message
    assert message.count(f"{__file__}:") == 2


def test_client_state_identical_declarations_compile(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context: RegistrationContext,
) -> None:
    """Two modules may each declare the same global var with the same default."""
    mocker.patch(
        "reflex_base.config._get_config",
        return_value=rx.Config(app_name="testing"),
    )
    app, _ = compilable_app
    first = rx.client_state(False, name="shared_app")
    second = rx.client_state(False, name="shared_app")
    app.add_page(lambda: rx.text(first.value), route="/a")
    app.add_page(lambda: rx.text(second.value), route="/b")
    app._compile(dry_run=True)


def test_client_state_conflicts_do_not_outlive_a_compile(
    compilable_app: tuple[App, Path],
    mocker: MockerFixture,
    clean_registration_context: RegistrationContext,
) -> None:
    """A var declared again with an edited default compiles again (hot reload)."""
    mocker.patch(
        "reflex_base.config._get_config",
        return_value=rx.Config(app_name="testing"),
    )
    app, _ = compilable_app
    before = rx.client_state(False, name="edited_app")
    app.add_page(lambda: rx.text(before.value), route="/a")
    app._compile(dry_run=True)

    after = rx.client_state(True, name="edited_app")
    app._unevaluated_pages.clear()
    app.add_page(lambda: rx.text(after.value), route="/a")
    app._compile(dry_run=True)


def test_add_page_rejects_undecorated_on_load(monkeypatch: pytest.MonkeyPatch):
    """With explicit event handlers, an undecorated on_load fails when the page is added."""
    monkeypatch.setenv("REFLEX_STATE_EXPLICIT_EVENT_HANDLERS", "true")

    with RegistrationContext():

        class OnLoadState(State):
            def load(self):
                pass

        app = App()
        with pytest.raises(
            exceptions.EventHandlerValueError,
            match=r"OnLoadState\.load is wired to on_load but is not an event handler",
        ):
            app.add_page(
                lambda: rx.text("x"),
                route="/load",
                on_load=OnLoadState.load,  # pyright: ignore[reportArgumentType]
            )
