"""A second login start in a tab must not strand the first.

Every login start used to mint a fresh ``state`` nonce and PKCE verifier over
the tab's previous pair, so finishing an authorization page from an earlier
start failed the ``state`` check and dead-ended the user on the callback page.
These tests drive that sequence through a real browser against the mock IdP:
start, return to the app, start again, then complete the *first* authorization
page. They also cover a callback whose ``state`` belongs to another tab, which
must restart the login once and return to the page the login started from.
"""

from __future__ import annotations

import re
from collections.abc import Generator
from urllib.parse import parse_qs, urlparse

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness
from tests.integration.auth_harness import AuthPluginHarness, authorize_as, base_url

LOGIN_BUTTON = "Login with Generic"


def PendingLoginApp():
    """A public index with the provider's login button and a protected page."""
    import reflex_auth
    from reflex_auth import AuthUserState
    from reflex_auth.oidc.state import GenericOIDCAuthState

    import reflex as rx

    @reflex_auth.page(route="/", auth=False)
    def index() -> rx.Component:
        return rx.vstack(
            GenericOIDCAuthState.get_login_button(),
            rx.text(
                rx.cond(AuthUserState.name, AuthUserState.name, "anonymous"),
                id="who",
            ),
        )

    @reflex_auth.page(route="/dashboard")  # auth=True is the default
    def dashboard() -> rx.Component:
        return rx.vstack(
            rx.text("dashboard-content", id="dashboard"),
            rx.text(AuthUserState.name, id="user-name"),
        )

    app = reflex_auth.App()
    assert app


@pytest.fixture(scope="module")
def pending_login_app(
    tmp_path_factory, mock_idp: str
) -> Generator[AppHarness, None, None]:
    """Run ``PendingLoginApp`` against the mock IdP for the test module.

    Yields:
        The running app harness.
    """
    with AuthPluginHarness.create(
        root=tmp_path_factory.mktemp("pending_login_app"), app_source=PendingLoginApp
    ) as harness:
        yield harness


def _start_login(page: Page) -> str:
    """Click the login button and return the IdP authorization page URL.

    Returns:
        The URL of the IdP authorization page.
    """
    page.get_by_role("button", name=LOGIN_BUTTON).click()
    page.wait_for_url(re.compile(r"/oauth2/authorize"))
    return page.url


def _state_of(url: str) -> str:
    return parse_qs(urlparse(url).query)["state"][0]


def _back_to_login_button(page: Page) -> None:
    """Return to the app page the login started from and wait for it."""
    page.go_back()
    expect(page.get_by_role("button", name=LOGIN_BUTTON)).to_be_visible()


def _landed_on(frontend: str, path: str) -> re.Pattern[str]:
    return re.compile(re.escape(frontend) + re.escape(path) + r"(\?.*)?$")


def test_completing_the_first_of_two_starts_signs_the_user_in(
    pending_login_app: AppHarness, page: Page
):
    """Start twice from the same tab, then finish the first authorization page.

    The tab left for the provider twice. Whichever page the user completes,
    the callback must match what the tab stored, and the user must be signed in
    on the page the login started from.
    """
    frontend = base_url(pending_login_app)
    page.goto(frontend + "/")
    first = _start_login(page)
    _back_to_login_button(page)
    second = _start_login(page)
    assert _state_of(first)
    assert _state_of(second)

    page.goto(first)
    authorize_as(page, "alice")

    page.wait_for_url(_landed_on(frontend, "/"))
    expect(page.locator("#who")).to_have_text("Alice Admin")


def test_a_retried_login_from_a_protected_page_still_lands_on_it(
    pending_login_app: AppHarness, page: Page
):
    """The ``redirect_to`` destination survives a second start and the retry."""
    frontend = base_url(pending_login_app)
    page.goto(frontend + "/dashboard")
    page.wait_for_url(re.compile(r"/login"))
    first = _start_login(page)
    _back_to_login_button(page)
    _start_login(page)

    page.goto(first)
    authorize_as(page, "alice")

    page.wait_for_url(re.compile(r"/dashboard"))
    expect(page.locator("#dashboard")).to_have_text("dashboard-content")
    expect(page.locator("#user-name")).to_have_text("Alice Admin")


# The rejected callback is logged as an error before the login restarts.
@pytest.mark.ignore_console_error
def test_a_callback_for_another_tabs_state_restarts_once_and_returns_home(
    pending_login_app: AppHarness, page: Page
):
    """A ``state`` the tab never issued is rejected, retried once, and recovers.

    Tab 1 and tab 2 have their own client tokens and pending pairs. Tab 2
    completes tab 1's authorization page: the callback carries a ``state`` tab
    2 did not store, so it must be rejected (no token exchange), the login must
    restart automatically with tab 2's own pair, and after authorizing again
    the user must land on the page tab 2 started from, not on the rejected
    callback.
    """
    frontend = base_url(pending_login_app)
    page.goto(frontend + "/")
    other_tabs_page = _start_login(page)

    tab2 = page.context.new_page()
    tab2.goto(frontend + "/")
    own_start = _start_login(tab2)
    assert _state_of(own_start) != _state_of(other_tabs_page)
    _back_to_login_button(tab2)

    tab2.goto(other_tabs_page)
    authorize_as(tab2, "alice")

    # Rejected and restarted: back at the provider with a fresh authorization.
    tab2.wait_for_url(re.compile(r"/oauth2/authorize"))
    assert _state_of(tab2.url) != _state_of(other_tabs_page)
    authorize_as(tab2, "alice")

    tab2.wait_for_url(_landed_on(frontend, "/"))
    expect(tab2.locator("#who")).to_have_text("Alice Admin")
    tab2.close()
