"""End-to-end tests for a non-default ``AuthPlugin(auth=...)`` and page overrides.

Two apps exercise the configurable secure-by-default value end-to-end:

- ``PublicByDefaultApp`` (``AuthPlugin(auth=False)``, no IdP needed): an
  unspecified page is public, while an explicit ``@reflex_auth.page(auth=True)`` still
  redirects an anonymous visitor to ``/login`` — the page-level override takes
  precedence over the public default.
- ``AdminDefaultApp`` (``AuthPlugin(auth=<admins-only check>)``, against the mock
  IdP): an unspecified page runs the check after login (admin allowed; non-admin
  denied and redirected to ``/forbidden``), while an explicit
  ``@reflex_auth.page(auth=True)`` page requires only login — proving the explicit
  override beats the callable default.
"""

from __future__ import annotations

import re
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness
from tests.integration.auth_harness import (
    AuthPluginHarness,
    base_url,
    login_and_open,
    login_via_palette,
)

# ``AuthPlugin(auth=False)``: everything public by default. No braces in the
# template body — ``AuthPluginHarness`` runs ``.format(app_name=...)`` on it.
PUBLIC_BY_DEFAULT_RXCONFIG = """
import reflex as rx
import reflex_auth

config = rx.Config(
    app_name="{app_name}",
    plugins=[reflex_auth.AuthPlugin(auth=False)],
)
"""

# ``AuthPlugin(auth=<callable>)``: the default for every untagged surface is an
# admins-only check. Defined at module scope in rxconfig (a plain check that only
# reads the context at call time imports nothing problematic). Avoids ``{}``
# literals so ``str.format`` does not treat them as fields.
ADMIN_DEFAULT_RXCONFIG = """
import reflex as rx
import reflex_auth


def admins_only(ctx):
    userinfo = ctx.auth_user_state.userinfo
    if not userinfo:
        return False
    return "admins" in (userinfo.get("groups") or [])


config = rx.Config(
    app_name="{app_name}",
    plugins=[reflex_auth.AuthPlugin(auth=admins_only)],
)
"""


def PublicByDefaultApp():
    """App whose ``AuthPlugin`` default is public; one page opts back into login."""
    import reflex_auth

    import reflex as rx

    @reflex_auth.page(route="/")  # unspecified -> follows the public default
    def index() -> rx.Component:
        return rx.text("home", id="home")

    @reflex_auth.page(route="/admin", auth=True)  # explicit override -> require login
    def admin() -> rx.Component:
        return rx.text("admin-content", id="admin")

    app = reflex_auth.App()
    assert app


def AdminDefaultApp():
    """App whose ``AuthPlugin`` default is an admins-only check."""
    import reflex_auth
    from reflex_auth import AuthUserState

    import reflex as rx

    class DashState(rx.State):
        # Protected by the callable default; withheld (placeholder kept) unless
        # the check passes, so admin-vs-denied is observable on the client.
        @reflex_auth.var(initial_value="secret-placeholder")
        def secret_view(self) -> str:
            return "secret-real"

    @reflex_auth.page(route="/", auth=False)
    def index() -> rx.Component:
        return rx.text("home", id="home")

    @reflex_auth.page(
        route="/dashboard"
    )  # unspecified -> follows the admins-only default
    def dashboard() -> rx.Component:
        return rx.vstack(
            rx.text("dashboard-shell", id="dashboard"),
            rx.text(DashState.secret_view, id="secret"),
            rx.text(AuthUserState.name, id="user-name"),
        )

    @reflex_auth.page(route="/forced", auth=True)  # explicit override -> login only
    def forced() -> rx.Component:
        return rx.vstack(
            rx.text("forced-content", id="forced"),
            rx.text(AuthUserState.name, id="forced-user-name"),
        )

    app = reflex_auth.App()
    assert app


class PublicByDefaultHarness(AuthPluginHarness):
    """Harness running ``PublicByDefaultApp`` with ``AuthPlugin(auth=False)``."""

    rxconfig_template = PUBLIC_BY_DEFAULT_RXCONFIG


