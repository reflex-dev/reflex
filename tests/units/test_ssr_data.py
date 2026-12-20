"""Unit tests for the /_ssr_data endpoint handler."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from pytest_mock import MockerFixture
from reflex_base.event import Event
from reflex_base.registry import RegistrationContext
from reflex_base.session import is_client_token
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import SessionAuthorizationError
from starlette.responses import Response

import reflex as rx
from reflex.app import App, ssr_data
from reflex.middleware.middleware import Middleware
from reflex.state import BaseState, State, StateUpdate


@pytest.fixture(autouse=True)
def _isolate_state_subclasses(
    forked_registration_context: RegistrationContext,
    monkeypatch: pytest.MonkeyPatch,
):
    """Keep the rx.State subclasses and route vars each test defines out of later tests.

    Args:
        forked_registration_context: The per-test registration context.
        monkeypatch: Restores the root state's dependency tracking afterwards.
    """
    monkeypatch.setattr(
        State,
        "_var_dependencies",
        {var: set(deps) for var, deps in State._var_dependencies.items()},
    )
    monkeypatch.setattr(
        State, "_potentially_dirty_states", set(State._potentially_dirty_states)
    )
    monkeypatch.setattr(
        State, "_always_dirty_substates", set(State._always_dirty_substates)
    )


def _make_request(path: str = "/", headers: dict | None = None) -> Mock:
    """Create a mock Starlette Request with the given path and headers.

    Args:
        path: The URL path to include in the request body.
        headers: Optional headers dict to include in the request body.

    Returns:
        A mock Request object.
    """
    body = {"path": path, "headers": headers or {}}
    request = Mock()
    request.json = AsyncMock(return_value=body)
    request.client = Mock()
    request.client.host = "127.0.0.1"
    return request


def _parse_response(response: Response) -> dict[str, Any]:
    """Parse a Starlette Response body as JSON.

    Args:
        response: The response to parse.

    Returns:
        Parsed JSON as a dict.
    """
    assert isinstance(response.body, bytes)
    return json.loads(response.body)


@pytest.mark.asyncio
async def test_ssr_data_no_state():
    """When the app has no state, the endpoint returns null state."""
    app = App(enable_state=False)
    app.add_page(lambda: rx.text("hello"), route="/")
    handler = ssr_data(app)

    response = await handler(_make_request("/"))

    assert response.status_code == 200
    data = _parse_response(response)
    assert data["state"] is None


@pytest.mark.asyncio
async def test_ssr_data_basic_state():
    """The endpoint returns serialized state for a basic stateful app."""

    class BasicState(rx.State):
        title: str = "default"

    app = App()
    app._state = BasicState
    app.add_page(lambda: rx.text(BasicState.title), route="/")

    handler = ssr_data(app)
    response = await handler(_make_request("/"))

    assert response.status_code == 200
    data = _parse_response(response)
    assert data["state"][BasicState.get_full_name()] == {"title_rx_state_": "default"}


@pytest.mark.asyncio
async def test_ssr_data_dynamic_route_params():
    """Route params are extracted from the URL path and set on the state."""

    class PostState(rx.State):
        pass

    app = App()
    app._state = PostState
    app.add_page(lambda: rx.text("post"), route="/blog/[slug]")

    handler = ssr_data(app)
    response = await handler(_make_request("/blog/hello-world"))

    assert response.status_code == 200
    data = _parse_response(response)
    root_name = rx.State.get_full_name()
    assert data["state"][root_name]["rx_router_page_rx_state_"] == {
        "host": "http://localhost",
        "path": "/blog/[slug]",
        "raw_path": "/blog/hello-world",
        "full_path": "http://localhost/blog/[slug]",
        "full_raw_path": "http://localhost/blog/hello-world",
        "params": {"slug": "hello-world"},
    }


@pytest.mark.asyncio
async def test_ssr_data_query_params():
    """Query string values reach the page params, behind the route params."""

    class QueryState(rx.State):
        pass

    app = App()
    app._state = QueryState
    app.add_page(lambda: rx.text("post"), route="/blog/[slug]")

    handler = ssr_data(app)
    response = await handler(
        _make_request("/blog/hello-world?q=reflex&utm-source=feed&slug=other")
    )

    data = _parse_response(response)
    page = data["state"][rx.State.get_full_name()]["rx_router_page_rx_state_"]
    raw_path = "/blog/hello-world?q=reflex&utm-source=feed&slug=other"
    assert page == {
        "host": "http://localhost",
        "path": "/blog/[slug]",
        "raw_path": raw_path,
        "full_path": "http://localhost/blog/[slug]",
        "full_raw_path": f"http://localhost{raw_path}",
        "params": {"q": "reflex", "utm_source": "feed", "slug": "hello-world"},
    }


@pytest.mark.asyncio
async def test_ssr_data_frontend_path(mocker: MockerFixture):
    """A path below frontend_path resolves its route relative to frontend_path."""
    conf = rx.Config(app_name="testing", frontend_path="/app")
    mocker.patch("reflex_base.config._get_config", return_value=conf)

    class PrefixState(rx.State):
        pass

    app = App()
    app._state = PrefixState
    app.add_page(lambda: rx.text("post"), route="/blog/[slug]")

    handler = ssr_data(app)
    response = await handler(_make_request("/app/blog/hello-world"))

    data = _parse_response(response)
    page = data["state"][rx.State.get_full_name()]["rx_router_page_rx_state_"]
    assert page == {
        "host": "http://localhost",
        "path": "/blog/[slug]",
        "raw_path": "/app/blog/hello-world",
        "full_path": "http://localhost/blog/[slug]",
        "full_raw_path": "http://localhost/app/blog/hello-world",
        "params": {"slug": "hello-world"},
    }


@pytest.mark.asyncio
async def test_ssr_data_on_load_runs():
    """The on_load handler runs and mutates state before serialization."""

    class LoadState(rx.State):
        title: str = ""

        @rx.event
        def on_load_post(self):
            self.title = "loaded"

    app = App()
    app._state = LoadState
    app.add_page(
        lambda: rx.text(LoadState.title),
        route="/page",
        on_load=LoadState.on_load_post,
    )

    handler = ssr_data(app)
    response = await handler(_make_request("/page"))

    assert response.status_code == 200
    data = _parse_response(response)
    assert data["state"][LoadState.get_full_name()] == {"title_rx_state_": "loaded"}


@pytest.mark.asyncio
async def test_ssr_data_async_on_load():
    """An async on_load handler is properly awaited."""

    class AsyncLoadState(rx.State):
        message: str = ""

        @rx.event
        async def load_data(self):
            self.message = "async-loaded"

    app = App()
    app._state = AsyncLoadState
    app.add_page(
        lambda: rx.text(AsyncLoadState.message),
        route="/async",
        on_load=AsyncLoadState.load_data,
    )

    handler = ssr_data(app)
    response = await handler(_make_request("/async"))

    assert response.status_code == 200
    data = _parse_response(response)
    assert data["state"][AsyncLoadState.get_full_name()] == {
        "message_rx_state_": "async-loaded"
    }


@pytest.mark.asyncio
async def test_ssr_data_on_load_args():
    """An on_load event spec runs with its bound arguments."""

    class ArgLoadState(rx.State):
        title: str = ""
        count: int = 0

        @rx.event
        def load(self, title: str, count: int):
            self.title = title
            self.count = count

    app = App()
    app._state = ArgLoadState
    app.add_page(
        lambda: rx.text(ArgLoadState.title),
        route="/args",
        on_load=ArgLoadState.load("from-args", 3),  # pyright: ignore[reportCallIssue]
    )

    response = await ssr_data(app)(_make_request("/args"))

    data = _parse_response(response)
    assert data["state"][ArgLoadState.get_full_name()] == {
        "title_rx_state_": "from-args",
        "count_rx_state_": 3,
    }


@pytest.mark.asyncio
async def test_ssr_data_on_load_chained_events():
    """Backend events an on_load handler returns or yields run before serializing.

    Frontend events and background tasks are left to the browser's session.
    """

    class ChainLoadState(rx.State):
        steps: list[str] = []

        @rx.event
        def load(self):
            self.steps.append("load")
            return [ChainLoadState.returned, rx.redirect("/elsewhere")]

        @rx.event
        def returned(self):
            self.steps.append("returned")
            yield ChainLoadState.yielded("first")
            yield
            return ChainLoadState.yielded("generator-return")  # noqa: B901

        @rx.event
        async def yielded(self, value: str):
            self.steps.append(value)

        @rx.event(background=True)
        async def background(self):
            async with self:
                self.steps.append("background")

    class OtherChainState(rx.State):
        touched: bool = False

        @rx.event
        async def touch(self):
            self.touched = True
            yield ChainLoadState.background

    app = App()
    app._state = ChainLoadState
    app.add_page(
        lambda: rx.text("chain"),
        route="/chain",
        on_load=[ChainLoadState.load, OtherChainState.touch],
    )

    response = await ssr_data(app)(_make_request("/chain"))

    data = _parse_response(response)
    assert data["state"][ChainLoadState.get_full_name()] == {
        "steps_rx_state_": ["load", "returned", "first", "generator-return"],
    }
    assert data["state"][OtherChainState.get_full_name()] == {
        "touched_rx_state_": True,
    }


@pytest.mark.asyncio
async def test_ssr_data_middleware_blocks_load_events():
    """A middleware that blocks a load or chained event keeps its handler from running."""

    class GuardedState(rx.State):
        steps: list[str] = []

        @rx.event
        def load(self):
            self.steps.append("load")
            return GuardedState.chained

        @rx.event
        def chained(self):
            self.steps.append("chained")

        @rx.event
        def protected(self):
            self.steps.append("protected")

    blocked = {
        GuardedState.get_full_name() + ".chained",
        GuardedState.get_full_name() + ".protected",
    }
    seen: list[str] = []

    class Guard(Middleware):
        async def preprocess(
            self, app: App, state: BaseState, event: Event
        ) -> StateUpdate | None:
            seen.append(event.name)
            return StateUpdate() if event.name in blocked else None

    app = App()
    app._state = GuardedState
    app.add_middleware(Guard())
    app.add_page(
        lambda: rx.text("guarded"),
        route="/guarded",
        on_load=[GuardedState.load, GuardedState.protected],
    )

    response = await ssr_data(app)(_make_request("/guarded"))

    data = _parse_response(response)
    assert data["state"][GuardedState.get_full_name()] == {"steps_rx_state_": ["load"]}
    assert seen == [
        GuardedState.get_full_name() + ".load",
        GuardedState.get_full_name() + ".protected",
        GuardedState.get_full_name() + ".chained",
    ]


@pytest.mark.asyncio
async def test_ssr_data_on_load_awaits_handlers():
    """An on_load handler can await another handler, as in the live session."""

    class AwaitedState(rx.State):
        value: str = ""

        @rx.event
        def fill(self, value: str):
            self.value = value

    class AwaitingState(rx.State):
        steps: list[str] = []

        @rx.event
        async def load(self):
            await AwaitedState.fill("awaited")
            self.steps.append("after")

    app = App()
    app._state = AwaitingState
    app.add_page(
        lambda: rx.text("awaiting"),
        route="/awaiting",
        on_load=AwaitingState.load,
    )

    response = await ssr_data(app)(_make_request("/awaiting"))

    data = _parse_response(response)
    assert data["state"][AwaitedState.get_full_name()] == {"value_rx_state_": "awaited"}
    assert data["state"][AwaitingState.get_full_name()] == {
        "steps_rx_state_": ["after"]
    }


@pytest.mark.asyncio
async def test_ssr_data_on_load_cannot_modify_other_clients(
    monkeypatch: pytest.MonkeyPatch,
):
    """An on_load handler has no authority over another client's state, as in the live session."""
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")

    class ScopedState(rx.State):
        outcome: str = ""

        @rx.event
        async def load(self):
            try:
                async with app.modify_state(
                    BaseStateToken(ident="other-client", cls=ScopedState)
                ):
                    self.outcome = "modified"
            except SessionAuthorizationError as error:
                self.outcome = str(error)

    app = App()
    app._state = ScopedState
    app._event_namespace = AsyncMock()
    app.add_page(lambda: rx.text("scoped"), route="/scoped", on_load=ScopedState.load)

    response = await ssr_data(app)(_make_request("/scoped"))

    data = _parse_response(response)
    assert data["state"][ScopedState.get_full_name()] == {
        "outcome_rx_state_": "The session does not authorize this client token."
    }


