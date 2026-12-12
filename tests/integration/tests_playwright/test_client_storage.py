"""Browser integration tests for client-side state storage."""

from __future__ import annotations

import re
from collections.abc import Generator
from typing import Any

import pytest
from playwright.sync_api import Page, expect
from reflex_base.constants.state import FIELD_MARKER
from socketio.packet import Packet

from reflex.testing import AppHarness
from tests.integration.utils import CLIENT_TOKEN_KEY_JS, SESSION_REFRESH_KEY_JS


def ClientSide():
    """Build an app that exercises cookie, local, and session storage state."""
    import uuid

    import reflex as rx

    class ClientSideState(rx.State):
        state_var: str = ""
        input_value: str = ""

        @rx.event
        def set_state_var(self, value: str):
            self.state_var = value

        @rx.event
        def set_input_value(self, value: str):
            self.input_value = value

        @rx.event
        def reset_token_no_hydrate(self):
            return rx.run_script(
                "{window.sessionStorage.setItem("
                "Object.keys(sessionStorage).find((key) => key.endsWith(':token')), "
                f"'{uuid.uuid4()}');}}"
            )

    class ClientSideSubState(ClientSideState):
        c1: str = rx.Cookie()
        c2: str = rx.Cookie("c2 default")
        c3: str = rx.Cookie(max_age=2)
        c4: str = rx.Cookie(same_site="strict")
        c5: str = rx.Cookie(path="/foo/")
        c6: str = rx.Cookie(name="c6")
        c7: str = rx.Cookie("c7 default")
        l1: str = rx.LocalStorage()
        l2: str = rx.LocalStorage("l2 default")
        l3: str = rx.LocalStorage(name="l3")
        l4: str = rx.LocalStorage("l4 default")
        l5: str = rx.LocalStorage(sync=True)
        l6: str = rx.LocalStorage(sync=True, name="l6")
        s1: str = rx.SessionStorage()
        s2: str = rx.SessionStorage("s2 default")
        s3: str = rx.SessionStorage(name="s3")
        seen: str = ""
        seen_count: int = 0

        @rx.event
        def set_var(self):
            setattr(self, self.state_var, self.input_value)
            self.state_var = self.input_value = ""

        @rx.event
        def record_seen(self):
            self.seen_count += 1
            self.seen = f"{self.c1}|{self.l1}|{self.l5}|{self.s1}"

    class ClientSideSubSubState(ClientSideSubState):
        c1s: str = rx.Cookie()
        l1s: str = rx.LocalStorage()
        s1s: str = rx.SessionStorage()

        @rx.event
        def set_var(self):
            setattr(self, self.state_var, self.input_value)
            self.state_var = self.input_value = ""

    def index():
        return rx.fragment(
            rx.input(
                value=ClientSideState.router.session.client_token,
                read_only=True,
                id="token",
            ),
            rx.button(
                "New Token - No Hydrate",
                id="new_token",
                on_click=ClientSideState.reset_token_no_hydrate,
            ),
            rx.input(
                placeholder="state var",
                value=ClientSideState.state_var,
                on_change=ClientSideState.setvar("state_var"),
                id="state_var",
            ),
            rx.input(
                placeholder="input value",
                value=ClientSideState.input_value,
                on_change=ClientSideState.setvar("input_value"),
                id="input_value",
            ),
            rx.button(
                "Set ClientSideSubState",
                on_click=ClientSideSubState.set_var,
                id="set_sub_state",
            ),
            rx.button(
                "Set ClientSideSubSubState",
                on_click=ClientSideSubSubState.set_var,
                id="set_sub_sub_state",
            ),
            rx.button(
                "Record seen",
                on_click=ClientSideSubState.record_seen,
                id="record_seen",
            ),
            rx.box(ClientSideSubState.seen, id="seen"),
            rx.box(ClientSideSubState.seen_count, id="seen_count"),
            *(
                rx.box(getattr(ClientSideSubState, name), id=name)
                for name in (
                    "c1",
                    "c2",
                    "c3",
                    "c4",
                    "c5",
                    "c6",
                    "c7",
                    "l1",
                    "l2",
                    "l3",
                    "l4",
                    "l5",
                    "l6",
                    "s1",
                    "s2",
                    "s3",
                )
            ),
            *(
                rx.box(getattr(ClientSideSubSubState, name), id=name)
                for name in (
                    "c1s",
                    "l1s",
                    "s1s",
                )
            ),
        )

    app = rx.App()
    app.add_page(index)
    app.add_page(index, route="/foo")