class AdminDefaultHarness(AuthPluginHarness):
    """Harness running ``AdminDefaultApp`` with an admins-only default check."""

    rxconfig_template = ADMIN_DEFAULT_RXCONFIG


@pytest.fixture(scope="module")
def public_app(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Run ``PublicByDefaultApp`` (no IdP needed — anonymous paths only).

    Yields:
        The running app harness.
    """
    with PublicByDefaultHarness.create(
        root=tmp_path_factory.mktemp("public_by_default_app"),
        app_source=PublicByDefaultApp,
    ) as harness:
        yield harness


@pytest.fixture(scope="module")
def admin_app(tmp_path_factory, mock_idp: str) -> Generator[AppHarness, None, None]:
    """Run ``AdminDefaultApp`` against the mock IdP for the test module.

    Yields:
        The running app harness.
    """
    with AdminDefaultHarness.create(
        root=tmp_path_factory.mktemp("admin_default_app"),
        app_source=AdminDefaultApp,
    ) as harness:
        yield harness


# ---- AuthPlugin(auth=False): public by default, explicit override wins --------


def test_unspecified_page_public_when_default_false(public_app: AppHarness, page: Page):
    """A bare page renders for an anonymous visitor when the default is public."""
    page.goto(base_url(public_app))

    expect(page.locator("#home")).to_have_text("home")


def test_explicit_auth_true_redirects_anonymous_under_public_default(
    public_app: AppHarness, page: Page
):
    """An explicit ``auth=True`` page redirects anonymous visitors even when the
    plugin default is public — the page-level override takes precedence.

    This is the regression guard: before the fix the page guard read the global
    default and served ``/admin`` to anonymous visitors.
    """
    page.goto(base_url(public_app) + "/admin")

    page.wait_for_url(re.compile(r"/login"))
    assert "redirect_to=%2Fadmin" in page.url


# ---- AuthPlugin(auth=<admins-only check>): callable default -------------------


def test_callable_default_allows_admin_on_unspecified_page(
    admin_app: AppHarness, page: Page
):
    """An admin passes the callable default on an unspecified page (content shown)."""
    assert admin_app.frontend_url is not None
    login_and_open(page, admin_app.frontend_url, "alice", "/dashboard")

    expect(page.locator("#dashboard")).to_have_text("dashboard-shell")
    expect(page.locator("#secret")).to_have_text("secret-real")  # delivered to admin
    expect(page.locator("#user-name")).to_have_text("Alice Admin")


def test_callable_default_denies_non_admin_with_forbidden(
    admin_app: AppHarness, page: Page
):
    """A logged-in non-admin fails the callable default at page load.

    The page guard redirects the denied user to ``/forbidden`` — not ``/login``,
    since the user is already authenticated.
    """
    frontend = base_url(admin_app)
    # Log Bob in first (authenticated, but not an admin) via the public login
    # page, so he lands back in the app before hitting the admins-only page.
    page.goto(frontend + "/login")
    login_via_palette(page, "bob")
    page.wait_for_url(lambda url: url.startswith(frontend) and "callback" not in url)

    # The admins-only default denies Bob at load: redirect to /forbidden.
    page.goto(frontend + "/dashboard")

    page.wait_for_url(re.compile(r"/forbidden"))
    expect(
        page.get_by_text("You don't have permission to view this page.")
    ).to_be_visible()


def test_explicit_auth_true_requires_only_login_under_callable_default(
    admin_app: AppHarness, page: Page
):
    """An explicit ``auth=True`` page requires only login, not the callable default.

    Bob is not an admin, so the admins-only default would deny him; the explicit
    override means ``/forced`` needs only an authenticated user, so he gets in.
    """
    assert admin_app.frontend_url is not None
    login_and_open(page, admin_app.frontend_url, "bob", "/forced")

    expect(page.locator("#forced")).to_have_text("forced-content")
    expect(page.locator("#forced-user-name")).to_have_text("Bob Member")
