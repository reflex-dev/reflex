"""Integration tests for runtime SSR (server-side rendering).

Spins up a blog app with ``runtime_ssr=True`` via ``AppHarnessSSR``, then
verifies:
  - Bots receive fully rendered HTML with blog data, the home page included.
  - Normal users receive one SPA shell for every URL, without any page's content.
  - Both hold below a frontend_path prefix.
  - A real browser hydrates every kind of URL without an error and can navigate.
  - The ``/_ssr_data`` backend endpoint returns serialized state.
  - ``reflex run --env prod`` serves all of this, and stops the server it starts.
"""

from __future__ import annotations

import inspect
import os
import re
import signal
import socket
import subprocess
import sys
import textwrap
import time
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from playwright.sync_api import Browser, Page, expect

import reflex as rx
from reflex.testing import AppHarnessSSR
from reflex.utils.js_runtimes import get_js_runtime
from reflex.utils.prerequisites import get_web_dir

# The harness sets variables in this process that are not for a separate run.
CLEAN_ENV = {
    name: value
    for name, value in os.environ.items()
    if name != rx.constants.APP_HARNESS_FLAG
}


def SSRBlogApp():
    """A blog app with dynamic routes for SSR testing."""
    import reflex as rx

    POSTS = {
        "hello-world": {
            "title": "Hello World",
            "content": "First post content for SSR testing.",
            "author": "Test Author",
        },
        "second-post": {
            "title": "Second Post",
            "content": "Another post for navigation tests.",
            "author": "Test Author",
        },
    }

    class BlogState(rx.State):
        title: rx.Field[str] = rx.field("")
        content: rx.Field[str] = rx.field("")
        author: rx.Field[str] = rx.field("")
        not_found: rx.Field[bool] = rx.field(False)

        @rx.event
        def on_load_post(self):
            slug: str = self.slug  # pyright: ignore[reportAttributeAccessIssue]
            post = POSTS.get(slug)
            if post:
                self.title = post["title"]
                self.content = post["content"]
                self.author = post["author"]
                self.not_found = False
            else:
                self.title = "Not Found"
                self.content = f"No post with slug '{slug}'"
                self.author = ""
                self.not_found = True

    class IndexState(rx.State):
        post_count: rx.Field[int] = rx.field(0)

        @rx.event
        def on_load_index(self):
            self.post_count = len(POSTS)

    def index() -> rx.Component:
        return rx.container(
            rx.heading("SSR Blog", size="8", data_testid="index-heading"),
            rx.text(IndexState.post_count, data_testid="post-count"),
            rx.vstack(
                rx.link(
                    "Hello World",
                    href="/blog/hello-world",
                    data_testid="link-hello-world",
                ),
                rx.link(
                    "Second Post",
                    href="/blog/second-post",
                    data_testid="link-second-post",
                ),
                spacing="3",
            ),
        )

    @rx.page(route="/about")
    def about() -> rx.Component:
        return rx.heading("About this blog", data_testid="about-heading")

    @rx.page(
        route="/blog/[slug]",
        title="Blog Post",
        on_load=BlogState.on_load_post,
    )
    def blog_post() -> rx.Component:
        return rx.container(
            rx.link("Back", href="/", data_testid="back-link"),
            rx.cond(
                BlogState.not_found,
                rx.text("Post Not Found", data_testid="not-found"),
                rx.vstack(
                    rx.heading(BlogState.title, size="7", data_testid="post-title"),
                    rx.text(BlogState.author, data_testid="post-author"),
                    rx.text(BlogState.content, data_testid="post-content"),
                    spacing="4",
                ),
            ),
        )

    app = rx.App()
    app.add_page(index, on_load=IndexState.on_load_index)


GOOGLEBOT_UA = (
    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
)

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any]) -> dict[str, Any]:
    """Open pages as a normal user: headless Chromium names itself like a bot.

    Args:
        browser_context_args: The browser context arguments from pytest-playwright.

    Returns:
        The arguments with a normal user's user agent.
    """
    return {**browser_context_args, "user_agent": CHROME_UA}


@pytest.fixture(scope="module", params=["", "/app"], ids=["no-prefix", "prefix"])
def frontend_path(request: pytest.FixtureRequest) -> str:
    """Run every test with and without a frontend_path.

    Args:
        request: pytest fixture for accessing the current parameter.

    Returns:
        The frontend_path value for this test instance.
    """
    return request.param


