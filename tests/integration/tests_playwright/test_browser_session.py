"""The browser session keeps a tab's state across reloads on either transport."""

import asyncio
import json
import pickle
import threading
from collections.abc import Generator
from typing import Literal

import pytest
from playwright.sync_api import Browser, Page, expect

from reflex.testing import AppHarness
from reflex.utils.prerequisites import get_redis_sync
from reflex.utils.token_manager import RedisTokenManager, SocketRecord
from tests.integration.utils import CLIENT_TOKEN_JS, assert_loopback_session_cookies


def BrowserSessionApp():
    """App whose counter lives in the tab's backend state."""
    import reflex as rx

    class SessionState(rx.State):
        count: int = 0

        @rx.event
        def increment(self):
            self.count += 1

    def index():
        return rx.vstack(
            rx.text(SessionState.count, id="count"),
            rx.button("Increment", id="increment", on_click=SessionState.increment),
        )

    app = rx.App()
    app.add_page(index)


@pytest.fixture(scope="module", params=["websocket", "socketio"])
def browser_session(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Start the app on one event transport, in the default session mode.

    Args:
        request: The fixture request, whose param names the transport.
        tmp_path_factory: Pytest fixture for temporary directories.

    Yields:
        The running app harness.
    """
    transport = request.param
    with pytest.MonkeyPatch.context() as env:
        env.setenv("REFLEX_TRANSPORT", transport)
        # The default, enforce: a tab whose socket arrives without the session
        # cookie that owns its token gets a new token, and with it new state.
        env.delenv("REFLEX_SESSION_TOKEN_MODE", raising=False)
        with AppHarness.create(
            root=tmp_path_factory.mktemp(f"browser_session_{transport}"),
            app_name=f"browser_session_{transport}",
            app_source=BrowserSessionApp,
        ) as harness:
            yield harness


def test_session_cookie_keeps_the_tab_state_across_a_reload(
    browser_session: AppHarness, page: Page
):
    """A cold tab exchanges its socket credential for the cookie its reload sends.

    Args:
        browser_session: The running app harness.
        page: Playwright page.
    """
    assert browser_session.frontend_url is not None
    sockets = []
    page.on("websocket", lambda websocket: sockets.append(websocket.url))
    page.goto(browser_session.frontend_url)
    page.wait_for_function(f"Boolean({CLIENT_TOKEN_JS})")
    token = page.evaluate(CLIENT_TOKEN_JS)
    page.click("#increment")
    expect(page.locator("#count")).to_have_text("1")
    page.wait_for_function(
        "Object.keys(localStorage).some((key) => key.endsWith(':expires_at'))"
    )
    assert browser_session.app_instance is not None
    assert_loopback_session_cookies(
        page, browser_session.app_instance._session_token_manager.cookie_name
    )

    page.reload()

    expect(page.locator("#count")).to_have_text("1")
    assert page.evaluate(CLIENT_TOKEN_JS) == token
    # Each page load connected over the transport under test.
    socketio = browser_session.app_name.endswith("socketio")
    event_sockets = [url for url in sockets if "/_event" in url]
    assert len(event_sockets) == 2
    assert all(("EIO=" in url) is socketio for url in event_sockets)


@pytest.mark.parametrize("mode", ["enforce", "warn"])
def test_a_client_token_from_another_browser(
    browser_session: AppHarness,
    page: Page,
    browser: Browser,
    monkeypatch: pytest.MonkeyPatch,
    mode: Literal["enforce", "warn"],
):
    """A browser that presents another browser's client token gets fresh state.

    Only under enforce: warn lets it keep the token, and with it the state.

    Args:
        browser_session: The running app harness.
        page: Playwright page of the tab that owns the token.
        browser: The browser, for a second context with its own cookies.
        monkeypatch: Pytest fixture to select the session mode.
        mode: The session mode.
    """
    monkeypatch.setenv("REFLEX_SESSION_TOKEN_MODE", mode)
    url = browser_session.frontend_url
    assert url is not None
    page.goto(url)
    page.wait_for_function(f"Boolean({CLIENT_TOKEN_JS})")
    token = page.evaluate(CLIENT_TOKEN_JS)
    page.click("#increment")
    expect(page.locator("#count")).to_have_text("1")
    page.wait_for_function(
        "Object.keys(localStorage).some((key) => key.endsWith(':expires_at'))"
    )
    stored = page.evaluate("Object.entries(sessionStorage)")
    # A token still linked to a socket is a duplicate tab, which gets a new
    # token in every mode.
    page.goto("about:blank")
    token_manager = browser_session.token_manager()
    assert browser_session._poll_for(lambda: token not in token_manager.token_to_sid)

    other_context = browser.new_context()
    try:
        other = other_context.new_page()
        other.add_init_script(
            "for (const [key, value] of "
            + json.dumps(stored)
            + ") sessionStorage.setItem(key, value);"
        )
        other.goto(url)
        if mode == "warn":
            expect(other.locator("#count")).to_have_text("1")
            assert other.evaluate(CLIENT_TOKEN_JS) == token
            return
        other.wait_for_function(
            f"![null, {json.dumps(token)}].includes({CLIENT_TOKEN_JS})"
        )
        expect(other.locator("#count")).to_have_text("0")
        other.click("#increment")
        other.click("#increment")
        expect(other.locator("#count")).to_have_text("2")
    finally:
        other_context.close()

    page.goto(url)
    expect(page.locator("#count")).to_have_text("1")
    assert page.evaluate(CLIENT_TOKEN_JS) == token


def test_a_tab_whose_token_another_worker_claimed_reconnects_with_a_new_token(
    browser_session: AppHarness, page: Page
):
    """A tab whose token another worker claimed gets a token of its own on its next event.

    The claim unlinks the tab's socket here. Its next event closes the
    connection instead of being ignored, on either transport, and the
    reconnect finds the token held by the other worker.

    Args:
        browser_session: The running app harness.
        page: Playwright page.
    """
    token_manager = browser_session.token_manager()
    if not isinstance(token_manager, RedisTokenManager):
        pytest.skip("Only another worker, which takes redis, claims a connected token.")
    assert browser_session.frontend_url is not None
    page.goto(browser_session.frontend_url)
    page.wait_for_function(f"Boolean({CLIENT_TOKEN_JS})")
    token = page.evaluate(CLIENT_TOKEN_JS)
    page.click("#increment")
    expect(page.locator("#count")).to_have_text("1")
    sid = token_manager.token_to_sid[token]
    page_id = token_manager.token_to_socket[token].page

    redis = get_redis_sync()
    assert redis is not None
    try:
        key = token_manager._get_redis_key(token)
        claim = pickle.dumps(SocketRecord(instance_id="another-worker", sid="its-sid"))
        # Each write notifies anew, should the keyspace subscriber miss one.
        assert browser_session._poll_for(
            lambda: (
                redis.set(key, claim, ex=60) and sid not in token_manager.sid_to_token
            )
        )

        # The event goes down with the connection, and the tab starts over.
        page.click("#increment")
        page.wait_for_function(f"{CLIENT_TOKEN_JS} !== {json.dumps(token)}")
        new_token = page.evaluate(CLIENT_TOKEN_JS)
        expect(page.locator("#count")).to_have_text("0")
        page.click("#increment")
        expect(page.locator("#count")).to_have_text("1")
        assert redis.get(token_manager._get_redis_key(new_token)) == pickle.dumps(
            SocketRecord(
                instance_id=token_manager.instance_id,
                sid=token_manager.token_to_sid[new_token],
                page=page_id,
            )
        )
        assert redis.get(key) == claim
    finally:
        redis.close()


def test_a_tab_reconnecting_before_its_old_socket_is_dropped_keeps_its_token(
    browser_session: AppHarness, page: Page, monkeypatch: pytest.MonkeyPatch
):
    """A tab that reconnects before the server dropped its old socket keeps its token and state.

    The old socket's token cleanup is held back, as on a server that has not
    yet seen the socket die. The reconnect comes from the same page load, so
    it takes the token over, on either transport, instead of being given a new
    one with a fresh state, and the late cleanup leaves the token with it.

    Args:
        browser_session: The running app harness.
        page: Playwright page.
        monkeypatch: Pytest monkeypatch fixture.
    """
    assert browser_session.frontend_url is not None
    # Offline emulation closes a socket to an address, but not to "localhost".
    page.goto(browser_session.frontend_url.replace("localhost", "127.0.0.1"))
    page.wait_for_function(f"Boolean({CLIENT_TOKEN_JS})")
    token = page.evaluate(CLIENT_TOKEN_JS)
    page.click("#increment")
    expect(page.locator("#count")).to_have_text("1")
    token_manager = browser_session.token_manager()
    old_record = token_manager.token_to_socket[token]
    disconnect_token = token_manager.disconnect_token
    held_back: list[str] = []
    cleaned_up: list[str] = []
    release = threading.Event()

    async def held_back_disconnect_token(token: str, sid: str) -> None:
        held_back.append(sid)
        await asyncio.to_thread(release.wait)
        await disconnect_token(token, sid)
        cleaned_up.append(sid)

    monkeypatch.setattr(token_manager, "disconnect_token", held_back_disconnect_token)
    try:
        page.context.set_offline(True)
        try:
            assert browser_session._poll_for(lambda: held_back == [old_record.sid])
        finally:
            page.context.set_offline(False)
        assert browser_session._poll_for(
            lambda: token_manager.token_to_sid.get(token) not in (None, old_record.sid)
        )
        new_sid = token_manager.token_to_sid[token]
        page.click("#increment")
        expect(page.locator("#count")).to_have_text("2")
    finally:
        release.set()
    assert browser_session._poll_for(lambda: cleaned_up == [old_record.sid])

    page.click("#increment")
    expect(page.locator("#count")).to_have_text("3")
    assert page.evaluate(CLIENT_TOKEN_JS) == token
    new_record = SocketRecord(
        instance_id=token_manager.instance_id, sid=new_sid, page=old_record.page
    )
    assert token_manager.token_to_socket[token] == new_record
    assert old_record.sid not in token_manager.sid_to_token
    if isinstance(token_manager, RedisTokenManager):
        redis = get_redis_sync()
        assert redis is not None
        try:
            assert redis.get(token_manager._get_redis_key(token)) == pickle.dumps(
                new_record
            )
        finally:
            redis.close()
