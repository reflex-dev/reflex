"""End-to-end ``AuthPlugin`` tests for multi-provider + custom endpoints.

Two user-defined OIDC providers (both pointed at the same mock IdP via
provider-specific ``ACME_*`` / ``GLOBEX_*`` env vars) are configured as
import-path strings, with the friendly routes moved to custom paths. Covers
the login palette, callback demultiplexing to the initiating (non-first)
provider, and logout dispatch to the active provider.
"""

from __future__ import annotations

import os
import re
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness
from tests.integration.auth_harness import AuthPluginHarness, base_url, login_and_open

MULTI_PROVIDER_RXCONFIG = """
import reflex as rx
import reflex_auth

config = rx.Config(
    app_name="{app_name}",
    plugins=[
        reflex_auth.AuthPlugin(
            auth_providers=[
                "{app_name}.providers.AcmeAuthState",
                "{app_name}.providers.GlobexAuthState",
            ],
            login_endpoint="/signin",
            logout_endpoint="/signout",
            auth_callback_endpoint="/oauth-callback",
        ),
    ],
)
"""

# Each provider reads its own ``{PROVIDER}_*`` env vars (set by the
# ``multi_provider_env`` fixture), all pointed at the same mock IdP, so they
# authenticate against it under distinct provider names. Relying on the shared
# ``OIDC_*`` fallback for both is rejected by the plugin's multi-provider
# config validation.
PROVIDERS_MODULE = '''
"""Two user-defined OIDC providers for the multi-provider tests."""

import reflex as rx

from reflex_auth.oidc.state import OIDCAuthState


class AcmeAuthState(OIDCAuthState, rx.State):
    """First configured provider."""

    __provider__ = "acme"


class GlobexAuthState(OIDCAuthState, rx.State):
    """Second configured provider."""

    __provider__ = "globex"
'''


def MultiProviderApp():
    """App with one protected page; auth wiring comes from rxconfig."""
    import reflex_auth
    from reflex_auth import AuthUserState

    import reflex as rx

    class MPState(rx.State):
        secret: rx.Field[str] = rx.field("mp-initial")  # protected by default
        active_provider: rx.Field[str] = rx.field("")  # provider that resolved the user

        @reflex_auth.event  # default auth=True
        async def reveal(self):
            user = await AuthUserState.current() or {}
            provider = await AuthUserState.current_provider()
            self.secret = "mp-revealed-" + str(user.get("sub"))
            self.active_provider = provider.__provider__ if provider else ""

        @reflex_auth.event
        async def clear_auth_user_state(self):
            """Simulate AuthUserState loss (e.g. server restart / state eviction)."""
            auth_user = await self.get_state(AuthUserState)
            auth_user.reset()

        @reflex_auth.event
        async def flush_provider_userinfo_cache(self):
            """Clear every provider's userinfo cache to force computed-var re-evaluation."""
            from reflex_auth.enforcement import get_auth_providers

            for provider_cls in get_auth_providers():
                provider = await self.get_state(provider_cls)
                provider._cached_userinfo = None

    @reflex_auth.page(route="/", auth=False)
    def index() -> rx.Component:
        return rx.text("mp-public", id="public")

    @reflex_auth.page(route="/dashboard")
    def dashboard() -> rx.Component:
        return rx.vstack(
            rx.text("mp-dashboard", id="dashboard"),
            rx.text(AuthUserState.name, id="user-name"),
            rx.text(MPState.secret, id="secret"),
            rx.text(MPState.active_provider, id="active-provider"),
            rx.button("reveal", id="reveal", on_click=MPState.reveal),
            rx.button(
                "clear-auth-user-state",
                id="clear-auth-user-state",
                on_click=MPState.clear_auth_user_state,
            ),
            rx.button(
                "flush-provider-userinfo-cache",
                id="flush-provider-userinfo-cache",
                on_click=MPState.flush_provider_userinfo_cache,
            ),
        )

    app = reflex_auth.App()
    assert app


class MultiProviderHarness(AuthPluginHarness):
    """Harness running ``MultiProviderApp`` with two providers."""

    rxconfig_template = MULTI_PROVIDER_RXCONFIG
    extra_app_files = {"providers.py": PROVIDERS_MODULE}


# The two validated keys (ISSUER_URI, CLIENT_ID) must be provider-specific;
# CLIENT_SECRET still resolves via the shared OIDC_* fallback set by mock_idp.
_PROVIDER_ENV_KEYS = ("ISSUER_URI", "CLIENT_ID")


@pytest.fixture(scope="module")
def multi_provider_env(mock_idp: str) -> Generator[None, None, None]:
    """Point both providers' ``{PROVIDER}_*`` env vars at the same mock IdP.

    The plugin rejects two providers that both resolve a required key only
    through the shared ``OIDC_*`` fallback, so give Acme and Globex their own
    issuer/client-id vars (both targeting ``mock_idp``).
    """
    env = {
        f"{provider}_{key}": (
            mock_idp if key == "ISSUER_URI" else "reflex-integration-test"
        )
        for provider in ("ACME", "GLOBEX")
        for key in _PROVIDER_ENV_KEYS
    }
    saved = {key: os.environ.get(key) for key in env}
    os.environ.update(env)
    yield
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


