"""Test case for displaying the connection banner when the websocket drops."""

import asyncio
import concurrent.futures
import contextlib
import json
import pickle
from collections.abc import Generator, Iterator

import pytest
from playwright.sync_api import Page, expect
from redis import Redis
from reflex_base import constants

from reflex.environment import environment
from reflex.istate.manager.redis import StateManagerRedis
from reflex.testing import AppHarness
from reflex.utils.token_manager import RedisTokenManager, SocketRecord
from tests.integration.utils import CLIENT_TOKEN_JS


def ConnectionBanner():
    """App with a connection banner."""
    import asyncio

    import reflex as rx

    class State(rx.State):
        foo: int = 0

        @rx.event
        def set_foo(self, foo: int):
            self.foo = foo

        @rx.event
        async def delay(self):
            await asyncio.sleep(5)

    def index():
        return rx.vstack(
            rx.text("Hello World"),
            rx.input(value=State.foo, read_only=True, id="counter"),
            rx.button(
                "Increment",
                id="increment",
                on_click=State.set_foo(State.foo + 1),
            ),
            rx.button("Delay", id="delay", on_click=State.delay),
        )

    app = rx.App()
    app.add_page(index)


@pytest.fixture(
    params=[constants.CompileContext.RUN, constants.CompileContext.DEPLOY],
    ids=["compile_context_run", "compile_context_deploy"],
)
def simulate_compile_context(request) -> constants.CompileContext:
    """Fixture to simulate reflex cloud deployment.

    Args:
        request: pytest request fixture.

    Returns:
        The context to run the app with.
    """
    return request.param


@pytest.fixture
def connection_banner(
    tmp_path,
    simulate_compile_context: constants.CompileContext,
) -> Generator[AppHarness, None, None]:
    """Start ConnectionBanner app at tmp_path via AppHarness.

    Args:
        tmp_path: pytest tmp_path fixture
        simulate_compile_context: Which context to run the app with.

    Yields:
        running AppHarness instance
    """
    environment.REFLEX_COMPILE_CONTEXT.set(simulate_compile_context)

    with AppHarness.create(
        root=tmp_path,
        app_source=ConnectionBanner,
        app_name=(
            "connection_banner_reflex_cloud"
            if simulate_compile_context == constants.CompileContext.DEPLOY
            else "connection_banner"
        ),
    ) as harness:
        yield harness


@contextlib.contextmanager
def browser_offline(page: Page) -> Iterator[None]:
    """Temporarily take the browser context offline.

    Args:
        page: Playwright page.

    Yields:
        None
    """
    page.context.set_offline(True)
    try:
        yield
    finally:
        page.context.set_offline(False)


def _assert_token(connection_banner: AppHarness, page: Page) -> str:
    """Poll for backend to be up.

    Args:
        connection_banner: AppHarness instance.
        page: Playwright page.

    Returns:
        The token if found, raises an assertion error otherwise.
    """
    page.wait_for_function(f"() => {CLIENT_TOKEN_JS} !== null")
    token = page.evaluate(f"() => {CLIENT_TOKEN_JS}")
    assert token is not None, "token not found"
    return token


@pytest.fixture
def redis(
    connection_banner: AppHarness,
) -> Generator[Redis | None, None, None]:
    """Get the Redis instance from the StateManagerRedis used in the connection_banner test.

    Args:
        connection_banner: AppHarness instance.

    Yields:
        A Redis instance or None if the StateManager is not Redis.
    """
    from reflex.utils.prerequisites import get_redis_sync

    redis = None
    if (app := connection_banner.app_instance) is not None and isinstance(
        app.state_manager, StateManagerRedis
    ):
        redis = get_redis_sync()
    yield redis
    if redis is not None:
        with contextlib.suppress(Exception):
            redis.close()