@pytest.fixture(scope="module")
def ssr_blog_app(
    tmp_path_factory: pytest.TempPathFactory, frontend_path: str
) -> Generator[AppHarnessSSR, None, None]:
    """Create and start the SSR blog app.

    Args:
        tmp_path_factory: pytest fixture for creating temporary directories.
        frontend_path: The frontend_path the app is served below.

    Yields:
        AppHarnessSSR: A running harness for the SSR blog app.
    """
    with pytest.MonkeyPatch.context() as mp:
        if frontend_path:
            mp.setenv("REFLEX_FRONTEND_PATH", frontend_path)
        else:
            mp.delenv("REFLEX_FRONTEND_PATH", raising=False)
        with AppHarnessSSR.create(
            root=tmp_path_factory.mktemp("ssr_blog"),
            app_source=SSRBlogApp,
        ) as harness:
            assert harness.app_instance is not None, "app is not running"
            yield harness


@pytest.fixture
def pages_url(ssr_blog_app: AppHarnessSSR, frontend_path: str) -> str:
    """The URL the app's pages are served below.

    Args:
        ssr_blog_app: The running SSR blog app harness.
        frontend_path: The frontend_path the app is served below.

    Returns:
        The frontend URL followed by the frontend_path.
    """
    assert ssr_blog_app.frontend_url is not None
    return ssr_blog_app.frontend_url + frontend_path


@pytest.fixture
def server_html(browser: Browser) -> Generator[Callable[[str, str], Page], None, None]:
    """Open pages with scripts disabled, so they show the HTML the server sent.

    Args:
        browser: The Playwright browser.

    Yields:
        A function opening a URL with the given user agent.
    """
    contexts = []

    def open_page(url: str, user_agent: str) -> Page:
        context = browser.new_context(user_agent=user_agent, java_script_enabled=False)
        contexts.append(context)
        page = context.new_page()
        page.goto(url)
        return page

    yield open_page
    for context in contexts:
        context.close()


def test_bot_gets_ssr_html(pages_url: str, server_html: Callable[[str, str], Page]):
    """Bots (Googlebot) should receive fully rendered HTML with blog data.

    Args:
        pages_url: The URL the app's pages are served below.
        server_html: Opens a page showing the HTML the server sent.
    """
    page = server_html(f"{pages_url}/blog/hello-world", GOOGLEBOT_UA)

    expect(page.get_by_test_id("post-title")).to_have_text("Hello World")
    expect(page.get_by_test_id("post-content")).to_have_text(
        "First post content for SSR testing."
    )
    expect(page.get_by_test_id("post-author")).to_have_text("Test Author")


def test_bot_gets_ssr_home_page(
    pages_url: str, server_html: Callable[[str, str], Page]
):
    """The home page is server-rendered for bots too, not served as the shell.

    Args:
        pages_url: The URL the app's pages are served below.
        server_html: Opens a page showing the HTML the server sent.
    """
    page = server_html(f"{pages_url}/", GOOGLEBOT_UA)

    expect(page.get_by_test_id("post-count")).to_have_text("2")


# A URL of every kind, with the test id and text of the page it shows.
DIRECT_VISITS = [
    pytest.param("/", "index-heading", "SSR Blog", id="home"),
    pytest.param("/about", "about-heading", "About this blog", id="static"),
    pytest.param("/blog/hello-world", "post-title", "Hello World", id="dynamic"),
    pytest.param("/no/such/page", None, "404: Page not found", id="unknown"),
]


def test_normal_user_gets_neutral_shell(pages_url: str):
    """Every URL serves normal users the same shell, with no page's content.

    Args:
        pages_url: The URL the app's pages are served below.
    """
    shells = {
        httpx.get(
            f"{pages_url}{path}", headers={"User-Agent": CHROME_UA, "Accept": accept}
        ).text
        for path in ("/", "/about", "/blog/hello-world", "/no/such/page")
        for accept in ("text/html", "text/html,application/xhtml+xml,*/*;q=0.8")
    }

    assert len(shells) == 1
    assert re.findall(r'data-testid="[^"]*"|<title>.*?</title>', shells.pop()) == []


