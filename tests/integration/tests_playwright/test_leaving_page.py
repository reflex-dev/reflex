"""What a page does with its websocket between beforeunload and the next page."""

from collections.abc import Callable, Generator

import pytest
from playwright.sync_api import Page, Route, WebSocket, expect

from reflex.testing import AppHarness

ELSEWHERE = "https://example.com/"


def LeavingPageApp():
    """An app whose page links to another site and counts clicks."""
    import reflex as rx

    class CountState(rx.State):
        count: int = 0

        @rx.event
        def increment(self):
            """Count each delivered click."""
            self.count += 1

    def index():
        return rx.vstack(
            rx.el.a("Leave", href="https://example.com/"),
            rx.button("Count", on_click=CountState.increment),
            rx.text(CountState.count, id="count"),
        )

    app = rx.App()
    app.add_page(index)


@pytest.fixture(scope="module")
def leaving_page_app(
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[AppHarness, None, None]:
    """Run the app in dev and prod.

    Yields:
        The running harness.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("leaving_page"), app_source=LeavingPageApp
    ) as harness:
        yield harness


def open_connected(app: AppHarness, page: Page) -> None:
    """Open the page and deliver one click over its websocket."""
    assert app.frontend_url is not None
    page.goto(app.frontend_url)
    page.get_by_role("button", name="Count").click()
    expect(page.locator("#count")).to_have_text("1")


def double_click(page: Page) -> None:
    """Double-click the link as slowly as a person does."""
    box = page.get_by_role("link", name="Leave").bounding_box()
    assert box is not None
    page.mouse.click(
        box["x"] + box["width"] / 2,
        box["y"] + box["height"] / 2,
        click_count=2,
        delay=100,
    )


def hold_enter(page: Page) -> None:
    """Hold Enter on the link until the key repeats."""
    page.get_by_role("link", name="Leave").focus()
    for _ in range(5):
        page.keyboard.down("Enter")
        page.wait_for_timeout(30)
    page.keyboard.up("Enter")


@pytest.mark.parametrize("follow_link", [double_click, hold_enter])
def test_input_that_leaves_does_not_reconnect(
    leaving_page_app: AppHarness, page: Page, follow_link: Callable[[Page], None]
):
    """The rest of a double-click or a held key does not hydrate the page it leaves."""
    pending: list[Route] = []
    page.route(ELSEWHERE, lambda route: pending.append(route))
    open_connected(leaving_page_app, page)
    connects: list[str | bytes] = []

    def record_connect(frame: str | bytes) -> None:
        if str(frame).startswith("40/_event,"):
            connects.append(frame)

    def record_connects(socket: WebSocket) -> None:
        socket.on("framesent", record_connect)

    page.on("websocket", record_connects)
    follow_link(page)
    page.wait_for_timeout(1000)
    assert pending
    assert connects == []

    pending[-1].fulfill(body="elsewhere", content_type="text/html")
    page.wait_for_url(ELSEWHERE)
    assert connects == []


def test_click_after_no_content_response_is_delivered(
    leaving_page_app: AppHarness, page: Page
):
    """A page that a 204 response kept reconnects for the next click."""
    page.route(ELSEWHERE, lambda route: route.fulfill(status=204))
    open_connected(leaving_page_app, page)
    count = page.get_by_role("button", name="Count").bounding_box()
    assert count is not None
    with page.expect_response(ELSEWHERE):
        page.get_by_role("link", name="Leave").click(no_wait_after=True)
    # A locator's click could wait for the navigation that never commits.
    page.mouse.click(count["x"] + count["width"] / 2, count["y"] + count["height"] / 2)
    # Well before the hold ends by itself.
    expect(page.locator("#count")).to_have_text("2", timeout=5000)