@pytest.mark.asyncio
async def test_ssr_data_async_computed_var():
    """Async computed vars are awaited, as a hydrate sends them."""

    class AsyncVarState(rx.State):
        name: str = "default"

        @rx.event
        def load(self):
            self.name = "loaded"

        @rx.var
        async def greeting(self) -> str:
            return f"hello {self.name}"

    app = App()
    app._state = AsyncVarState
    app.add_page(
        lambda: rx.text(AsyncVarState.greeting),
        route="/async-var",
        on_load=AsyncVarState.load,
    )

    response = await ssr_data(app)(_make_request("/async-var"))

    data = _parse_response(response)
    assert data["state"][AsyncVarState.get_full_name()] == {
        "name_rx_state_": "loaded",
        "greeting_rx_state_": "hello loaded",
    }


@pytest.mark.asyncio
async def test_ssr_data_on_load_error_graceful():
    """If on_load raises, the endpoint returns state with defaults (no crash)."""

    class ErrorState(rx.State):
        value: str = "untouched"

        @rx.event
        def bad_handler(self):
            msg = "boom"
            raise RuntimeError(msg)

    app = App()
    app._state = ErrorState
    app.add_page(
        lambda: rx.text(ErrorState.value),
        route="/error",
        on_load=ErrorState.bad_handler,
    )

    handler = ssr_data(app)
    response = await handler(_make_request("/error"))

    assert response.status_code == 200
    data = _parse_response(response)
    # State should still be returned with original defaults.
    assert data["state"][ErrorState.get_full_name()] == {"value_rx_state_": "untouched"}