@pytest.fixture(scope="module")
def client_side(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start the client-storage app once for this module.

    Args:
        tmp_path_factory: pytest tmp_path_factory fixture.

    Yields:
        The running app harness.
    """
    with AppHarness.create(
        root=tmp_path_factory.mktemp("client_side"),
        app_source=ClientSide,
    ) as harness:
        yield harness


@pytest.fixture(scope="module")
def expiring_client_side(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start the client-storage app with states that expire after a short idle time.

    Args:
        tmp_path_factory: pytest tmp_path_factory fixture.

    Yields:
        The running app harness.
    """
    with pytest.MonkeyPatch.context() as monkeypatch:
        # Every state manager expires its states after this many idle seconds.
        monkeypatch.setenv("REFLEX_REDIS_TOKEN_EXPIRATION", "2")
        with AppHarness.create(
            root=tmp_path_factory.mktemp("expiring_client_side"),
            app_source=ClientSide,
            app_name="expiring_client_side",
        ) as harness:
            yield harness


@pytest.fixture
def opened_page(client_side: AppHarness, page: Page) -> Page:
    """Open a fresh browser page at the client-storage app.

    Args:
        client_side: harness for the client-storage app.
        page: Playwright page.

    Returns:
        The page after navigation.
    """
    assert client_side.frontend_url is not None
    page.goto(client_side.frontend_url)
    return page


def _storage(page: Page, name: str) -> dict[str, str]:
    """Read a browser storage area as a plain dictionary.

    Args:
        page: Playwright page.
        name: name of the browser storage area (a window attribute).

    Returns:
        The storage key/value pairs.
    """
    return page.evaluate(
        "(name) => Object.fromEntries(Object.entries(window[name]))", name
    )


def _cookie_map(page: Page) -> dict[str, Any]:
    """Return the app's cookies visible to the page's current URL, indexed by name.

    The framework's own browser session cookie is left out.

    Args:
        page: Playwright page.

    Returns:
        The cookies keyed by cookie name.
    """
    cookies: dict[str, Any] = {}
    for cookie in page.context.cookies(page.url):
        if (name := cookie.get("name")) and "reflex_session_" not in name:
            cookies[name] = cookie
    return cookies


def _assert_cookie(
    cookie: Any,
    value: str,
    *,
    path: str = "/",
    same_site: str = "Lax",
    session: bool = True,
) -> None:
    """Assert the value and attributes of a cookie set by the app.

    Args:
        cookie: Playwright cookie.
        value: Expected URL-encoded value.
        path: Expected cookie path.
        same_site: Expected SameSite attribute.
        session: Whether the cookie must be a session cookie (no expiry).
    """
    assert cookie["value"] == value
    assert cookie["domain"] == "localhost"
    assert cookie["path"] == path
    assert cookie["httpOnly"] is False
    assert cookie["secure"] is False
    assert cookie["sameSite"] == same_site
    assert (cookie["expires"] == -1) is session


def _set_state_value(page: Page, state_var: str, value: str, *, sub_sub=False):
    """Set a storage-backed state value through the app controls.

    Args:
        page: Playwright page.
        state_var: name of the state var to set.
        value: value to set.
        sub_sub: set the var on the sub-sub state instead of the sub state.
    """
    state_input = page.locator("#state_var")
    value_input = page.locator("#input_value")
    expect(state_input).to_have_value("")
    expect(value_input).to_have_value("")
    state_input.fill(state_var)
    value_input.fill(value)
    page.locator("#set_sub_sub_state" if sub_sub else "#set_sub_state").click()
    expect(state_input).to_have_value("")
    expect(value_input).to_have_value("")


def _expect_displayed_values(page: Page, values: dict[str, str]) -> None:
    """Wait until each element shows its expected text.

    Args:
        page: Playwright page.
        values: Expected text by element id.
    """
    for element_id, value in values.items():
        expect(page.locator(f"#{element_id}")).to_have_text(value)


def _wait_for_token(page: Page) -> str:
    """Wait for the page to hydrate and show its client token.

    Args:
        page: Playwright page.

    Returns:
        The client token.
    """
    token = page.locator("#token")
    expect(token).to_have_value(re.compile(r".+"), timeout=30_000)
    return token.input_value()


def _wait_for_state_expiry(harness: AppHarness, token: str) -> None:
    """Wait until the backend dropped the root state of a token.

    Args:
        harness: The running app harness.
        token: The client token.
    """
    from reflex.istate.manager.disk import StateManagerDisk
    from reflex.istate.manager.memory import StateManagerMemory
    from reflex.istate.manager.redis import StateManagerRedis
    from reflex.istate.manager.token import BaseStateToken
    from reflex.state import State
    from reflex.utils.prerequisites import get_redis_sync

    assert harness.app_instance is not None
    manager = harness.app_instance.state_manager
    root_token = BaseStateToken(ident=token, cls=State)
    if isinstance(manager, StateManagerRedis):
        redis = get_redis_sync()
        assert redis is not None
        try:
            AppHarness.expect(lambda: not redis.exists(str(root_token)), timeout=15)
        finally:
            redis.close()
    elif isinstance(manager, StateManagerDisk):
        AppHarness.expect(
            lambda: (
                token not in manager.states
                and not manager.token_path(root_token).exists()
            ),
            timeout=15,
        )
    else:
        assert isinstance(manager, StateManagerMemory)
        AppHarness.expect(lambda: token not in manager.states, timeout=15)


def _record_sent_events(page: Page) -> list[str]:
    """Record the names of the events the page sends from now on.

    Args:
        page: Playwright page, before it connects.

    Returns:
        The list the names are appended to.
    """
    names: list[str] = []

    def on_frame(frame: str | bytes) -> None:
        # Socket.IO event packets use the Engine.IO message and event prefixes, 42.
        if not isinstance(frame, str) or not frame.startswith("42"):
            return
        packet = Packet(encoded_packet=frame[1:])
        if isinstance(packet.data, list) and packet.data[0] == "event":
            names.append(packet.data[1]["name"])

    page.on("websocket", lambda socket: socket.on("framesent", on_frame))
    return names


def test_client_side_state(client_side: AppHarness, opened_page: Page):
    """Verify storage defaults, persistence, scope, sync, and state recreation.

    Args:
        client_side: harness for the client-storage app.
        opened_page: Playwright page opened at the app.
    """
    assert client_side.app_instance is not None
    assert client_side.frontend_url is not None
    page = opened_page
    token = _wait_for_token(page)

    defaults = {
        "c1": "",
        "c2": "c2 default",
        "c3": "",
        "c4": "",
        "c5": "",
        "c6": "",
        "c7": "c7 default",
        "l1": "",
        "l2": "l2 default",
        "l3": "",
        "l4": "l4 default",
        "s1": "",
        "s2": "s2 default",
        "s3": "",
        "c1s": "",
        "l1s": "",
        "s1s": "",
    }
    _expect_displayed_values(page, defaults)
    assert not _cookie_map(page)
    local_storage = _storage(page, "localStorage")
    local_storage.pop("last_compiled_theme", None)
    local_storage.pop(page.evaluate(SESSION_REFRESH_KEY_JS), None)
    local_storage.pop("theme", None)
    assert local_storage == {}

    for name, value in (
        ("c1", "c1 value"),
        ("c2", "c2 value"),
        ("c4", "c4 value"),
        ("c5", "c5 value"),
        ("c6", "c6 throwaway value"),
        ("c6", "c6 value"),
        ("c7", "c7 value"),
        ("l1", "l1 value"),
        ("l2", "l2 value"),
        ("l3", "l3 value"),
        ("l4", "l4 value"),
        ("s1", "s1 value"),
        ("s2", "s2 value"),
        ("s3", "s3 value"),
    ):
        _set_state_value(page, name, value)
    for name, value in (
        ("c1s", "c1s value"),
        ("l1s", "l1s value"),
        ("s1s", "s1s value"),
    ):
        _set_state_value(page, name, value, sub_sub=True)

    sub_state = client_side.get_full_state_name([
        "_client_side_state",
        "_client_side_sub_state",
    ])
    sub_sub_state = client_side.get_full_state_name([
        "_client_side_state",
        "_client_side_sub_state",
        "_client_side_sub_sub_state",
    ])
    # c5 has path /foo/, so it is not visible on this page.
    cookies = _cookie_map(page)
    expected_cookie_values = {
        f"{sub_state}.c1{FIELD_MARKER}": "c1%20value",
        f"{sub_state}.c2{FIELD_MARKER}": "c2%20value",
        f"{sub_state}.c4{FIELD_MARKER}": "c4%20value",
        "c6": "c6%20value",
        f"{sub_state}.c7{FIELD_MARKER}": "c7%20value",
        f"{sub_sub_state}.c1s{FIELD_MARKER}": "c1s%20value",
    }
    assert set(cookies) == set(expected_cookie_values)
    for name, value in expected_cookie_values.items():
        _assert_cookie(
            cookies[name],
            value,
            same_site="Strict" if name.endswith(f".c4{FIELD_MARKER}") else "Lax",
        )

    _set_state_value(page, "c3", "c3 value")
    _assert_cookie(
        _cookie_map(page)[f"{sub_state}.c3{FIELD_MARKER}"], "c3%20value", session=False
    )
    page.wait_for_timeout(2_100)
    assert f"{sub_state}.c3{FIELD_MARKER}" not in _cookie_map(page)

    local_storage = _storage(page, "localStorage")
    local_storage.pop("last_compiled_theme", None)
    local_storage.pop(page.evaluate(SESSION_REFRESH_KEY_JS), None)
    local_storage.pop("theme", None)
    assert local_storage == {
        f"{sub_state}.l1{FIELD_MARKER}": "l1 value",
        f"{sub_state}.l2{FIELD_MARKER}": "l2 value",
        "l3": "l3 value",
        f"{sub_state}.l4{FIELD_MARKER}": "l4 value",
        f"{sub_sub_state}.l1s{FIELD_MARKER}": "l1s value",
    }
    session_storage = _storage(page, "sessionStorage")
    session_storage.pop(page.evaluate(CLIENT_TOKEN_KEY_JS), None)
    assert session_storage == {
        f"{sub_state}.s1{FIELD_MARKER}": "s1 value",
        f"{sub_state}.s2{FIELD_MARKER}": "s2 value",
        "s3": "s3 value",
        f"{sub_sub_state}.s1s{FIELD_MARKER}": "s1s value",
    }

    populated_values = defaults.copy()
    populated_values.update({
        "c1": "c1 value",
        "c2": "c2 value",
        "c3": "c3 value",
        "c4": "c4 value",
        "c5": "c5 value",
        "c6": "c6 value",
        "c7": "c7 value",
        "l1": "l1 value",
        "l2": "l2 value",
        "l3": "l3 value",
        "l4": "l4 value",
        "s1": "s1 value",
        "s2": "s2 value",
        "s3": "s3 value",
        "c1s": "c1s value",
        "l1s": "l1s value",
        "s1s": "s1s value",
    })
    _expect_displayed_values(page, populated_values)

    page.goto(f"{client_side.frontend_url.rstrip('/')}/foo/")
    expect(page).to_have_url(re.compile(r"/foo/?$"))
    _expect_displayed_values(
        page,
        {
            "c1": "c1 value",
            "c2": "c2 value",
            "c3": "",
            "c4": "c4 value",
            "c5": "c5 value",
            "c6": "c6 value",
            "c7": "c7 value",
            "l1": "l1 value",
            "l2": "l2 value",
            "l3": "l3 value",
            "l4": "l4 value",
            "s1": "s1 value",
            "s2": "s2 value",
            "s3": "s3 value",
            "c1s": "c1s value",
            "l1s": "l1s value",
            "s1s": "s1s value",
        },
    )
    expect(page.locator("#c5")).to_have_text("c5 value")

    page.evaluate(f"sessionStorage.setItem({CLIENT_TOKEN_KEY_JS}, '')")
    page.reload()
    token = _wait_for_token(page)
    _expect_displayed_values(
        page,
        {
            "c1": "c1 value",
            "c2": "c2 value",
            "c3": "",
            "c4": "c4 value",
            "c5": "c5 value",
            "c6": "c6 value",
            "c7": "c7 value",
            "l1": "l1 value",
            "l2": "l2 value",
            "l3": "l3 value",
            "l4": "l4 value",
            "s1": "s1 value",
            "s2": "s2 value",
            "s3": "s3 value",
            "c1s": "c1s value",
            "l1s": "l1s value",
            "s1s": "s1s value",
        },
    )
    _assert_cookie(
        _cookie_map(page)[f"{sub_state}.c5{FIELD_MARKER}"], "c5%20value", path="/foo/"
    )

    other_tab = page.context.new_page()
    other_tab.goto(client_side.frontend_url)
    assert _wait_for_token(other_tab) != token
    _set_state_value(other_tab, "l5", "l5 value")
    _set_state_value(other_tab, "l6", "l6 value")
    expect(other_tab.locator("#l5")).to_have_text("l5 value")
    expect(other_tab.locator("#l6")).to_have_text("l6 value")
    _set_state_value(other_tab, "s1", "other tab s1")
    _expect_displayed_values(
        other_tab, {"s1": "other tab s1", "s2": "s2 default", "s3": ""}
    )
    expect(page.locator("#l5")).to_have_text("l5 value")
    expect(page.locator("#l6")).to_have_text("l6 value")
    expect(page.locator("#s1")).to_have_text("s1 value")

    page.locator("#new_token").click()
    _set_state_value(page, "c1", "c1 post expire")
    _expect_displayed_values(
        page,
        {
            "c1": "c1 post expire",
            "c2": "c2 value",
            "c3": "",
            "c4": "c4 value",
            "c5": "c5 value",
            "c6": "c6 value",
            "c7": "c7 value",
            "l1": "l1 value",
            "l2": "l2 value",
            "l3": "l3 value",
            "l4": "l4 value",
            "l5": "l5 value",
            "l6": "l6 value",
            "s1": "s1 value",
            "s2": "s2 value",
            "s3": "s3 value",
            "c1s": "c1s value",
            "l1s": "l1s value",
            "s1s": "s1s value",
        },
    )

    page.context.clear_cookies()
    page.evaluate("localStorage.clear()")
    expect(other_tab.locator("#l5")).to_have_text("")
    expect(other_tab.locator("#l6")).to_have_text("")
    page.reload()
    _wait_for_token(page)
    _expect_displayed_values(
        page,
        defaults
        | {
            "c1s": "",
            "l1s": "",
            "s1": "s1 value",
            "s2": "s2 value",
            "s3": "s3 value",
            "s1s": "s1s value",
        },
    )


# What Chromium does for a page it denies site storage (a cross-site iframe
# while third-party cookies are blocked, or site data blocked): reading either
# storage throws, and a lock request rejects before its callback runs.
DENY_STORAGE_JS = """
(() => {
  const denied = () =>
    new DOMException("Access is denied for this document.", "SecurityError");
  for (const name of ["localStorage", "sessionStorage"]) {
    Object.defineProperty(window, name, {
      configurable: true,
      get() {
        throw denied();
      },
    });
  }
  window.__lockRequests = 0;
  Object.defineProperty(LockManager.prototype, "request", {
    configurable: true,
    value() {
      window.__lockRequests++;
      return Promise.reject(denied());
    },
  });
})();
"""


def test_storage_denied_by_browser(client_side: AppHarness, page: Page):
    """A page the browser denies storage and locks connects, and its storage vars act like state.

    Args:
        client_side: harness for the client-storage app.
        page: Playwright page.
    """
    assert client_side.frontend_url is not None
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script(DENY_STORAGE_JS)
    page.goto(client_side.frontend_url)
    _wait_for_token(page)

    _set_state_value(page, "l1", "l1 value")
    _set_state_value(page, "s1", "s1 value")
    _set_state_value(page, "l1s", "l1s value", sub_sub=True)
    _expect_displayed_values(
        page,
        {
            "l1": "l1 value",
            "l2": "l2 default",
            "s1": "s1 value",
            "s2": "s2 default",
            "l1s": "l1s value",
        },
    )
    assert page.evaluate("window.__lockRequests") == 1
    assert errors == []


def test_json_cookie_values(client_side: AppHarness, opened_page: Page):
    """JSON cookie strings survive refresh without parsing or mutation.

    Args:
        client_side: harness for the client-storage app.
        opened_page: Playwright page opened at the app.
    """
    assert client_side.frontend_url is not None
    page = opened_page
    _wait_for_token(page)

    def assert_cookie_after_refresh(cookie_id: str, value: str) -> None:
        _set_state_value(page, cookie_id, value)
        expect(page.locator(f"#{cookie_id}")).to_have_text(value)
        page.reload()
        _wait_for_token(page)
        expect(page.locator(f"#{cookie_id}")).to_have_text(value)

    assert_cookie_after_refresh(
        "c1",
        '{"access_token": "redacted", "refresh_token": "redacted", "created_at": 1234567890, "expires_in": 3600}',
    )
    assert_cookie_after_refresh("c2", '["item1", "item2", "item3"]')
    assert_cookie_after_refresh(
        "c1",
        '{"user": {"id": 123, "name": "test"}, "settings": {"theme": "dark", "notifications": true}, "data": [1, 2, 3]}',
    )
    assert_cookie_after_refresh(
        "c2", '{"message": "Hello \\"world\\"", "path": "/api/v1", "count": 42}'
    )
    assert_cookie_after_refresh("c1", "{}")
    assert_cookie_after_refresh("c2", "[]")


def test_client_storage_survives_backend_state_expiry(
    expiring_client_side: AppHarness, page: Page
):
    """Events after the state expired see the browser storage of the connected tab.

    Args:
        expiring_client_side: harness for the client-storage app with short-lived states.
        page: Playwright page.
    """
    assert expiring_client_side.frontend_url is not None
    sent = _record_sent_events(page)
    page.goto(expiring_client_side.frontend_url)
    token = _wait_for_token(page)
    stored = {
        "c1": "c1 value",
        "l1": "l1 value",
        "l5": "l5 value",
        "s1": "s1 value",
    }
    for name, value in stored.items():
        _set_state_value(page, name, value)
    _expect_displayed_values(page, stored)
    sub_state = expiring_client_side.get_full_state_name([
        "_client_side_state",
        "_client_side_sub_state",
    ])
    browser_storage = {
        "cookie": _cookie_map(page)[f"{sub_state}.c1{FIELD_MARKER}"]["value"],
        "local": _storage(page, "localStorage"),
        "session": _storage(page, "sessionStorage"),
    }

    _wait_for_state_expiry(expiring_client_side, token)
    del sent[:]
    # Both clicks are sent before the backend can answer the first.
    page.evaluate(
        "() => { const button = document.getElementById('record_seen');"
        " button.click(); button.click(); }"
    )
    _expect_displayed_values(
        page,
        {
            "seen": "c1 value|l1 value|l5 value|s1 value",
            "seen_count": "2",
        }
        | stored,
    )
    record_seen = f"{sub_state}.record_seen"
    hydrate = f"{expiring_client_side.get_full_state_name([])}.hydrate_and_load"
    assert sent == [record_seen, record_seen, hydrate]
    assert {
        "cookie": _cookie_map(page)[f"{sub_state}.c1{FIELD_MARKER}"]["value"],
        "local": _storage(page, "localStorage"),
        "session": _storage(page, "sessionStorage"),
    } == browser_storage

    page.locator("#record_seen").click()
    expect(page.locator("#seen_count")).to_have_text("3")
    assert sent == [record_seen, record_seen, hydrate, record_seen]
