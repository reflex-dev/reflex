"""What a page does with its websocket between beforeunload and the next page."""

from collections.abc import Callable, Generator

import pytest
from playwright.sync_api import Locator, Page, Route, WebSocket, expect

from reflex.testing import AppHarness

ELSEWHERE = "https://example.com/"


def LeavingPageApp():
    """An app whose page leaves for another site and counts backend events."""
    import reflex as rx

    class CountState(rx.State):
        count: int = 0
        uploads: int = 0

        @rx.event
        def increment(self):
            """Count each delivered click."""
            self.count += 1

        @rx.event
        def leave(self):
            """Navigate to another site.

            Returns:
                The redirect.
            """
            return rx.redirect("https://example.com/")

        @rx.event
        def upload(self, files: list[rx.UploadFile]):
            """Count the uploaded files."""
            self.uploads += len(files)

    def index():
        return rx.vstack(
            rx.el.a("Link", href="https://example.com/"),
            rx.button("Leave", on_click=CountState.leave),
            rx.button("Count", on_click=CountState.increment),
            rx.text(CountState.count, id="count"),
            rx.text(CountState.uploads, id="uploads"),
            rx.upload(
                rx.text("Drop files here"),
                id="files",
                on_drop=CountState.upload(rx.upload_files(upload_id="files")),
            ),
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


def open_connected(app: AppHarness, page: Page) -> list[str | bytes]:
    """Open the page and deliver one click over its websocket.

    Returns:
        The CONNECT packets that later websockets send.
    """
    assert app.frontend_url is not None
    page.goto(app.frontend_url)
    page.get_by_role("button", name="Count").click()
    expect(page.locator("#count")).to_have_text("1")
    connects: list[str | bytes] = []

    def record_connect(frame: str | bytes) -> None:
        if str(frame).startswith("40/_event,"):
            connects.append(frame)

    page.on("websocket", lambda socket: record_frames(socket, record_connect))
    return connects


def record_frames(socket: WebSocket, record: Callable[[str | bytes], None]) -> None:
    """Pass each frame a websocket sends to a function."""
    socket.on("framesent", record)


def center(control: Locator) -> tuple[float, float]:
    """Find where to click a control.

    Returns:
        The position of its center.
    """
    box = control.bounding_box()
    assert box is not None
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def click(page: Page, control: Locator, count: int = 1) -> None:
    """Click without waiting for a navigation, as slowly as a person does."""
    page.mouse.click(*center(control), click_count=count, delay=100)


def hold_enter(page: Page) -> None:
    """Hold Enter on the focused control until the key repeats."""
    for _ in range(5):
        page.keyboard.down("Enter")
        page.wait_for_timeout(30)
    page.keyboard.up("Enter")


def leave_button(page: Page) -> Locator:
    """Find the button whose handler redirects.

    Returns:
        The button.
    """
    return page.get_by_role("button", name="Leave")


def double_click_link(page: Page) -> None:
    """Double-click a link."""
    click(page, page.get_by_role("link", name="Link"), count=2)


def hold_enter_on_link(page: Page) -> None:
    """Hold Enter on a link."""
    page.get_by_role("link", name="Link").focus()
    hold_enter(page)


def click_leave_twice(page: Page) -> None:
    """Click the button that navigates, and again once it is navigating."""
    # Locators wait for the navigation, so find the button before it starts.
    position = center(leave_button(page))
    with page.expect_request(ELSEWHERE):
        page.mouse.click(*position)
    page.wait_for_timeout(700)
    page.mouse.click(*position, delay=100)


def leave_then(use_page: Callable[[Page], None]) -> Callable[[Page], None]:
    """Use the page once its button navigates.

    Returns:
        A function that does both.
    """

    def leave(page: Page) -> None:
        with page.expect_request(ELSEWHERE):
            click(page, leave_button(page))
        page.wait_for_timeout(700)
        use_page(page)

    return leave


@pytest.mark.parametrize(
    "leave",
    [
        pytest.param(double_click_link, id="double-click on a link"),
        pytest.param(hold_enter_on_link, id="held enter on a link"),
        pytest.param(click_leave_twice, id="second click"),
        pytest.param(leave_then(lambda page: page.keyboard.press("Enter")), id="enter"),
        pytest.param(leave_then(hold_enter), id="held enter"),
        pytest.param(leave_then(lambda page: page.keyboard.press("Shift")), id="shift"),
        pytest.param(leave_then(lambda page: page.keyboard.press("a")), id="letter"),
    ],
)
def test_input_while_leaving_does_not_reconnect(
    leaving_page_app: AppHarness, page: Page, leave: Callable[[Page], None]
):
    """Input during a slow navigation does not hydrate the page it leaves."""
    pending: list[Route] = []
    page.route(ELSEWHERE, lambda route: pending.append(route))
    connects = open_connected(leaving_page_app, page)
    leave(page)
    page.wait_for_timeout(1000)
    assert pending
    assert connects == []

    pending[-1].fulfill(body="elsewhere", content_type="text/html")
    page.wait_for_url(ELSEWHERE)
    assert connects == []


def answer_no_content(page: Page) -> list[Route]:
    """Answer the navigation with a 204, which keeps the page.

    Returns:
        The navigations answered so far.
    """
    answered: list[Route] = []

    def answer(route: Route) -> None:
        answered.append(route)
        route.fulfill(status=204)

    page.route(ELSEWHERE, answer)
    return answered


def click_counter(page: Page) -> None:
    """Click the counter."""
    click(page, page.get_by_role("button", name="Count"))


def press_enter_on_counter(page: Page) -> None:
    """Activate the counter with the keyboard."""
    page.get_by_role("button", name="Count").focus()
    page.keyboard.press("Enter")


# Assistive technologies can click without a press before it.
HIDE_PRESSES = """
for (const type of ["pointerdown", "pointerup", "mousedown", "mouseup"]) {
  addEventListener(type, (event) => event.stopImmediatePropagation(), true);
}
"""


@pytest.mark.parametrize(
    ("init_script", "use_counter"),
    [
        pytest.param("", click_counter, id="click"),
        pytest.param("", press_enter_on_counter, id="enter"),
        pytest.param(HIDE_PRESSES, click_counter, id="click without a press"),
    ],
)
def test_other_control_after_no_content_is_delivered_at_once(
    leaving_page_app: AppHarness,
    page: Page,
    init_script: str,
    use_counter: Callable[[Page], None],
):
    """A page that a 204 kept reconnects for an event of another control."""
    page.add_init_script(init_script)
    answered = answer_no_content(page)
    open_connected(leaving_page_app, page)
    click(page, leave_button(page))
    page.wait_for_timeout(1000)
    assert len(answered) == 1
    count = page.locator("#count")
    for expected in ("2", "3"):
        use_counter(page)
        # Well before the hold ends by itself.
        expect(count).to_have_text(expected, timeout=5000)


def test_same_control_after_no_content_is_delivered_once_the_hold_ends(
    leaving_page_app: AppHarness, page: Page
):
    """The button that navigated waits after a 204, and then runs once."""
    answered = answer_no_content(page)
    connects = open_connected(leaving_page_app, page)
    leave = center(leave_button(page))
    page.mouse.click(*leave)
    page.wait_for_timeout(1000)
    # Its handler navigates again, which shows that it ran.
    with page.expect_request(ELSEWHERE, timeout=15000):
        page.mouse.click(*leave)
        page.wait_for_timeout(3000)
        assert connects == []
        assert len(answered) == 1
    page.wait_for_timeout(1000)
    assert len(answered) == 2


def drop_file(page: Page) -> None:
    """Drop a file on the upload."""
    x, y = center(page.locator("#files"))
    browser = page.context.new_cdp_session(page)
    for step in ("dragEnter", "dragOver", "drop"):
        browser.send(
            "Input.dispatchDragEvent",
            {
                "type": step,
                "x": x,
                "y": y,
                "data": {"items": [], "files": [__file__], "dragOperationsMask": 1},
            },
        )


def script_click(page: Page) -> None:
    """Click the counter from a script, which is not input of the user."""
    page.get_by_role("button", name="Count").evaluate("button => button.click()")


@pytest.mark.parametrize(
    ("use_page", "counter", "before", "after"),
    [
        pytest.param(drop_file, "#uploads", "0", "1", id="dropped file"),
        pytest.param(script_click, "#count", "1", "2", id="script"),
    ],
)
def test_other_events_after_no_content_are_delivered_once_the_hold_ends(
    leaving_page_app: AppHarness,
    page: Page,
    use_page: Callable[[Page], None],
    counter: str,
    before: str,
    after: str,
):
    """An event that does not show the page stayed waits, and then runs once."""
    answered = answer_no_content(page)
    connects = open_connected(leaving_page_app, page)
    click(page, leave_button(page))
    page.wait_for_timeout(1000)
    use_page(page)
    page.wait_for_timeout(3000)
    assert connects == []
    expect(page.locator(counter)).to_have_text(before)

    expect(page.locator(counter)).to_have_text(after, timeout=10000)
    page.wait_for_timeout(1000)
    expect(page.locator(counter)).to_have_text(after)
    assert len(answered) == 1