@pytest.fixture(scope="module")
def multi_provider_app(
    tmp_path_factory, multi_provider_env: None
) -> Generator[AppHarness, None, None]:
    """Run ``MultiProviderApp`` against the mock IdP for the test module.

    Yields:
        The running app harness.
    """
    with MultiProviderHarness.create(
        root=tmp_path_factory.mktemp("multi_provider_app"),
        app_source=MultiProviderApp,
    ) as harness:
        yield harness


def test_protected_page_redirects_to_custom_login_endpoint(
    multi_provider_app: AppHarness, page: Page
):
    """The page guard redirects anonymous visitors to the configured endpoint."""
    page.goto(base_url(multi_provider_app) + "/dashboard")

    page.wait_for_url(re.compile(r"/signin"))
    assert "redirect_to=%2Fdashboard" in page.url


def test_login_palette_renders_button_per_provider(
    multi_provider_app: AppHarness, page: Page
):
    """The login page renders one login button for each configured provider."""
    page.goto(base_url(multi_provider_app) + "/signin")

    expect(page.get_by_role("button", name="Login with Acme")).to_be_visible()
    expect(page.get_by_role("button", name="Login with Globex")).to_be_visible()


def test_login_via_second_provider_demuxes_callback(
    multi_provider_app: AppHarness, page: Page
):
    """Logging in via the non-first provider resolves the user correctly everywhere.

    The custom ``/oauth-callback`` route must resolve the initiating provider
    (Globex) from the OAuth ``state`` parameter, complete its token exchange,
    and land back on the originally requested page with the user resolved —
    including frontend ``Var``s like ``AuthUserState.name`` that previously only worked
    for the first configured provider.
    """
    login_and_open(
        page,
        base_url(multi_provider_app),
        "alice",
        "/dashboard",
        login_path="/signin",
        button_text="Login with Globex",
    )

    page.locator("#reveal").click()

    expect(page.locator("#secret")).to_have_text("mp-revealed-alice")
    expect(page.locator("#active-provider")).to_have_text("globex")
    # Regression: AuthUserState.name used to bind to the first provider's userinfo at
    # compile time, so logging in with Globex (second provider) rendered empty.
    # Now it reads from AuthUserState which is written by whichever provider
    # completed the login.
    expect(page.locator("#user-name")).to_have_text("Alice Admin")


def test_login_via_first_provider_renders_user_claim_var(
    multi_provider_app: AppHarness, page: Page
):
    """``AuthUserState.name`` renders the logged-in user's claim with custom providers.

    Regression: the provider registry used to be wired only in ``pre_compile``,
    which runs after page builders are evaluated — so ``AuthUserState.name`` compiled
    against the default ``GenericOIDCAuthState`` and rendered empty for users
    of configured providers. The registry must be wired at app construction
    (``register_routes``).
    """
    login_and_open(
        page,
        base_url(multi_provider_app),
        "alice",
        "/dashboard",
        login_path="/signin",
        button_text="Login with Acme",
    )

    expect(page.locator("#user-name")).to_have_text("Alice Admin")


def test_custom_logout_endpoint_dispatches_active_provider(
    multi_provider_app: AppHarness, page: Page
):
    """/signout finds the provider actually holding tokens and logs out via it."""
    login_and_open(
        page,
        base_url(multi_provider_app),
        "bob",
        "/dashboard",
        login_path="/signin",
        button_text="Login with Globex",
    )

    page.goto(base_url(multi_provider_app) + "/signout")
    page.wait_for_url(re.compile(r"/oauth2/end_session"))
    page.get_by_role("button", name="End session").click()
    page.wait_for_url(re.compile(re.escape(base_url(multi_provider_app))))

    page.goto(base_url(multi_provider_app) + "/dashboard")
    page.wait_for_url(re.compile(r"/signin"))


def test_user_name_repopulates_after_auth_user_state_cleared(
    multi_provider_app: AppHarness, page: Page
):
    """AuthUserState.name re-populates from provider tokens after AuthUserState is lost.

    Regression: ``_populate_auth_user_state`` is only called at initial login
    (``auth_callback`` / ``on_iframe_auth_success``). If ``AuthUserState`` is
    subsequently cleared — e.g. by a server restart, state eviction, or an
    explicit reset — the provider's tokens are still valid and the ``userinfo``
    computed var re-fetches fresh claims on the next evaluation. But nothing
    writes those claims back to ``AuthUserState``, so ``AuthUserState.name`` stays blank
    until the user logs in again.
    """
    login_and_open(
        page,
        base_url(multi_provider_app),
        "alice",
        "/dashboard",
        login_path="/signin",
        button_text="Login with Globex",
    )
    expect(page.locator("#user-name")).to_have_text("Alice Admin")

    # Simulate AuthUserState being lost (server restart / state eviction).
    page.locator("#clear-auth-user-state").click()
    expect(page.locator("#user-name")).to_have_text("")

    # Force the provider's userinfo computed var to re-evaluate by flushing
    # its cache. The re-evaluation fetches fresh claims from the still-valid
    # tokens. With the fix, it also writes them back to AuthUserState so
    # AuthUserState.name is restored. Without the fix this assertion fails.
    page.locator("#flush-provider-userinfo-cache").click()
    expect(page.locator("#user-name")).to_have_text("Alice Admin")
