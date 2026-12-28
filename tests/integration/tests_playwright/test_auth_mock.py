"""End-to-end: mock sign-in signs a browser in with no identity provider.

The app's issuer points at a closed port, so anything that reached for the IdP
would fail; the signed ``_rxe_mock_auth`` cookie is the only way in. An
admins-only default proves the mock claims reach authorization checks, not just
the "is anyone signed in" question.
"""

from __future__ import annotations

import os
import re
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect
from reflex_auth.mock import MOCK_AUTH_SECRET_ENV

from reflex.testing import AppHarness
from tests.integration.auth_harness import (
    AuthPluginHarness,
    base_url,
    sign_in_with_mock_cookie,
)

SECRET = "integration-mock-auth-secret-0123456789"
ADMIN = {"sub": "ada", "name": "Ada Admin", "groups": ["admins"]}
MEMBER = {"sub": "mo", "name": "Mo Member", "groups": ["staff"]}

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


def MockAuthApp():
    """An admins-only app with one page that needs only a signed-in user."""
    import reflex_auth
    from reflex_auth import AuthUserState

    import reflex as rx

    class DashState(rx.State):
        @reflex_auth.var(initial_value="secret-placeholder")
        def secret_view(self) -> str:
            return "secret-real"

    @reflex_auth.page(route="/dashboard")
    def dashboard() -> rx.Component:
        return rx.vstack(
            rx.text(DashState.secret_view, id="secret"),
            rx.text(AuthUserState.name, id="user-name"),
        )

    @reflex_auth.page(route="/members", auth=True)
    def members() -> rx.Component:
        return rx.text(AuthUserState.name, id="member-name")

    app = reflex_auth.App()
    assert app


class MockAuthHarness(AuthPluginHarness):
    """Harness running ``MockAuthApp`` with an admins-only default."""

    rxconfig_template = ADMIN_DEFAULT_RXCONFIG


@pytest.fixture(scope="module")
def mock_auth_app(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Run ``MockAuthApp`` with mock sign-in on and no reachable IdP.

    Yields:
        The running app harness.
    """
    env = {
        MOCK_AUTH_SECRET_ENV: SECRET,
        "OIDC_CLIENT_ID": "mock-auth-test",
        "OIDC_CLIENT_SECRET": "unused",
        "OIDC_ISSUER_URI": "http://127.0.0.1:9",
    }
    saved = {key: os.environ.get(key) for key in env}
    os.environ.update(env)
    try:
        with MockAuthHarness.create(
            root=tmp_path_factory.mktemp("mock_auth_app"),
            app_source=MockAuthApp,
        ) as harness:
            yield harness
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _sign_in(page: Page, claims: dict, *, secret: str = SECRET):
    sign_in_with_mock_cookie(page, claims, secret=secret)


def test_a_mock_admin_passes_the_admins_only_default(
    mock_auth_app: AppHarness, page: Page
):
    _sign_in(page, ADMIN)

    page.goto(base_url(mock_auth_app) + "/dashboard")

    expect(page.locator("#secret")).to_have_text("secret-real")
    expect(page.locator("#user-name")).to_have_text("Ada Admin")


def test_a_mock_member_is_forbidden_the_admins_only_page(
    mock_auth_app: AppHarness, page: Page
):
    _sign_in(page, MEMBER)

    page.goto(base_url(mock_auth_app) + "/dashboard")

    page.wait_for_url(re.compile(r"/forbidden"))


def test_a_mock_member_reaches_a_page_that_needs_only_sign_in(
    mock_auth_app: AppHarness, page: Page
):
    _sign_in(page, MEMBER)

    page.goto(base_url(mock_auth_app) + "/members")

    expect(page.locator("#member-name")).to_have_text("Mo Member")


def test_a_cookie_signed_with_another_secret_is_sent_to_login(
    mock_auth_app: AppHarness, page: Page
):
    _sign_in(page, ADMIN, secret="another-secret-0123456789abcdefgh")

    page.goto(base_url(mock_auth_app) + "/members")

    page.wait_for_url(re.compile(r"/login"))


def test_no_cookie_is_sent_to_login(mock_auth_app: AppHarness, page: Page):
    page.goto(base_url(mock_auth_app) + "/members")

    page.wait_for_url(re.compile(r"/login"))
