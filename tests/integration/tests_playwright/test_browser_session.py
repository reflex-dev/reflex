"""The browser session keeps a tab's state across reloads on either transport."""

import json
from collections.abc import Generator
from typing import Literal

import pytest
from playwright.sync_api import Browser, Page, expect

from reflex.testing import AppHarness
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
