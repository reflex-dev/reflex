"""Popup login returns an embedded app to its pending protected action."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness
from tests.integration.auth_harness import AuthPluginHarness, authorize_as, base_url


def IframeAuthApp():
    """Public embedded page with a protected action and observable replay count."""
    import reflex_auth
    from reflex_auth import AuthUserState
    from reflex_auth.oidc.state import GenericOIDCAuthState

    import reflex as rx

    class ProfileState(rx.State):
        message: str = "initial"
        reveals: int = 0

        @reflex_auth.event
        async def reveal(self):
            user = await AuthUserState.current() or {}
            self.message = "revealed-" + str(user.get("sub"))
            self.reveals += 1

    @reflex_auth.page(route="/", auth=False)
    def index() -> rx.Component:
        return rx.vstack(
            GenericOIDCAuthState.get_login_button(),
            rx.text(
                rx.cond(GenericOIDCAuthState.has_any_token, "ready", "waiting"),
                id="has-token",
            ),
            rx.text(ProfileState.message, id="message"),
            rx.text(ProfileState.reveals, id="reveals"),
            rx.button(
                "Reveal",
                on_click=ProfileState.reveal,
                disabled=rx.cond(rx.State.is_hydrated, False, True),
            ),
        )

    @reflex_auth.page(route="/iframe", auth=False)
    def iframe() -> rx.Component:
        return rx.el.iframe(src="/", width="100%", height="700px")

    app = reflex_auth.App()
    assert app


@pytest.fixture(
    scope="module",
    params=[([], False), ([], True), (["offline_access"], False)],
    ids=["default", "cookies-before-message", "refresh"],
)
def iframe_auth_app(
    tmp_path_factory, mock_idp: str, request
) -> Generator[tuple[AppHarness, bool], None, None]:
    """Exercise popup login with and without an IdP-issued refresh token.

    Yields:
        The running app harness, and whether the IdP issues a refresh token.
    """
    scopes, sync_first = request.param

    class IframeAuthHarness(AuthPluginHarness):
        rxconfig_template = """
import reflex as rx
import reflex_auth


def login_page(**context):
    import reflex as rx
    from reflex_auth.pages import default_login_page
    from reflex_auth.oidc.state import GenericOIDCAuthState

    return rx.vstack(
        default_login_page(**context),
        rx.text(
            rx.cond(GenericOIDCAuthState.has_any_token, "ready", "waiting"),
            id="has-token",
        ),
    )


config = rx.Config(
    app_name="{app_name}",
    plugins=[reflex_auth.AuthPlugin(extra_scopes=SCOPES, login_page=login_page)],
)
""".replace("SCOPES", repr(scopes))

    with IframeAuthHarness.create(
        root=tmp_path_factory.mktemp("iframe_auth_app"), app_source=IframeAuthApp
    ) as harness:
        yield harness, sync_first


@pytest.mark.parametrize(
    "pending", [True, False], ids=["pending-replay", "direct-login"]
)
def test_iframe_popup_login_returns_to_originating_page(
    iframe_auth_app: tuple[AppHarness, bool], page: Page, pending: bool
):
    """The child returns automatically; a saved action runs exactly once."""
    harness, sync_first = iframe_auth_app
    frontend = base_url(harness)
    if sync_first:
        # Hold the real handoff until the opener adopts the popup's shared
        # cookies. This pins the ordering that used to skip return navigation.
        page.add_init_script("""
            window.heldAuthMessage = null;
            window.authMessageReleased = false;
            addEventListener('message', event => {
                if (event.data?.type === 'post_auth_generic' &&
                    !window.authMessageReleased) {
                    window.heldAuthMessage = {origin: event.origin, data: event.data};
                    event.stopImmediatePropagation();
                }
            });
        """)
    page.goto(frontend + "/iframe")
    frame = page.frame_locator("iframe")
    if pending:
        frame.get_by_role("button", name="Reveal", exact=True).click()
        expect(frame.get_by_role("heading", name="Sign in")).to_be_visible()
        child = next(child for child in page.frames if child.parent_frame)
        assert child.evaluate("sessionStorage.getItem('rxe_auth_pending_event')")

    with page.expect_popup() as opened:
        frame.get_by_role("button", name="Login with Generic", exact=True).click()
    popup = opened.value
    with popup.expect_event("close"):
        authorize_as(popup, "alice")

    if sync_first:
        expect(frame.locator("#has-token")).to_have_text("ready")
        child = next(child for child in page.frames if child.parent_frame)
        child.wait_for_function("window.heldAuthMessage !== null")
        child.evaluate("""() => {
            window.authMessageReleased = true;
            dispatchEvent(new MessageEvent('message', window.heldAuthMessage));
            window.heldAuthMessage = null;
        }""")

    if not pending:
        frame.get_by_role("button", name="Reveal", exact=True).click()
    expect(frame.locator("#message")).to_have_text("revealed-alice", timeout=10000)
    expect(frame.locator("#reveals")).to_have_text("1")
    child = next(child for child in page.frames if child.parent_frame)
    assert child.url == frontend + "/"
    assert page.url == frontend + "/iframe"
    assert not child.evaluate("sessionStorage.getItem('rxe_auth_pending_event')")