@pytest.mark.parametrize(("path", "test_id", "text"), DIRECT_VISITS)
def test_direct_visit_hydrates_the_requested_page(
    pages_url: str, page: Page, path: str, test_id: str | None, text: str
):
    """A direct visit hydrates the shell without an error and shows its own page.

    The live session loads the page, so the visit never runs the SSR loader.

    Args:
        pages_url: The URL the app's pages are served below.
        page: A Playwright page.
        path: The page's path.
        test_id: The test id of the element showing the text, if it has one.
        text: The text only this page shows.
    """
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console",
        lambda message: (
            errors.append(message.text) if message.type == "error" else None
        ),
    )
    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url))

    page.goto(f"{pages_url}{path}")

    content = page.get_by_test_id(test_id) if test_id else page.get_by_text(text)
    expect(content).to_have_text(text, timeout=15000)
    if test_id == "post-title":
        expect(page.get_by_test_id("post-content")).to_have_text(
            "First post content for SSR testing."
        )
        expect(page.get_by_test_id("post-author")).to_have_text("Test Author")
    if test_id == "index-heading":
        expect(page.get_by_test_id("post-count")).to_have_text("2")
    assert errors == []
    assert [url for url in requests if urlsplit(url).path.endswith(".data")] == []


def test_client_navigation(pages_url: str, page: Page):
    """Clicking a link on the index should navigate to the blog post via SPA.

    Args:
        pages_url: The URL the app's pages are served below.
        page: A Playwright page.
    """
    page.goto(f"{pages_url}/")

    heading = page.get_by_test_id("index-heading")
    expect(heading).to_be_visible(timeout=15000)
    expect(heading).to_have_text("SSR Blog")

    # Click the link to navigate to a blog post.
    link = page.get_by_test_id("link-hello-world")
    expect(link).to_be_visible()
    link.click()

    # Wait for the blog post content to appear.
    title = page.get_by_test_id("post-title")
    expect(title).to_be_visible(timeout=15000)
    expect(title).to_have_text("Hello World")


def test_navigate_between_posts(pages_url: str, page: Page):
    """Navigate from Post A -> home -> Post B to verify multi-step navigation.

    Client-side navigations leave the SSR loader alone: the live session runs
    the page's on_load handlers, so a loader run would repeat them.

    Args:
        pages_url: The URL the app's pages are served below.
        page: A Playwright page.
    """
    # Start at the first post.
    page.goto(f"{pages_url}/blog/hello-world")
    title = page.get_by_test_id("post-title")
    expect(title).to_be_visible(timeout=15000)
    expect(title).to_have_text("Hello World")

    requests: list[str] = []
    page.on("request", lambda request: requests.append(request.url))

    # Go back to index.
    back = page.get_by_test_id("back-link")
    back.click()
    heading = page.get_by_test_id("index-heading")
    expect(heading).to_be_visible(timeout=15000)

    # Navigate to the second post.
    link = page.get_by_test_id("link-second-post")
    expect(link).to_be_visible()
    link.click()

    title2 = page.get_by_test_id("post-title")
    expect(title2).to_be_visible(timeout=15000)
    expect(title2).to_have_text("Second Post")

    content2 = page.get_by_test_id("post-content")
    expect(content2).to_have_text("Another post for navigation tests.")
    assert [url for url in requests if urlsplit(url).path.endswith(".data")] == []


def test_ssr_data_endpoint(ssr_blog_app: AppHarnessSSR, frontend_path: str):
    """The /_ssr_data backend endpoint should return serialized state.

    Args:
        ssr_blog_app: The running SSR blog app harness.
        frontend_path: The frontend_path the app is served below.
    """
    api_url = rx.config.get_config().api_url
    assert api_url is not None

    resp = httpx.post(
        f"{api_url}/{rx.constants.Endpoint.SSR_DATA.value}",
        json={"path": f"{frontend_path}/blog/hello-world", "headers": {}},
    )
    assert resp.status_code == 200

    state = resp.json()["state"]
    assert state[ssr_blog_app.get_full_state_name(["_blog_state"])] == {
        "title_rx_state_": "Hello World",
        "content_rx_state_": "First post content for SSR testing.",
        "author_rx_state_": "Test Author",
        "not_found_rx_state_": False,
    }


def test_not_found_post(pages_url: str, page: Page):
    """Navigating to a non-existent slug should show the "Post Not Found" text.

    Args:
        pages_url: The URL the app's pages are served below.
        page: A Playwright page.
    """
    page.goto(f"{pages_url}/blog/does-not-exist")

    not_found = page.get_by_test_id("not-found")
    expect(not_found).to_be_visible(timeout=15000)
    expect(not_found).to_have_text("Post Not Found")


