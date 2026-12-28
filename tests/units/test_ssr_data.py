"""Unit tests for the /_ssr_data endpoint handler."""

from __future__ import annotations

import asyncio
import gc
import json
import logging
import re
import weakref
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from pytest_mock import MockerFixture
from reflex_base.event.context import EventContext
from reflex_base.session import SessionToken, is_client_token
from reflex_base.state.token import BaseStateToken
from reflex_base.utils.exceptions import SessionAuthorizationError
from starlette.responses import Response

import reflex as rx
from reflex.app import App
from reflex.istate.manager import get_state_manager
from reflex.istate.manager.redis import StateManagerRedis
from reflex.middleware.middleware import Middleware
from reflex.ssr import ssr_data
from reflex.state import State, StateUpdate


@pytest.fixture(autouse=True)
def _enforce_sessions(monkeypatch: pytest.MonkeyPatch):
    """Authorize state access as a running app does, which the unit tests relax.

    Args:
        monkeypatch: Sets the session token mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")


@pytest.fixture(autouse=True)
def _isolate_ssr_state(clean_registration_context):
    """Serialize the /_ssr_data tree against only each test's own states.

    The endpoint calls ``State.dict()``, which walks every registered substate;
    with a polluted global registry it would serialize (and crash on) unrelated
    states from other modules (e.g. test_app's DynamicState). ``clean_registration_context``
    gives an empty substate registry, but the root ``State``'s per-class dependency
    sets are global — reset them to match the clean context (and restore after),
    so lookups stay consistent and nothing leaks in or out.

    Args:
        clean_registration_context: A fresh, empty registration context.

    Yields:
        None.
    """
    names = (
        "_potentially_dirty_states",
        "_always_dirty_substates",
        "_var_dependencies",
    )
    original = {name: getattr(State, name) for name in names}
    State._potentially_dirty_states = set()
    State._always_dirty_substates = set()
    State._var_dependencies = {}
    State.get_class_substate.cache_clear()
    try:
        yield
    finally:
        for name, value in original.items():
            setattr(State, name, value)
        State.get_class_substate.cache_clear()


def _make_request(
    path: str = "/", headers: dict | None = None, search: str = ""
) -> Mock:
    """Create a mock Starlette Request with the given path and headers.

    Args:
        path: The URL path to include in the request body.
        headers: Optional headers dict to include in the request body.
        search: The URL query string (e.g. ``?q=reflex``).

    Returns:
        A mock Request object.
    """
    body = {"path": path, "search": search, "headers": headers or {}}
    request = Mock()
    request.json = AsyncMock(return_value=body)
    request.client = Mock()
    request.client.host = "127.0.0.1"
    return request


def _serve(app: App) -> EventContext:
    """Connect an app to clients, all of whose traffic is recorded.

    Args:
        app: The app to connect.

    Returns:
        The event context the session middleware sets for a request to the app,
        whose state manager, and whatever it emits or enqueues with, are mocks.
    """
    app._state_manager = Mock(spec=StateManagerRedis)
    app._event_namespace = AsyncMock()
    return EventContext(
        token="",
        state_manager=app._state_manager,
        enqueue_impl=AsyncMock(),
        emit_delta_impl=AsyncMock(),
        emit_event_impl=AsyncMock(),
        emit_result_impl=AsyncMock(),
        call_frontend_impl=AsyncMock(),
        middleware=app,
    )


def _traffic(app: App, context: EventContext) -> list[Any]:
    """Collect what reached the clients and the state of an app.

    Args:
        app: The app, connected by ``_serve``.
        context: The event context ``_serve`` returned.

    Returns:
        The calls to the state manager, the event namespace and the event
        processor of the app.
    """
    return [
        call
        for mock in (
            app._state_manager,
            app._event_namespace,
            context.enqueue_impl,
            context.emit_delta_impl,
            context.emit_event_impl,
            context.emit_result_impl,
            context.call_frontend_impl,
        )
        for call in mock.mock_calls  # pyright: ignore[reportOptionalMemberAccess, reportAttributeAccessIssue]
    ]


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
    assert data["state"] is not None

    # The root State should be present.
    root_name = rx.State.get_full_name()
    assert root_name in data["state"]

    # The user's substate should also be present with the default value.
    substate_name = BasicState.get_full_name()
    assert substate_name in data["state"]
    assert data["state"][substate_name]["title_rx_state_"] == "default"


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
    page = data["state"][root_name]["rx_router_page_rx_state_"]
    assert page["params"] == {"slug": "hello-world"}
    assert page["raw_path"] == "/blog/hello-world"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "slug"),
    [("/blog/hello%20world", "hello world"), ("/blog/a%2Fb", "a/b")],
)
async def test_ssr_data_decodes_route_params(path: str, slug: str):
    """Escaped route params reach the state decoded, as in browser events.

    Args:
        path: The percent-encoded request path.
        slug: The expected decoded slug.
    """

    class PostState(rx.State):
        pass

    app = App()
    app._state = PostState
    app.add_page(lambda: rx.text("post"), route="/blog/[slug]")

    response = await ssr_data(app)(_make_request(path))

    page = _parse_response(response)["state"][rx.State.get_full_name()][
        "rx_router_page_rx_state_"
    ]
    assert page["path"] == "/blog/[slug]"
    assert page["params"] == {"slug": slug}


@pytest.mark.asyncio
async def test_ssr_data_on_load_runs():
    """The on_load handler runs and mutates state before serialization."""

    class LoadState(rx.State):
        title: str = ""

        @rx.event
        def on_load_post(self):
            """Set the title."""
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
    substate_name = LoadState.get_full_name()
    assert data["state"][substate_name]["title_rx_state_"] == "loaded"


@pytest.mark.asyncio
async def test_ssr_data_on_load_payload():
    """An on_load handler bound with arguments receives them."""

    class PayloadState(rx.State):
        post_id: int = 0

        @rx.event
        def load(self, post_id: int):
            """Store the post id.

            Args:
                post_id: The bound post id.
            """
            self.post_id = post_id

    app = App()
    app._state = PayloadState
    app.add_page(
        lambda: rx.text(PayloadState.post_id),
        route="/post",
        on_load=PayloadState.load(123),
    )

    response = await ssr_data(app)(_make_request("/post"))

    data = _parse_response(response)
    assert data["state"][PayloadState.get_full_name()]["post_id_rx_state_"] == 123


@pytest.mark.asyncio
async def test_ssr_data_on_load_chained_events():
    """Backend events an on_load handler returns or yields run before serializing.

    Frontend events and background tasks are left to the browser's session.
    """

    class ChainLoadState(rx.State):
        steps: list[str] = []

        @rx.event
        def load(self):
            """Record the step and chain a backend and a frontend event.

            Returns:
                The chained events.
            """
            self.steps.append("load")
            return [ChainLoadState.returned, rx.redirect("/elsewhere")]

        @rx.event
        def returned(self):
            """Record the step and chain events from a generator.

            Returns:
                The event chained by the generator's return.

            Yields:
                The chained events.
            """
            self.steps.append("returned")
            yield ChainLoadState.yielded("first")
            yield
            return ChainLoadState.yielded("generator-return")  # noqa: B901

        @rx.event
        async def yielded(self, value: str):
            """Record the chained value.

            Args:
                value: The value to record.
            """
            self.steps.append(value)

        @rx.event(background=True)
        async def background(self):
            """Record a step from a background task."""
            async with self:
                self.steps.append("background")

    class OtherChainState(rx.State):
        touched: bool = False

        @rx.event
        async def touch(self):
            """Mark the state and chain a background task.

            Yields:
                The background task.
            """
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
async def test_ssr_data_async_computed_var():
    """Async computed vars are awaited, as a hydrate sends them."""

    class AsyncVarState(rx.State):
        name: str = "default"

        @rx.event
        def load(self):
            """Set the name the computed var reads."""
            self.name = "loaded"

        @rx.var
        async def greeting(self) -> str:
            """Greet the name.

            Returns:
                The greeting.
            """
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
async def test_ssr_data_query_params():
    """Query parameters reach on_load, with route params taking precedence."""

    class SearchState(rx.State):
        q: str = ""

        @rx.event
        def load(self):
            """Copy the ``q`` query parameter."""
            self.q = self.router.url.query_parameters.get("q", "")

    app = App()
    app._state = SearchState
    app.add_page(
        lambda: rx.text(SearchState.q),
        route="/search/[slug]",
        on_load=SearchState.load,
    )

    response = await ssr_data(app)(
        _make_request("/search/hello", search="?q=reflex&slug=x&sort-by=new")
    )

    data = _parse_response(response)
    assert data["state"][SearchState.get_full_name()]["q_rx_state_"] == "reflex"
    page = data["state"][rx.State.get_full_name()]["rx_router_page_rx_state_"]
    assert page["params"] == {"q": "reflex", "slug": "hello", "sort_by": "new"}
    assert page["raw_path"] == "/search/hello?q=reflex&slug=x&sort-by=new"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("path", "search", "page_path", "params", "loaded"),
    [
        (
            "/app/blog/hello-world",
            "?q=reflex",
            "/blog/[slug]",
            {"q": "reflex", "slug": "hello-world"},
            "blog",
        ),
        # A route named like frontend_path loses the prefix only once.
        ("/app/app", "", "/app", {}, "app"),
    ],
)
async def test_ssr_data_frontend_path(
    mocker: MockerFixture,
    path: str,
    search: str,
    page_path: str,
    params: dict[str, str],
    loaded: str,
):
    """The loader's path includes frontend_path; routes are matched without it.

    Args:
        mocker: Patches the config to set frontend_path.
        path: The browser path the loader posts.
        search: The URL query string.
        page_path: The expected route pattern.
        params: The expected page params.
        loaded: The page whose on_load is expected to run.
    """
    mocker.patch(
        "reflex_base.config._get_config",
        return_value=rx.Config(app_name="testing", frontend_path="/app"),
    )

    class PrefixState(rx.State):
        loaded: str = ""

        @rx.event
        def load(self, page: str):
            """Record the loaded page.

            Args:
                page: The page name.
            """
            self.loaded = page

    app = App()
    app._state = PrefixState
    app.add_page(
        lambda: rx.text("post"), route="/blog/[slug]", on_load=PrefixState.load("blog")
    )
    app.add_page(lambda: rx.text("app"), route="/app", on_load=PrefixState.load("app"))

    response = await ssr_data(app)(_make_request(path, search=search))

    data = _parse_response(response)
    assert data["state"][PrefixState.get_full_name()]["loaded_rx_state_"] == loaded
    assert data["state"][rx.State.get_full_name()]["rx_router_page_rx_state_"] == {
        "host": "http://localhost",
        "path": page_path,
        "raw_path": path + search,
        "full_path": f"http://localhost{page_path}",
        "full_raw_path": f"http://localhost{path}{search}",
        "params": params,
    }


@pytest.mark.asyncio
async def test_ssr_data_async_on_load():
    """An async on_load handler is properly awaited."""

    class AsyncLoadState(rx.State):
        message: str = ""

        @rx.event
        async def load_data(self):
            """Set the message asynchronously."""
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
    substate_name = AsyncLoadState.get_full_name()
    assert data["state"][substate_name]["message_rx_state_"] == "async-loaded"


@pytest.mark.asyncio
async def test_ssr_data_on_load_awaits_handlers():
    """An on_load handler can await handlers of other states and use their results.

    They run on the rendered state, may await further handlers, and the backend
    events they chain run before serializing.
    """

    class CommonState(rx.State):
        log: list[str] = []

        @rx.event
        def record(self, step: str) -> int:
            self.log.append(step)
            return len(self.log)

    class PageState(CommonState):
        posts: list[str] = []
        comments: int = 0
        steps: int = 0

        @rx.event
        async def load(self):
            await CommonState.record("page")
            self.posts = await PostState.fetch(2)
            self.comments = await CommentState.count(self.posts)
            await PostState.stream()
            self.steps = await CommonState.record("loaded")

    class CommentState(PageState):
        counted: list[str] = []

        @rx.event
        async def count(self, posts: list[str]) -> int:
            self.counted = posts
            await CommonState.record("comments")
            return len(posts) * 10

    class PostState(rx.State):
        fetched: int = 0
        streamed: list[str] = []

        @rx.event
        async def fetch(self, limit: int) -> list[str]:
            self.fetched = limit
            await CommonState.record(f"posts:{limit}")
            return [f"post {i}" for i in range(limit)]

        @rx.event
        async def stream(self):
            self.streamed.append("first")
            yield PostState.chained("yielded")
            self.streamed.append("second")
            yield rx.redirect("/elsewhere")
            yield PostState.in_background

        @rx.event
        def chained(self, value: str):
            self.streamed.append(value)

        @rx.event(background=True)
        async def in_background(self):
            async with self:
                self.streamed.append("background")

    app = App()
    app._state = PageState
    # A handler that returns a value for its callers is a page load as well.
    app.add_page(
        lambda: rx.text("posts"),
        route="/posts",
        on_load=[PageState.load, PostState.fetch(3)],
    )
    context = _serve(app)

    with context:
        response = await ssr_data(app)(_make_request("/posts"))

    assert response.status_code == 200
    state = _parse_response(response)["state"]
    del state[rx.State.get_full_name()]
    assert state == {
        CommonState.get_full_name(): {
            "log_rx_state_": ["page", "posts:2", "comments", "loaded", "posts:3"],
        },
        PageState.get_full_name(): {
            "comments_rx_state_": 20,
            "posts_rx_state_": ["post 0", "post 1"],
            "steps_rx_state_": 4,
        },
        CommentState.get_full_name(): {"counted_rx_state_": ["post 0", "post 1"]},
        PostState.get_full_name(): {
            "fetched_rx_state_": 3,
            "streamed_rx_state_": ["first", "second", "yielded"],
        },
    }
    assert _traffic(app, context) == []


@pytest.mark.asyncio
async def test_ssr_data_awaited_handler_error():
    """An awaited handler's error is its caller's to catch, or fails the render."""

    class FailingState(rx.State):
        caught: str = ""

        @rx.event
        async def fail(self):
            msg = "boom"
            raise RuntimeError(msg)

        @rx.event
        async def tolerate(self):
            try:
                await FailingState.fail()
            except RuntimeError as err:
                self.caught = str(err)

        @rx.event
        async def propagate(self):
            self.caught = "partial"
            await FailingState.fail()

    app = App()
    app._state = FailingState
    page = lambda: rx.text(FailingState.caught)  # noqa: E731
    app.add_page(page, route="/tolerated", on_load=FailingState.tolerate)
    app.add_page(page, route="/failed", on_load=FailingState.propagate)

    response = await ssr_data(app)(_make_request("/tolerated"))
    assert response.status_code == 200
    assert _parse_response(response)["state"][FailingState.get_full_name()] == {
        "caught_rx_state_": "boom",
    }

    response = await ssr_data(app)(_make_request("/failed"))
    assert (response.status_code, response.body) == (500, b"")


@pytest.mark.asyncio
@pytest.mark.parametrize("awaited", ["client_event", "cancelled_task"])
async def test_ssr_data_cancelled_await_fails(
    awaited: str, caplog: pytest.LogCaptureFixture
):
    """A handler that awaits something cancelled fails the render like an error.

    An event for a client is cancelled because a render drops it. The request
    itself is not cancelled, so it still gets a response.

    Args:
        awaited: The on_load handler, named after what it awaits.
        caplog: Captures the warnings of the render.
    """

    class CancelledState(rx.State):
        value: str = "untouched"

        @rx.event
        def rename(self, value: str):
            self.value = value

        @rx.event
        async def client_event(self):
            self.value = "partial"
            unlocked = asyncio.Event()

            async def rename_client():
                await unlocked.wait()
                await CancelledState.rename("client")

            async with app.modify_state(
                BaseStateToken(ident="client", cls=CancelledState),
                session_token=SessionToken.SYSTEM,
            ):
                renaming = asyncio.create_task(rename_client())
            unlocked.set()
            await renaming

        @rx.event
        async def cancelled_task(self):
            self.value = "partial"
            waiting = asyncio.create_task(asyncio.Event().wait())
            waiting.cancel()
            await waiting

    app = App()
    app._state = CancelledState
    app.add_page(
        lambda: rx.text(CancelledState.value),
        route="/cancelled",
        on_load=[getattr(CancelledState, awaited), CancelledState.rename("next")],
    )
    context = _serve(app)

    async with asyncio.timeout(5):
        with caplog.at_level(logging.WARNING), context:
            response = await ssr_data(app)(_make_request("/cancelled"))

    assert (response.status_code, response.body) == (500, b"")
    (warning,) = caplog.messages
    # The frames of the traceback are its indented lines.
    assert re.sub(r"(?m)^ .*\n", "", warning) == (
        "SSR on_load handler failed for /cancelled: "
        "Traceback (most recent call last):\nasyncio.exceptions.CancelledError\n"
    )
    assert _traffic(app, context) == []


@pytest.mark.asyncio
async def test_ssr_data_on_load_tasks_share_the_state():
    """The tasks an on_load handler starts change the rendered state too.

    They enter it while the handler awaits them, and a handler run that nothing
    awaits is finished before the state is serialized.
    """

    class TaskState(rx.State):
        items: list[str] = []
        late: str = ""

        async def _add(self, item: str):
            async with self:
                await asyncio.sleep(0)
                self.items.append(item)

        @rx.event
        async def load(self):
            await asyncio.gather(self._add("a"), self._add("b"))
            async with self:
                self.items.append("c")
            asyncio.ensure_future(TaskState.finish_late())  # noqa: RUF006
            await asyncio.sleep(0)

        @rx.event
        async def finish_late(self):
            for _ in range(5):
                await asyncio.sleep(0)
            self.late = "done"

    app = App()
    app._state = TaskState
    app.add_page(lambda: rx.text("tasks"), route="/tasks", on_load=TaskState.load)

    async with asyncio.timeout(5):
        response = await ssr_data(app)(_make_request("/tasks"))

    assert _parse_response(response)["state"][TaskState.get_full_name()] == {
        "items_rx_state_": ["a", "b", "c"],
        "late_rx_state_": "done",
    }


@pytest.mark.asyncio
async def test_ssr_data_reaches_no_client():
    """A render gets every state from its own tree and sends nothing to a client.

    Even trusted access to a client's state only finds an empty one, whose
    changes and chained events are discarded.
    """

    class ClientState(rx.State):
        name: str = "default"
        seen: list[str] = []

        @rx.event
        async def load(self):
            self.name = "render"
            seen = [
                (await self.get_state(ClientState)).name,
                await self.get_var_value(OtherState.name),  # pyright: ignore[reportArgumentType]
            ]
            client = BaseStateToken(ident="client", cls=ClientState)
            async with app.modify_state(
                client, session_token=SessionToken.SYSTEM
            ) as root:
                client_state = await root.get_state(ClientState)
                seen.append(client_state.name)
                await ClientState.chain()
                client_state.name = "changed"
            manager_root = await get_state_manager().get_state(client)
            seen.append(type(manager_root).__name__)
            self.seen = seen

        @rx.event
        def chain(self):
            return [ClientState.rename("chained"), rx.redirect("/elsewhere")]

        @rx.event
        def rename(self, name: str):
            self.name = name

    class OtherState(rx.State):
        name: str = "other"

    app = App()
    app._state = ClientState
    app.add_page(lambda: rx.text("client"), route="/client", on_load=ClientState.load)
    context = _serve(app)

    with context:
        response = await ssr_data(app)(_make_request("/client"))

    assert response.status_code == 200
    state = _parse_response(response)["state"]
    assert state[ClientState.get_full_name()] == {
        "name_rx_state_": "render",
        "seen_rx_state_": ["render", "other", "default", "State"],
    }
    assert _traffic(app, context) == []


@pytest.mark.asyncio
async def test_ssr_data_session_authorizes_only_the_render():
    """The session of a render does not authorize access to a client's state."""

    class CuriousState(rx.State):
        error: str = ""

        @rx.event
        async def load(self):
            client = BaseStateToken(ident="client", cls=CuriousState)
            try:
                async with app.modify_state(client):
                    self.error = "entered"
            except SessionAuthorizationError as err:
                self.error = str(err)

    app = App()
    app._state = CuriousState
    app.add_page(lambda: rx.text("x"), route="/curious", on_load=CuriousState.load)
    context = _serve(app)

    with context:
        response = await ssr_data(app)(_make_request("/curious"))

    assert _parse_response(response)["state"][CuriousState.get_full_name()] == {
        "error_rx_state_": "The session does not authorize this client token.",
    }
    assert _traffic(app, context) == []


@pytest.mark.asyncio
async def test_ssr_data_concurrent_renders():
    """Renders running at once share neither a state nor a client token.

    A client that presents the token of a render gets a token of its own.
    """
    both_running = asyncio.Barrier(2)

    class ConcurrentState(rx.State):
        steps: list[str] = []
        token: str = ""

        @rx.event
        async def load(self):
            self.token = EventContext.get().token
            await ConcurrentState.step("before")
            await both_running.wait()
            await ConcurrentState.step("after")

        @rx.event
        def step(self, name: str):
            q = self.router.url.query_parameters["q"]
            self.steps.append(f"{q}:{name}")

    app = App()
    app._state = ConcurrentState
    app.add_page(lambda: rx.text("c"), route="/both", on_load=ConcurrentState.load)

    async with asyncio.timeout(5):
        responses = await asyncio.gather(
            ssr_data(app)(_make_request("/both", search="?q=1")),
            ssr_data(app)(_make_request("/both", search="?q=2")),
        )

    states = [_parse_response(response)["state"] for response in responses]
    tokens = [
        state[rx.State.get_full_name()]["rx_router_session_rx_state_"]["client_token"]
        for state in states
    ]
    assert [state[ConcurrentState.get_full_name()] for state in states] == [
        {
            "steps_rx_state_": [f"{q}:before", f"{q}:after"],
            "token_rx_state_": token,
        }
        for q, token in zip((1, 2), tokens, strict=True)
    ]
    assert tokens[0] != tokens[1]
    sessions = app._session_token_manager
    assert sessions.client_token_for(sessions.create(), tokens[0]) != tokens[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["finished", "raised", "dropped", "cancelled"])
async def test_ssr_data_leaves_nothing_behind(
    outcome: str, caplog: pytest.LogCaptureFixture
):
    """A render frees its state, locks and tasks, and restores the event context.

    Args:
        outcome: How the on_load handler ends.
        caplog: Clears the traceback logged for a failed handler.
    """
    alive: list[weakref.ref] = []
    waiting = asyncio.Event()
    restored = []

    class LeakState(rx.State):
        done: bool = False

        @rx.event
        async def load(self):
            alive.extend((
                weakref.ref(self._get_root_state()),
                weakref.ref(self),
                weakref.ref(get_state_manager()),
            ))
            await asyncio.gather(LeakState.wait(), LeakState.finish())

        @rx.event
        async def finish(self):
            await asyncio.sleep(0)
            if outcome == "raised":
                msg = "boom"
                raise RuntimeError(msg)
            if outcome == "dropped":
                # What awaiting an event that the render drops raises.
                raise asyncio.CancelledError
            self.done = True

        @rx.event
        async def wait(self):
            waiting.set()
            await (
                asyncio.Event().wait() if outcome == "cancelled" else asyncio.sleep(0)
            )

    app = App()
    app._state = LeakState
    app.add_page(lambda: rx.text("leak"), route="/leak", on_load=LeakState.load)
    context = _serve(app)

    async def request() -> Response:
        """Handle a request in the context the session middleware sets.

        Returns:
            The response.
        """
        with context:
            try:
                return await ssr_data(app)(_make_request("/leak"))
            finally:
                restored.append(EventContext.get() is context)

    tasks = asyncio.all_tasks()
    async with asyncio.timeout(5):
        rendering = asyncio.create_task(request())
        await waiting.wait()
        if outcome == "cancelled":
            rendering.cancel()
        (result,) = await asyncio.gather(rendering, return_exceptions=True)
    del rendering
    if outcome == "cancelled":
        assert isinstance(result, asyncio.CancelledError)
    else:
        assert isinstance(result, Response)
        assert result.status_code == (200 if outcome == "finished" else 500)
    del result
    caplog.clear()

    # The state manager purges the state right after its lock is released.
    for _ in range(3):
        await asyncio.sleep(0)
    gc.collect()
    assert asyncio.all_tasks() == tasks
    assert [ref() for ref in alive] == [None, None, None]
    assert restored == [True]
    assert _traffic(app, context) == []


@pytest.mark.asyncio
async def test_ssr_data_middleware(caplog: pytest.LogCaptureFixture):
    """A handler the app's middleware blocks does not run in a render either.

    Args:
        caplog: Captures the warnings of the render.
    """

    class GuardedState(rx.State):
        events: list[str] = []
        secret: str = ""

        @rx.event
        async def load(self):
            self.events.append("load")
            await GuardedState.reveal("awaited")

        @rx.event
        def reveal(self, secret: str):
            self.secret = secret

    class Guard(Middleware):
        async def preprocess(self, app, state, event):
            if event.name.endswith(".reveal"):
                return StateUpdate(
                    delta={GuardedState.get_full_name(): {"secret": "denied"}},
                    events=[rx.redirect("/login")._to_event()],
                )
            return None

        async def postprocess(self, app, state, event, update):
            return update

    app = App()
    app._state = GuardedState
    app.add_middleware(Guard())
    app.add_page(
        lambda: rx.text("guarded"),
        route="/guarded",
        on_load=[GuardedState.load, GuardedState.reveal("loaded")],
    )
    context = _serve(app)

    with caplog.at_level(logging.WARNING), context:
        response = await ssr_data(app)(_make_request("/guarded"))

    assert _parse_response(response)["state"][GuardedState.get_full_name()] == {
        "events_rx_state_": ["load"],
        "secret_rx_state_": "",
    }
    assert caplog.messages == []
    assert _traffic(app, context) == []


@pytest.mark.asyncio
async def test_ssr_data_shared_state(monkeypatch: pytest.MonkeyPatch):
    """An on_load handler that links a shared state renders its default values.

    Args:
        monkeypatch: Restores the root metadata that defining a shared state changes.
    """
    links = State.get_fields()["_reflex_internal_links"]
    monkeypatch.setattr(links, "default", links.default)
    monkeypatch.setattr(links, "default_factory", links.default_factory)

    class RoomState(rx.SharedState):
        name: str = "empty room"
        visits: int = 0

        @rx.event
        async def join(self):
            room = await self._link_to("lobby")
            room.visits += 1

    app = App()
    app._state = State
    app.add_page(lambda: rx.text("room"), route="/room", on_load=RoomState.join)
    context = _serve(app)

    with context:
        response = await ssr_data(app)(_make_request("/room"))

    assert response.status_code == 200
    assert _parse_response(response)["state"][RoomState.get_full_name()] == {
        "name_rx_state_": "empty room",
        "visits_rx_state_": 1,
    }
    assert _traffic(app, context) == []


@pytest.mark.asyncio
async def test_ssr_data_on_load_error_fails():
    """If on_load raises, the endpoint fails instead of returning partial state.

    The loader then renders without SSR state under an error status, which the
    ISR render tier does not cache.
    """

    class ErrorState(rx.State):
        value: str = "untouched"

        @rx.event
        def bad_handler(self):
            """Change the state, then fail.

            Raises:
                RuntimeError: Always.
            """
            self.value = "partial"
            msg = "boom"
            raise RuntimeError(msg)

    app = App()
    app._state = ErrorState
    app.add_page(
        lambda: rx.text(ErrorState.value),
        route="/error",
        on_load=ErrorState.bad_handler,
    )

    response = await ssr_data(app)(_make_request("/error"))

    assert (response.status_code, response.body) == (500, b"")


@pytest.mark.asyncio
async def test_ssr_data_request_is_anonymous():
    """The render keeps only headers a browser sets itself, and no client IP.

    The body is the caller's to write, so a header a reverse proxy vouches for,
    such as an identity header it strips and sets on every request, could be
    forged in it, and the address the request came from is the render tier's or
    the proxy's.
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
            "user-agent": "ReflexISRRenderer/1.0",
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
    assert root["rx_router_headers_rx_state_"] == {
        "host": "app.example.com",
        "origin": "https://app.example.com",
        "upgrade": "",
        "connection": "",
        "pragma": "",
        "cache_control": "",
        "user_agent": "ReflexISRRenderer/1.0",
        "sec_websocket_version": "",
        "sec_websocket_key": "",
        "sec_websocket_extensions": "",
        "accept_encoding": "",
        "accept_language": "de-DE",
        "raw_headers": {
            "host": "app.example.com",
            "origin": "https://app.example.com",
            "referer": "https://search.example.com/",
            "user-agent": "ReflexISRRenderer/1.0",
            "accept-language": "de-DE",
        },
    }
    session = root["rx_router_session_rx_state_"]
    assert is_client_token(session["client_token"])
    assert session == {
        "client_token": session["client_token"],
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
    # Should still return valid state (the 404 handler path).
    assert data["state"] is not None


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
