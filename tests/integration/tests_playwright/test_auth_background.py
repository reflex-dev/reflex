"""End-to-end: protected values a background event sets reach the signed-in user.

A background event's ``async with self`` reloads the state tree from the state
manager. With redis that tree holds only the states the handler needs, so the
user's ``AuthUserState`` is absent from it unless something loads it, and the
delta filter, which reads identity from the tree it filters, would take the
user for anonymous and send the protected values as their placeholders. CI runs
this module against both state managers; the redis leg is the regression.
"""

from __future__ import annotations

import os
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

SECRET = "integration-background-auth-secret-0123456789"
USER = {"sub": "ada", "name": "Ada Lovelace"}


def BackgroundAuthApp():
    """One page whose protected values are written only by a background event."""
    import reflex_auth

    import reflex as rx

    class ReportState(rx.State):
        report: str = "report-placeholder"

        @reflex_auth.var(initial_value="status-placeholder")
        def status(self) -> str:
            return "status-real" if self.report == "report-real" else "pending"

        @rx.event(background=True)
        async def load_report(self):
            async with self:
                self.report = "report-real"

    @reflex_auth.page(route="/report", on_load=ReportState.load_report)
    def report() -> rx.Component:
        return rx.vstack(
            rx.text(ReportState.report, id="report"),
            rx.text(ReportState.status, id="status"),
        )

    app = reflex_auth.App()
    assert app


@pytest.fixture(scope="module")
def background_auth_app(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Run ``BackgroundAuthApp`` with mock sign-in on and no reachable IdP.

    Yields:
        The running app harness.
    """
    env = {
        MOCK_AUTH_SECRET_ENV: SECRET,
        "OIDC_CLIENT_ID": "background-auth-test",
        "OIDC_CLIENT_SECRET": "unused",
        "OIDC_ISSUER_URI": "http://127.0.0.1:9",
    }
    saved = {key: os.environ.get(key) for key in env}
    os.environ.update(env)
    try:
        with AuthPluginHarness.create(
            root=tmp_path_factory.mktemp("background_auth_app"),
            app_source=BackgroundAuthApp,
        ) as harness:
            yield harness
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def test_a_background_event_delivers_protected_values_to_the_signed_in_user(
    background_auth_app: AppHarness, page: Page
):
    sign_in_with_mock_cookie(page, USER, secret=SECRET)

    page.goto(base_url(background_auth_app) + "/report")

    expect(page.locator("#report")).to_have_text("report-real")
    expect(page.locator("#status")).to_have_text("status-real")