def test_connection_banner(
    connection_banner: AppHarness, redis: Redis | None, page: Page
):
    """Test that the connection banner is displayed when the websocket drops.

    Args:
        connection_banner: AppHarness instance.
        redis: Redis instance used by the app, or None if not using Redis.
        page: Playwright page.
    """
    assert connection_banner.app_instance is not None
    assert connection_banner.backend is not None
    assert connection_banner.frontend_url is not None
    # Offline emulation does not close a socket to "localhost". The frontend
    # reaches the backend on the host of the page, so open the page by address.
    page.goto(connection_banner.frontend_url.replace("localhost", "127.0.0.1"))
    token = _assert_token(connection_banner, page)
    expect(page.get_by_text("Cannot connect to server")).to_have_count(0)

    # Check that the token association was established.
    app_token_manager = connection_banner.token_manager()
    assert token in app_token_manager.token_to_sid
    sid_before = app_token_manager.token_to_sid[token]
    # The page load the frontend connects from, the same for each reconnect.
    page_id = app_token_manager.token_to_socket[token].page
    assert page_id
    if redis is not None:
        assert isinstance(app_token_manager, RedisTokenManager)
        assert redis.get(app_token_manager._get_redis_key(token)) == pickle.dumps(
            SocketRecord(
                instance_id=app_token_manager.instance_id, sid=sid_before, page=page_id
            )
        )

    delay_button = page.locator("#delay")
    increment_button = page.locator("#increment")
    counter_element = page.locator("#counter")

    # Increment the counter
    increment_button.click()
    expect(counter_element).to_have_value("1")

    # Start a long event before blocking the network, to mark event_processing=true
    delay_button.click()

    with browser_offline(page):
        # Error modal should now be displayed
        expect(page.get_by_text("Cannot connect to server")).to_be_visible()

        # The token association should be removed once the websocket closes on the server.
        assert connection_banner._poll_for(
            lambda: token not in app_token_manager.token_to_sid
        )
        if redis is not None:
            assert isinstance(app_token_manager, RedisTokenManager)
            assert redis.get(app_token_manager._get_redis_key(token)) is None

        # Increment the counter while disconnected
        increment_button.click()
        expect(counter_element).to_have_value("1")

    # Banner should be gone now (network restored on context manager exit)
    expect(page.get_by_text("Cannot connect to server")).to_have_count(0)

    # After reconnecting, the token association should be re-established.
    app_token_manager = connection_banner.token_manager()
    # Make sure the new connection has a different websocket sid.
    sid_after = app_token_manager.token_to_sid[token]
    assert sid_before != sid_after
    if redis is not None:
        assert isinstance(app_token_manager, RedisTokenManager)
        assert redis.get(app_token_manager._get_redis_key(token)) == pickle.dumps(
            SocketRecord(
                instance_id=app_token_manager.instance_id, sid=sid_after, page=page_id
            )
        )

    # Count should have incremented after coming back up
    expect(counter_element).to_have_value("2")


