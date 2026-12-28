"""End-to-end tests for the secure-by-default ``AuthPlugin`` (no IdP required).

These exercise the anonymous-visitor paths against a real running app:
protected pages redirect to ``/login``, public pages render, public fields flow
through the delta while protected fields are withheld.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Generator
from urllib.parse import urlparse

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness
from reflex.utils.exceptions import ConfigError
from tests.integration.auth_harness import AuthPluginHarness, base_url


def AuthDefaultApp():
    """App exercising the secure-by-default surfaces (plugin via rxconfig)."""
    import reflex_auth

    import reflex as rx

    class SecretState(rx.State):
        secret: rx.Field[str] = rx.field("initial")  # protected by default
        public_count: rx.Field[int] = reflex_auth.field(0, auth=False)

        @reflex_auth.event(auth=False)
        def bump(self):
            self.public_count += 1
            # Should never reach an anonymous client (protected field).
            self.secret = "leaked"

    class AuditTrailState(rx.State):
        # Public so the anonymous denial events render for the assertion.
        events: rx.Field[list[str]] = reflex_auth.field([], auth=False)

    async def audit_hook(action, outcome, context) -> None:
        """The ``AuthPlugin(audit=...)`` hook: record each emission in state."""
        trail = await context.state.get_state(AuditTrailState)
        trail.events = [*trail.events, f"{action.value}:{outcome.value}"]

    @reflex_auth.page(route="/", auth=False)
    def index() -> rx.Component:
        return rx.vstack(
            rx.text(SecretState.secret, id="secret"),
            rx.text(SecretState.public_count, id="count"),
            rx.button("bump", id="bump", on_click=SecretState.bump),
            rx.text(AuditTrailState.events.join(","), id="audit"),
        )

    @reflex_auth.page(route="/private")
    def private() -> rx.Component:
        return rx.text("private content", id="private")

    app = reflex_auth.App()
    assert app


class AuditedAuthPluginHarness(AuthPluginHarness):
    """Harness whose rxconfig also registers the audit hook by import path.

    Running the whole module with auditing on doubles as coverage that the
    hook never alters the secure-by-default behavior the other tests pin.
    """

    rxconfig_template = """
import reflex as rx
import reflex_auth

config = rx.Config(
    app_name="{app_name}",
    plugins=[reflex_auth.AuthPlugin(audit="{app_name}.{app_name}.audit_hook")],
)
"""


@pytest.fixture(scope="module")
def auth_app(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Run ``AuthDefaultApp`` in an AppHarness for the test module.

    Yields:
        The running app harness.
    """
    with AuditedAuthPluginHarness.create(
        root=tmp_path_factory.mktemp("auth_default_app"),
        app_source=AuthDefaultApp,
    ) as harness:
        yield harness


def test_public_page_renders_with_initial_values(auth_app: AppHarness, page: Page):
    """An ``auth=False`` page renders for an anonymous visitor."""
    page.goto(base_url(auth_app))

    expect(page.locator("#secret")).to_have_text("initial")
    expect(page.locator("#count")).to_have_text("0")


def test_protected_field_withheld_public_field_delivered(
    auth_app: AppHarness, page: Page
):
    """A public handler runs, but the protected field never reaches the client.

    Clicking ``bump`` mutates both fields; the delta must carry the public
    counter while withholding the protected ``secret`` (the client keeps the
    initial value).
    """
    page.goto(base_url(auth_app))
    expect(page.locator("#count")).to_have_text("0")

    page.locator("#bump").click()

    expect(page.locator("#count")).to_have_text("1")
    expect(page.locator("#secret")).to_have_text("initial")


def test_protected_page_redirects_anonymous_to_login(auth_app: AppHarness, page: Page):
    """A protected page sends an anonymous visitor to the login endpoint."""
    page.goto(base_url(auth_app) + "/private")

    page.wait_for_url(re.compile(r"/login"))
    assert urlparse(page.url).path.rstrip("/").endswith("/login")


def test_audit_hook_observes_denied_page_load(auth_app: AppHarness, page: Page):
    """The ``audit=`` hook records the anonymous ``/private`` denial end-to-end.

    The emission happens while the redirect is in flight; its trail entry
    rides the token's state, so it renders once the visitor lands back on the
    public index. The public ``bump`` handler must add nothing.
    """
    page.goto(base_url(auth_app) + "/private")
    page.wait_for_url(re.compile(r"/login"))

    page.goto(base_url(auth_app))
    expect(page.locator("#audit")).to_contain_text("page_load:redirected_to_login")

    audit_text = page.locator("#audit").inner_text()
    page.locator("#bump").click()
    expect(page.locator("#count")).to_have_text("1")
    # Public handlers are not audited: the trail is unchanged after the click.
    expect(page.locator("#audit")).to_have_text(audit_text)


def PlainRxApp():
    """App that misconfigures ``AuthPlugin`` by using a plain ``rx.App()``.

    The ``AuthPlugin`` is registered in ``rxconfig.py`` (by the harness), but the
    app object is a plain ``reflex.App`` instead of ``reflex_auth.App()``. Only ``reflex_auth.App``
    registers the friendly ``/login`` / ``/logout`` / ``/callback`` routes and the
    secure-by-default page guards; a plain ``rx.App`` skips that wiring while the
    plugin still installs its runtime enforcement, so a protected page would
    redirect to a ``/login`` route that was never compiled and 404.
    """
    import reflex as rx

    class IndexState(rx.State):
        value: str = "hello"

    def index() -> rx.Component:
        return rx.text(IndexState.value, id="value")

    app = rx.App()
    app.add_page(index, route="/")


def test_plain_rx_app_with_auth_plugin_fails_fast(tmp_path_factory):
    """``AuthPlugin`` on a plain ``rx.App`` fails fast with an actionable error.

    Without ``reflex_auth.App`` the auth routes are never registered, yet
    the plugin's ``pre_compile`` / ``post_compile`` still wire the
    redirect-to-``/login`` enforcement — so today the app starts and a protected
    redirect 404s far from the real cause. Building the app must instead raise a
    clear error naming ``reflex_auth.App``. The failure happens during app
    construction (before the frontend is built), so the harness raises out of
    ``start()``.
    """
    harness = AuthPluginHarness.create(
        root=tmp_path_factory.mktemp("plain_rx_app_auth_plugin"),
        app_source=PlainRxApp,
    )
    try:
        with pytest.raises(ConfigError) as excinfo:
            harness.start()
    finally:
        # The app never finished starting; tear down what was initialized
        # (resetting the harness's RegistrationContext) without masking the
        # assertion above if cleanup itself complains.
        with contextlib.suppress(Exception):
            harness.stop()

    assert str(excinfo.value) == (
        "AuthPlugin requires the app to be a `reflex_auth.App`, but a "
        "plain `reflex.App` was used. Replace `reflex.App(...)` with "
        "`reflex_auth.App(...)`."
    )
