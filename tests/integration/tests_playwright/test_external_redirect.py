"""What a page does with its websocket while a redirect leaves for another site."""

from collections.abc import Callable, Generator

import pytest
from playwright.sync_api import Locator, Page, Route, expect

from reflex.testing import AppHarness

PROVIDER = "https://example.com"


def LogoutApp():
    """An app that signs in and out at an identity provider on another site."""
    import asyncio

    import reflex as rx

    class AuthState(rx.State):
        token: str = rx.LocalStorage("")

        @rx.event
        def login(self):
            """Store a token."""
            self.token = "signed in"

        @rx.event
        def require_login(self):
            """Send a visitor without a token to the login.

            Returns:
                The redirect, if there is no token.
            """
            return None if self.token else rx.redirect("https://example.com/authorize")

        @rx.event
        async def logout(self):
            """Forget the token and end the session at the provider.

            Yields:
                The events that do both.
            """
            # Leaves time to use the page before the redirect.
            await asyncio.sleep(0.5)
            yield rx.clear_local_storage()
            self.reset()
            yield rx.redirect("https://example.com/end-session")

        @rx.event
        def download(self):
            """Start a download.

            Returns:
                The redirect.
            """
            return rx.redirect("https://example.com/download")

    def index():
        return rx.vstack(
            rx.button("Log in", on_click=AuthState.login),
            rx.button("Download", on_click=AuthState.download),
            rx.text(AuthState.token, id="token"),
        )

    def private():
        return rx.vstack(
            rx.button("Log out", on_click=AuthState.logout),
            rx.el.a("Top", href="#top", id="top-link"),
            rx.text(AuthState.token, id="token"),
        )

    app = rx.App()
    app.add_page(index)
    app.add_page(private, route="/private", on_load=AuthState.require_login)


@pytest.fixture(scope="module")
def logout_app(
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[AppHarness, None, None]:
    """Run the app in dev and prod.

    Yields:
        The running harness.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("external_redirect"), app_source=LogoutApp
    ) as harness:
        yield harness


def open_private_page(app: AppHarness, page: Page) -> None:
    """Log in and open the page that needs it."""
    assert app.frontend_url is not None
    page.goto(app.frontend_url)
    page.get_by_role("button", name="Log in").click()
    expect(page.locator("#token")).to_have_text("signed in")
    page.goto(app.frontend_url.rstrip("/") + "/private")
    expect(page.locator("#token")).to_have_text("signed in")


def button_center(page: Page, name: str) -> tuple[float, float]:
    """Find a button.

    Returns:
        The position of its center.
    """
    return center(page.get_by_role("button", name=name))


def center(control: Locator) -> tuple[float, float]:
    """Find where to click a control, since locators wait for a navigation.

    Returns:
        The position of its center.
    """
    box = control.bounding_box()
    assert box is not None
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


# iOS Safari never fires beforeunload.
NO_BEFOREUNLOAD = """
addEventListener("beforeunload", (event) => event.stopImmediatePropagation(), true);
"""


@pytest.mark.parametrize(
    "init_script",
    [
        pytest.param("", id="beforeunload"),
        pytest.param(NO_BEFOREUNLOAD, id="no beforeunload"),
    ],
)
@pytest.mark.parametrize(
    "use_page",
    [
        pytest.param(lambda page, logout: page.mouse.click(*logout), id="second click"),
        pytest.param(lambda page, _: page.keyboard.press("Enter"), id="enter"),
        pytest.param(lambda page, _: page.keyboard.press("Shift"), id="shift"),
        pytest.param(lambda page, _: page.keyboard.press("a"), id="letter"),
    ],
)
def test_input_during_a_slow_logout_does_not_replace_it(
    logout_app: AppHarness,
    page: Page,
    init_script: str,
    use_page: Callable[[Page, tuple[float, float]], None],
):
    """A logout reaches the provider although the user clicks or types meanwhile."""
    page.add_init_script(init_script)
    pending: list[Route] = []
    page.route(f"{PROVIDER}/**", lambda route: pending.append(route))
    open_private_page(logout_app, page)
    logout = button_center(page, "Log out")

    with page.expect_request(f"{PROVIDER}/end-session"):
        page.mouse.click(*logout)
    page.wait_for_timeout(700)
    use_page(page, logout)
    page.wait_for_timeout(1500)
    # A reconnect runs require_login, whose redirect would replace the logout.
    assert [route.request.url for route in pending] == [f"{PROVIDER}/end-session"]

    pending[0].fulfill(body="signed out", content_type="text/html")
    page.wait_for_url(f"{PROVIDER}/end-session")


@pytest.mark.parametrize(
    "find_elsewhere",
    [
        pytest.param(lambda page: (600, 500), id="empty space"),
        pytest.param(lambda page: center(page.locator("#top-link")), id="link"),
    ],
)
def test_click_elsewhere_before_the_redirect_is_not_what_navigated(
    logout_app: AppHarness,
    page: Page,
    find_elsewhere: Callable[[Page], tuple[float, float]],
):
    """The logout button is what navigated, although the page was clicked since."""
    pending: list[Route] = []
    page.route(f"{PROVIDER}/**", lambda route: pending.append(route))
    open_private_page(logout_app, page)
    logout = button_center(page, "Log out")
    elsewhere = find_elsewhere(page)

    with page.expect_request(f"{PROVIDER}/end-session"):
        page.mouse.click(*logout)
        page.mouse.click(*elsewhere)
    page.wait_for_timeout(700)
    page.mouse.click(*logout)
    page.wait_for_timeout(1500)
    assert [route.request.url for route in pending] == [f"{PROVIDER}/end-session"]


def test_same_button_after_no_content_is_delivered_once_the_hold_ends(
    logout_app: AppHarness, page: Page
):
    """The button that redirected waits after a 204, and then runs once."""
    assert logout_app.frontend_url is not None
    answered: list[Route] = []

    def answer(route: Route) -> None:
        answered.append(route)
        route.fulfill(status=204)

    page.route(f"{PROVIDER}/**", answer)
    page.goto(logout_app.frontend_url)
    download = button_center(page, "Download")
    with page.expect_request(f"{PROVIDER}/download"):
        page.mouse.click(*download)
    page.wait_for_timeout(1000)
    with page.expect_request(f"{PROVIDER}/download", timeout=15000):
        page.mouse.click(*download)
        page.wait_for_timeout(3000)
        assert len(answered) == 1
    page.wait_for_timeout(1000)
    assert len(answered) == 2