def test_reconnect_before_old_disconnect_keeps_state(
    connection_banner: AppHarness, page: Page
):
    """A tab that reconnects before the server handles its old socket's disconnect keeps its state.

    The server holds back the old socket's disconnect, as when a proxy or the
    network drops the connection without the server noticing for a while. The
    reconnect keeps the token and state, the late disconnect leaves the new
    socket linked, and a duplicated tab still gets its own token.

    Args:
        connection_banner: AppHarness instance.
        page: Playwright page.
    """
    assert connection_banner.app_instance is not None
    assert connection_banner.frontend_url is not None
    event_namespace = connection_banner.app_instance.event_namespace
    assert event_namespace is not None
    frontend_url = connection_banner.frontend_url.replace("localhost", "127.0.0.1")
    page.goto(frontend_url)
    token = _assert_token(connection_banner, page)
    counter_element = page.locator("#counter")
    page.locator("#increment").click()
    expect(counter_element).to_have_value("1")

    app_token_manager = connection_banner.token_manager()
    sid_before = app_token_manager.token_to_sid[token]
    on_disconnect = event_namespace.on_disconnect
    held_disconnects: list[tuple[asyncio.AbstractEventLoop, str]] = []

    def hold_disconnect(sid: str, *args) -> None:
        held_disconnects.append((asyncio.get_running_loop(), sid))

    event_namespace.on_disconnect = hold_disconnect  # pyright: ignore[reportAttributeAccessIssue]
    try:
        with browser_offline(page):
            expect(page.get_by_text("Cannot connect to server")).to_be_visible()
            assert connection_banner._poll_for(
                lambda: sid_before in [sid for _, sid in held_disconnects]
            )
            # The server still links the token to the old socket.
            assert app_token_manager.token_to_sid[token] == sid_before
        expect(page.get_by_text("Cannot connect to server")).to_have_count(0)
    finally:
        del event_namespace.on_disconnect

    assert connection_banner._poll_for(
        lambda: app_token_manager.token_to_sid.get(token) not in (None, sid_before)
    )
    sid_after = app_token_manager.token_to_sid[token]
    assert page.evaluate(f"() => {CLIENT_TOKEN_JS}") == token
    page.locator("#increment").click()
    expect(counter_element).to_have_value("2")

    # The old socket's disconnect arrives late.
    for loop, sid in held_disconnects:
        handled = concurrent.futures.Future()

        def late_disconnect(sid: str = sid, handled=handled) -> None:
            if (task := on_disconnect(sid)) is None:
                handled.set_result(None)
            else:
                task.add_done_callback(lambda _: handled.set_result(None))

        loop.call_soon_threadsafe(late_disconnect)
        handled.result(timeout=5)
    assert app_token_manager.token_to_sid[token] == sid_after
    page.locator("#increment").click()
    expect(counter_element).to_have_value("3")

    # A duplicated tab starts with a copy of the tab's sessionStorage, and so
    # its token, but is another page load.
    storage = page.evaluate("() => Object.entries(sessionStorage)")
    duplicate = page.context.new_page()
    duplicate.add_init_script(
        f"for (const [k, v] of {json.dumps(storage)}) sessionStorage.setItem(k, v);"
    )
    duplicate.goto(frontend_url)
    duplicate.wait_for_function(f"() => ![null, {token!r}].includes({CLIENT_TOKEN_JS})")
    expect(duplicate.locator("#counter")).to_have_value("0")
    expect(counter_element).to_have_value("3")
    assert app_token_manager.token_to_sid[token] == sid_after


def test_cloud_banner(
    connection_banner: AppHarness,
    simulate_compile_context: constants.CompileContext,
    page: Page,
):
    """Test that the connection banner is displayed when the websocket drops.

    Args:
        connection_banner: AppHarness instance.
        simulate_compile_context: Which context to set for the app.
        page: Playwright page.
    """
    assert connection_banner.app_instance is not None
    assert connection_banner.backend is not None
    assert connection_banner.frontend_url is not None
    page.goto(connection_banner.frontend_url)
    page.context.add_cookies([
        {
            "name": "backend-enabled",
            "value": "truly",
            "url": connection_banner.frontend_url,
        }
    ])
    page.reload()
    _assert_token(connection_banner, page)
    expect(page.get_by_text("This app is paused")).to_have_count(0)

    page.context.add_cookies([
        {
            "name": "backend-enabled",
            "value": "false",
            "url": connection_banner.frontend_url,
        }
    ])
    page.reload()
    if simulate_compile_context == constants.CompileContext.DEPLOY:
        expect(page.get_by_text("This app is paused")).to_be_visible()
    else:
        _assert_token(connection_banner, page)
        expect(page.get_by_text("This app is paused")).to_have_count(0)

    page.context.clear_cookies(name="backend-enabled")
    page.reload()
    _assert_token(connection_banner, page)
    expect(page.get_by_text("This app is paused")).to_have_count(0)