def _free_ports() -> tuple[int, int]:
    """Pick two free TCP ports.

    Returns:
        Two different ports that were free when checked.
    """
    with socket.socket() as first, socket.socket() as second:
        first.bind(("127.0.0.1", 0))
        second.bind(("127.0.0.1", 0))
        return first.getsockname()[1], second.getsockname()[1]


def _is_listening(port: int) -> bool:
    """Check whether a server accepts connections on a local port.

    Args:
        port: The port to connect to.

    Returns:
        Whether the connection succeeded.
    """
    with socket.socket() as sock:
        return sock.connect_ex(("127.0.0.1", port)) == 0


def _wait_until(condition: Callable[[], bool], timeout: float) -> bool:
    """Wait for a condition.

    Args:
        condition: The condition to check.
        timeout: The seconds to wait at most.

    Returns:
        Whether the condition became true in time.
    """
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_prod_run_serves_ssr(
    tmp_path: Path, page: Page, server_html: Callable[[str, str], Page]
):
    """``reflex run --env prod`` renders for bots, connects browsers and stops cleanly.

    Args:
        tmp_path: The directory the app is created in.
        page: A Playwright page.
        server_html: Opens a page showing the HTML the server sent.
    """
    (tmp_path / "rxconfig.py").write_text(
        "import reflex as rx\n\n"
        "config = rx.Config(\n"
        '    app_name="ssr_prod", runtime_ssr=True, frontend_path="/docs"\n'
        ")\n"
    )
    package = tmp_path / "ssr_prod"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "ssr_prod.py").write_text(
        textwrap.dedent(inspect.getsource(SSRBlogApp).partition(":\n")[2])
    )
    frontend_port, backend_port = _free_ports()
    log = tmp_path / "run.log"
    with log.open("wb") as output:
        run = subprocess.Popen(
            [
                *(sys.executable, "-m", "reflex", "run", "--env", "prod"),
                *("--frontend-port", str(frontend_port)),
                *("--backend-port", str(backend_port)),
                *("--backend-host", "127.0.0.1"),
            ],
            cwd=tmp_path,
            env={**CLEAN_ENV, "REFLEX_TELEMETRY_ENABLED": "false"},
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        _wait_until(
            lambda: run.poll() is not None or _is_listening(backend_port), timeout=600
        )
        assert run.poll() is None, log.read_text()
        assert _is_listening(backend_port), log.read_text()

        for host in ("127.0.0.1", "localhost"):
            url = f"http://{host}:{frontend_port}/docs/blog/hello-world"
            crawled = server_html(url, GOOGLEBOT_UA)
            expect(crawled.get_by_test_id("post-title")).to_have_text("Hello World")

            shell = server_html(url, CHROME_UA)
            expect(shell.get_by_test_id("post-title")).to_have_count(0)
            page.goto(url)
            expect(page.get_by_test_id("post-title")).to_have_text(
                "Hello World", timeout=15000
            )

        os.killpg(run.pid, signal.SIGINT)
        assert run.wait(timeout=30) == 0, log.read_text()
        assert not _is_listening(frontend_port)
        assert not _is_listening(backend_port)
    finally:
        if run.poll() is None:
            os.killpg(run.pid, signal.SIGKILL)
            run.wait()


_KILLED_RUN = """
import os, subprocess, sys, time

env = {**os.environ, "PORT": "0", "REFLEX_PARENT_PID": str(os.getpid())}
server = subprocess.Popen(
    [sys.argv[1], "ssr-serve.js"], env=env, stdout=subprocess.PIPE, text=True
)
print(server.stdout.readline().rpartition(":")[2], end="", flush=True)
time.sleep(600)
"""


def test_ssr_server_ends_with_a_killed_run(ssr_blog_app: AppHarnessSSR):
    """The server does not outlive a run that had no chance to stop it.

    Args:
        ssr_blog_app: The running SSR blog app harness.
    """
    run = subprocess.Popen(
        [sys.executable, "-c", _KILLED_RUN, get_js_runtime()],
        cwd=ssr_blog_app.app_path / get_web_dir(),
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert run.stdout is not None
        port = int(run.stdout.readline())
        # Longer than the server takes to check on the run.
        time.sleep(2)
        assert _is_listening(port)
    finally:
        run.kill()
        run.wait()

    assert _wait_until(lambda: not _is_listening(port), timeout=10)