@pytest.mark.asyncio
async def test_ssr_data_request_is_anonymous():
    """The render keeps only headers a browser sets itself, and no client IP.

    The body is the caller's to write, so a header a reverse proxy vouches for,
    such as an identity header it strips and sets on every request, could be
    forged in it, and the address the request came from is the proxy's or the
    render server's.
    """

    class IdentityState(rx.State):
        user: str = "unset"
        ip: str = "unset"

        @rx.event
        def on_load_identity(self):
            self.user = self.router.headers.raw_headers.get("x-forwarded-user", "")
            self.ip = self.router.session.client_ip

    app = App()
    app._state = IdentityState
    app.add_page(
        lambda: rx.text(IdentityState.user),
        route="/",
        on_load=IdentityState.on_load_identity,
    )

    request = _make_request(
        "/",
        headers={
            "host": "app.example.com",
            "origin": "https://app.example.com",
            "referer": "https://search.example.com/",
            "user-agent": "Googlebot",
            "accept-language": "de-DE",
            "x-forwarded-user": "alice",
            "x-forwarded-for": "203.0.113.7",
            "authorization": "Bearer stolen",
            "cookie": "session=alice",
        },
    )
    request.client.host = "10.0.0.5"
    response = await ssr_data(app)(request)

    assert response.status_code == 200
    data = _parse_response(response)
    assert data["state"][IdentityState.get_full_name()] == {
        "user_rx_state_": "",
        "ip_rx_state_": "0.0.0.0",
    }
    root = data["state"][rx.State.get_full_name()]
    kept = {
        "host": "app.example.com",
        "origin": "https://app.example.com",
        "referer": "https://search.example.com/",
        "user-agent": "Googlebot",
        "accept-language": "de-DE",
    }
    assert root["rx_router_headers_rx_state_"] == {
        "host": "app.example.com",
        "origin": "https://app.example.com",
        "upgrade": "",
        "connection": "",
        "pragma": "",
        "cache_control": "",
        "user_agent": "Googlebot",
        "sec_websocket_version": "",
        "sec_websocket_key": "",
        "sec_websocket_extensions": "",
        "accept_encoding": "",
        "accept_language": "de-DE",
        "raw_headers": kept,
    }
    session = root["rx_router_session_rx_state_"]
    # Each request gets a new client token.
    assert is_client_token(session["client_token"])
    assert {**session, "client_token": "<token>"} == {
        "client_token": "<token>",
        "client_ip": "0.0.0.0",
        "session_id": "__ssr__",
        "backend_url": "",
    }


@pytest.mark.asyncio
async def test_ssr_data_unknown_route():
    """An unknown path resolves to the 404 route."""

    class NotFoundState(rx.State):
        pass

    app = App()
    app._state = NotFoundState
    app.add_page(lambda: rx.text("home"), route="/")

    handler = ssr_data(app)
    response = await handler(_make_request("/this/does/not/exist"))

    assert response.status_code == 200
    data = _parse_response(response)
    root = data["state"][rx.State.get_full_name()]
    assert root["rx_router_route_id_rx_state_"] == "/404"
    assert root["rx_router_page_rx_state_"] == {
        "host": "http://localhost",
        "path": "/404",
        "raw_path": "/this/does/not/exist",
        "full_path": "http://localhost/404",
        "full_raw_path": "http://localhost/this/does/not/exist",
        "params": {},
    }


@pytest.mark.asyncio
async def test_ssr_data_cache_control_header():
    """The response includes Cache-Control: no-cache."""

    class CacheState(rx.State):
        pass

    app = App()
    app._state = CacheState
    app.add_page(lambda: rx.text("c"), route="/")

    handler = ssr_data(app)
    response = await handler(_make_request("/"))

    assert response.headers["cache-control"] == "no-cache"
