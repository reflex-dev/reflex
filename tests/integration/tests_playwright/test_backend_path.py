"""Integration tests for the backend_path config option.

Tests that backend endpoints mount at the configured prefix and that the
frontend baked with ``backend_path`` can still reach the backend for state
events, uploads, and health checks. Covers the no-prefix baseline and the
prefixed case for both dev and prod modes via ``app_harness_env``.
"""

from __future__ import annotations

import json
import secrets
import time
import uuid
from collections.abc import Generator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import httpx2
import pytest
from playwright.sync_api import Browser, Locator, Page, Route, expect
from reflex_base.config import get_config

from reflex.testing import AppHarness, AppHarnessProd
from reflex.utils.token_manager import TokenManager
from tests.integration.utils import assert_loopback_session_cookies


def BackendPathApp():
    """App exercising state events and uploads under backend_path."""
    from dataclasses import MISSING

    from reflex_base.session import SessionToken

    import reflex as rx

    class BPState(rx.State):
        counter: int = 0
        mounts: int = 0
        uploaded: str = ""
        target: str = ""
        poke_result: str = ""

        @rx.event
        async def upload(self, files: list[rx.UploadFile]):
            """Read the uploaded contents into this session's state.

            Args:
                files: The uploaded files.
            """
            self.uploaded = (await files[0].read()).decode()

        @rx.event
        def bump(self):
            self.counter += 1

        @rx.event
        def mark_mounted(self):
            """Record a mount in this tab's state."""
            self.mounts += 1

        @rx.event
        def set_target(self, value: str):
            """Set the client token that the poke buttons target.

            Args:
                value: The client token.
            """
            self.target = value

        @rx.event(background=True)
        async def poke(self, system: bool):
            """Set the counter of the target client token to 99.

            Args:
                system: Whether to act as trusted server code instead of with
                    this tab's session.
            """
            async with self:
                target = self.target
            try:
                async with app.modify_state(
                    rx.BaseStateToken(ident=target, cls=BPState),
                    # Without an argument, the event's own session applies.
                    session_token=SessionToken.SYSTEM if system else MISSING,
                ) as root:
                    (await root.get_state(BPState)).counter = 99
            except Exception as error:
                result = f"{type(error).__name__}: {error}"
            else:
                result = "ok"
            async with self:
                self.poke_result = result

    upload_dir = rx.get_upload_dir()
    upload_dir.mkdir(parents=True, exist_ok=True)
    (upload_dir / "hello.txt").write_text("hello from backend_path")

    @rx.page("/")
    def index():
        return rx.box(
            rx.text(BPState.counter, id="counter"),
            rx.text(BPState.mounts, id="mounts"),
            rx.input(
                value=BPState.router.session.client_token,
                read_only=True,
                id="token",
            ),
            rx.button("bump", on_click=BPState.bump, id="bump-btn"),
            rx.upload(id="files"),
            rx.button(
                "upload",
                on_click=BPState.upload(rx.upload_files(upload_id="files")),  # pyright: ignore [reportArgumentType]
                id="upload-btn",
            ),
            rx.text(BPState.uploaded, id="uploaded"),
            rx.button("cancel", on_click=rx.cancel_upload("files"), id="cancel-btn"),
            rx.input(on_change=BPState.set_target, id="target"),
            rx.button("poke", on_click=BPState.poke(False), id="poke-btn"),
            rx.button(
                "poke as system", on_click=BPState.poke(True), id="poke-system-btn"
            ),
            rx.text(BPState.poke_result, id="poke-result"),
            rx.el.a(
                "download",
                href=rx.get_upload_url("hello.txt"),
                id="upload-link",
            ),
            on_mount=BPState.mark_mounted,
        )

    app = rx.App()


@pytest.fixture(
    scope="module",
    params=["", "/api", "/api/v1"],
    ids=["no-prefix", "single-level", "two-level"],
)
def backend_path(request: pytest.FixtureRequest) -> str:
    """Parametrise over no-prefix and various prefix depths.

    Args:
        request: pytest fixture for accessing the current parameter.

    Returns:
        The backend_path value for this test instance.
    """
    return request.param


@pytest.fixture(scope="module")
def backend_path_app(
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
    backend_path: str,
) -> Generator[AppHarness, None, None]:
    """Start the BackendPathApp in dev or prod mode, with or without backend_path.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.
        backend_path: The backend_path prefix for this parametrised instance.

    Yields:
        Running AppHarness instance.
    """
    suffix = backend_path.strip("/").replace("/", "_") or "root"
    name = f"backendpath_{suffix}_{app_harness_env.__name__.lower()}"

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("REFLEX_SESSION_TOKEN_MODE", "enforce")
        # Sessions survive a backend restart only with a configured key, as
        # in a deployment. A generated key lasts one `reflex run`.
        mp.setenv("REFLEX_SECRET_KEY", secrets.token_hex(32))
        mp.setenv("REFLEX_UPLOADED_FILES_DIR", str(tmp_path_factory.mktemp("uploads")))
        if backend_path:
            mp.setenv("REFLEX_BACKEND_PATH", backend_path)
        else:
            mp.delenv("REFLEX_BACKEND_PATH", raising=False)

        with app_harness_env.create(
            root=tmp_path_factory.mktemp(name),
            app_name=name,
            app_source=BackendPathApp,
        ) as harness:
            assert harness.app_instance is not None, "app is not running"
            yield harness


def test_ping_reachable_at_prefix(backend_path_app: AppHarness, backend_path: str):
    """``/ping`` is served under backend_path (and not at the root when a prefix is set)."""
    base = get_config().api_url.rstrip("/")
    prefix = f"/{backend_path.strip('/')}" if backend_path.strip("/") else ""

    resp = httpx2.get(f"{base}{prefix}/ping")
    assert resp.status_code == 200

    if prefix:
        stray = httpx2.get(f"{base}/ping")
        assert stray.status_code == 404


def test_state_event_roundtrip(backend_path_app: AppHarness, page: Page):
    """Clicking a button triggers a state event through the websocket at the prefixed path."""
    assert backend_path_app.frontend_url is not None
    page.goto(backend_path_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")

    expect(page.locator("#counter")).to_have_text("0")
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("1")
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("2")


def test_uploaded_file_download(
    backend_path_app: AppHarness, backend_path: str, page: Page
):
    """``get_upload_url`` emits a URL under backend_path and the file is served from it."""
    assert backend_path_app.frontend_url is not None
    page.goto(backend_path_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")

    href = page.locator("#upload-link").get_attribute("href")
    assert href is not None

    prefix = f"/{backend_path.strip('/')}" if backend_path.strip("/") else ""
    if prefix:
        assert prefix in href, f"upload URL {href} missing backend_path prefix {prefix}"

    resp = httpx2.get(href, follow_redirects=True)
    assert resp.status_code == 200
    assert resp.text == "hello from backend_path"


def test_session_exchange_does_not_block_hydration(
    backend_path_app: AppHarness, page: Page
):
    """State events run before the in-band credential exchange completes.

    Args:
        backend_path_app: The running app.
        page: The browser page.
    """
    assert backend_path_app.frontend_url is not None
    held: list[Route] = []
    page.route("**/_reflex/session", lambda route: held.append(route))
    page.goto(backend_path_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("1")
    assert held
    assert not any(
        "reflex_session_" in cookie.get("name", "") for cookie in page.context.cookies()
    )
    token = page.locator("#token").input_value()
    with page.expect_response(
        lambda response: response.url.endswith("/_reflex/session")
    ) as exchanged:
        for route in held:
            route.continue_()
    assert exchanged.value.status == 200
    assert backend_path_app.app_instance is not None
    assert_loopback_session_cookies(
        page, backend_path_app.app_instance._session_token_manager.cookie_name
    )
    page.unroute("**/_reflex/session")
    page.reload()
    expect(page.locator("#token")).to_have_value(token)
    expect(page.locator("#counter")).to_have_text("1")


def test_session_tabs_and_duplicated_tab(backend_path_app: AppHarness, page: Page):
    """Tabs share one cookie while duplicated tabs receive separate state.

    Args:
        backend_path_app: The running app.
        page: The browser page.
    """
    assert backend_path_app.frontend_url is not None
    with page.expect_response(
        lambda response: response.url.endswith("/_reflex/session")
    ):
        page.goto(backend_path_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("1")
    first_token = page.locator("#token").input_value()
    stored = page.evaluate("Object.entries(sessionStorage)")
    second = page.context.new_page()
    duplicate = page.context.new_page()
    try:
        second.goto(backend_path_app.frontend_url)
        expect(second.locator("#token")).not_to_have_value("")
        duplicate.add_init_script(
            "for (const [key, value] of "
            + json.dumps(stored)
            + ") sessionStorage.setItem(key, value);"
        )
        duplicate.goto(backend_path_app.frontend_url)
        expect(duplicate.locator("#token")).not_to_have_value("")
        tokens = {
            first_token,
            second.locator("#token").input_value(),
            duplicate.locator("#token").input_value(),
        }
        assert len(tokens) == 3
        expect(duplicate.locator("#counter")).to_have_text("0")
        assert backend_path_app.app_instance is not None
        session = backend_path_app.app_instance._session_token_manager.decode(
            _session_cookie(page)
        )
        assert session is not None
        assert all(session.authorizes(token) for token in tokens)
        second.reload()
        expect(second.locator("#token")).not_to_have_value("")
        assert second.locator("#token").input_value() in tokens
        page.reload()
        expect(page.locator("#token")).to_have_value(first_token)
        expect(page.locator("#counter")).to_have_text("1")
    finally:
        second.close()
        duplicate.close()


def test_concurrent_cold_tabs_keep_mount_events(
    backend_path_app: AppHarness, page: Page
):
    """Keep each tab's mount when an unlocked exchange adopts the other tab's cookie."""
    frontend_url = backend_path_app.frontend_url
    assert frontend_url is not None
    second = page.context.new_page()
    try:
        for tab in (page, second):
            # Both sockets start without a cookie. Delay the fetch itself so
            # the second exchange sends the cookie installed by the first.
            tab.add_init_script("""
                Object.defineProperty(navigator, "locks", { value: undefined });
                const fetch = window.fetch.bind(window);
                const ready = new Promise(resolve => {
                    window.releaseSessionExchange = resolve;
                });
                window.fetch = async (...args) => {
                    if (String(args[0]).endsWith("/_reflex/session")) {
                        window.sessionExchangeStarted = true;
                        await ready;
                    }
                    return fetch(...args);
                };
            """)
            tab.goto(frontend_url)
            tab.wait_for_function("window.sessionExchangeStarted === true")
            expect(tab.locator("#token")).not_to_have_value("")

        provisional_token = second.locator("#token").input_value()
        first_token = page.locator("#token").input_value()
        assert provisional_token != first_token
        exchanged_tokens = []
        for tab in (page, second):
            with tab.expect_response(
                lambda response: response.url.endswith("/_reflex/session")
            ) as exchange:
                tab.evaluate("window.releaseSessionExchange()")
            assert exchange.value.status == 200
            exchanged_tokens.append(exchange.value.json()["client_token"])

        # Observe the replacement before checking mount state. The earlier
        # socket could already have rendered a mount before it was replaced.
        accepted_token, replacement = exchanged_tokens
        assert accepted_token == first_token
        assert replacement not in {provisional_token, first_token}
        expect(second.locator("#token")).to_have_value(replacement)
        # Development's StrictMode runs the mount effect twice.
        expected_mounts = "1" if isinstance(backend_path_app, AppHarnessProd) else "2"
        for tab in (page, second):
            expect(tab.locator("#mounts")).to_have_text(expected_mounts)
    finally:
        second.close()


def test_session_upload(backend_path_app: AppHarness, page: Page):
    """A real upload carries the cookie and updates the owning session.

    Args:
        backend_path_app: The running app.
        page: The browser page.
    """
    assert backend_path_app.frontend_url is not None
    page.goto(backend_path_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")
    page.locator('input[type="file"]').set_input_files({
        "name": "session.txt",
        "mimeType": "text/plain",
        "buffer": b"session upload",
    })
    page.click("#upload-btn")
    expect(page.locator("#uploaded")).to_have_text("session upload")


@pytest.mark.parametrize("cancel", [False, True])
def test_upload_waits_through_failed_exchange(
    backend_path_app: AppHarness, page: Page, cancel: bool
):
    """A transient exchange retries while events run and waiting uploads can cancel.

    Args:
        backend_path_app: The running app.
        page: The browser page.
        cancel: Whether to cancel the upload before session recovery.
    """
    assert backend_path_app.frontend_url is not None
    held: list[Route] = []
    uploads = []

    def exchange(route: Route):
        """Hold the first exchange and allow its retries.

        Args:
            route: The intercepted exchange request.
        """
        if not held:
            held.append(route)
        else:
            route.continue_()

    page.route("**/_reflex/session", exchange)
    page.on(
        "request",
        lambda request: (
            uploads.append(request) if request.url.endswith("/_upload") else None
        ),
    )
    page.goto(backend_path_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")
    page.locator('input[type="file"]').set_input_files({
        "name": "retry.txt",
        "mimeType": "text/plain",
        "buffer": b"recovered upload",
    })
    page.click("#upload-btn")
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("1")
    assert not uploads
    if cancel:
        page.click("#cancel-btn")
    with page.expect_response(
        lambda response: (
            response.url.endswith("/_reflex/session") and response.status == 200
        )
    ):
        held[0].fulfill(status=503, content_type="application/json", body="{}")
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("2")
    if cancel:
        assert not uploads
        expect(page.locator("#uploaded")).to_have_text("")
        page.click("#upload-btn")
    expect(page.locator("#uploaded")).to_have_text("recovered upload")


def test_session_refresh(backend_path_app: AppHarness, page: Page):
    """An idle socket renews its cookie without replacing its client token.

    Args:
        backend_path_app: The running app.
        page: The browser page.
    """
    assert backend_path_app.frontend_url is not None
    assert backend_path_app.app_instance is not None
    manager = backend_path_app.app_instance._session_token_manager
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(manager, "ttl", 10)
        mp.setattr(manager, "refresh_interval", 1)
        with page.expect_response(lambda r: r.url.endswith("/_reflex/session")):
            page.goto(backend_path_app.frontend_url)
        expect(page.locator("#token")).not_to_have_value("")
        token = page.locator("#token").input_value()
        session = manager.decode(_session_cookie(page))
        assert session is not None
        # The browser timer renews an idle session without an application event.
        with page.expect_response(lambda r: r.url.endswith("/_reflex/session")):
            page.wait_for_function(
                "Object.values(localStorage).some(value => Number(value) > Date.now())"
            )
        expect(page.locator("#counter")).to_have_text("0")
        renewed = manager.decode(_session_cookie(page))
        assert renewed is not None
        assert renewed.id == session.id
        assert renewed.expires_at > session.expires_at
        page.reload()
        expect(page.locator("#token")).to_have_value(token)
        expect(page.locator("#counter")).to_have_text("0")


def test_session_backend_restart(backend_path_app: AppHarness, page: Page):
    """A socket reconnects with the same cookie and client token after restart.

    Args:
        backend_path_app: The running app.
        page: The browser page.
    """
    assert backend_path_app.frontend_url is not None
    assert backend_path_app.backend is not None
    assert backend_path_app.backend_thread is not None
    with page.expect_response(lambda r: r.url.endswith("/_reflex/session")):
        page.goto(backend_path_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")
    token = page.locator("#token").input_value()
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("1")
    port = urlsplit(get_config().api_url).port
    assert port is not None
    backend_path_app.backend.should_exit = True
    backend_path_app.backend_thread.join(timeout=10)
    assert not backend_path_app.backend_thread.is_alive()
    # A restarted backend is a new process with a new token manager. The
    # harness keeps the app object, whose manager belongs to the stopped
    # event loop.
    assert backend_path_app.app_instance is not None
    namespace = backend_path_app.app_instance.event_namespace
    assert namespace is not None
    namespace._token_manager = TokenManager.create()
    backend_path_app._start_backend(port=port)
    backend_path_app._poll_for_servers(timeout=10)
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("2", timeout=15000)
    expect(page.locator("#token")).to_have_value(token)


def test_session_cross_site_iframe(
    backend_path_app: AppHarness, page: Page, tmp_path: Path
):
    """A cross-site iframe keeps its partitioned session across reloads.

    Args:
        backend_path_app: The running app.
        page: The browser page.
        tmp_path: The isolated host page directory.
    """
    assert backend_path_app.frontend_url is not None
    frontend = backend_path_app.frontend_url
    host = "127.0.0.1" if urlsplit(frontend).hostname == "localhost" else "localhost"
    (tmp_path / "index.html").write_text(
        f'<iframe src="{frontend}"></iframe>', encoding="utf-8"
    )
    # Serve a real host page so Chromium classifies both sites as loopback;
    # intercepted documents trigger unrelated local-network access restrictions.
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    ) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with page.expect_response(lambda r: r.url.endswith("/_reflex/session")):
                page.goto(f"http://{host}:{server.server_port}/")
            frame = page.frame_locator("iframe")
            expect(frame.locator("#token")).not_to_have_value("")
            token = frame.locator("#token").input_value()
            frame.locator("#bump-btn").click()
            expect(frame.locator("#counter")).to_have_text("1")
            page.reload()
            expect(frame.locator("#token")).to_have_value(token)
            expect(frame.locator("#counter")).to_have_text("1")
        finally:
            server.shutdown()
            thread.join(timeout=5)


def _session_cookie(page: Page) -> str:
    """Get the value of the page's Secure session cookie.

    Args:
        page: The browser page.

    Returns:
        The value of the one __Host- session cookie of the page's context.
    """
    (cookie,) = [
        cookie
        for cookie in page.context.cookies()
        if cookie.get("name", "").startswith("__Host-reflex_session_")
    ]
    return cookie.get("value", "")


def _upload(page: Page, content: bytes) -> None:
    """Upload one text file through the page's upload component.

    Args:
        page: The browser page.
        content: The content of the file.
    """
    page.locator('input[type="file"]').set_input_files({
        "name": "lifecycle.txt",
        "mimeType": "text/plain",
        "buffer": content,
    })
    page.click("#upload-btn")


def _upload_error(page: Page) -> Locator:
    """Get the description of the toast for a failed upload.

    A failing exchange can show a connection toast at the same time, so the
    upload toast is picked by its title.

    Args:
        page: The browser page.

    Returns:
        The description element of the upload toast.
    """
    return (
        page
        .locator("[data-sonner-toast]")
        .filter(has=page.locator("[data-title]", has_text="Upload failed."))
        .locator("[data-description]")
    )


def _rejected_upload(harness: AppHarness) -> str:
    """Get the message that the page shows for an upload without a session.

    Args:
        harness: The running app.

    Returns:
        The production message, or the server's reason in development.
    """
    if isinstance(harness, AppHarnessProd):
        return "Your session has expired. Reload the page and try again."
    return (
        "The server rejected the upload (403): "
        "The session does not authorize this client token."
    )


def test_session_lifecycle(backend_path_app: AppHarness, page: Page, browser: Browser):
    """A tab's session from its first load to its maximum age, under enforce.

    The tab gets a cookie and keeps its state across reloads and renewals.
    Another browser that presents the tab's client token gets a new token and
    fresh state. Without its cookie the tab cannot upload, and a reload starts
    a new session with fresh state. At the maximum age the tab gets a new
    session and fresh state, and uploads work again.

    Args:
        backend_path_app: The running app.
        page: The browser page.
        browser: The browser, for a second context with its own cookies.
    """
    assert backend_path_app.frontend_url is not None
    assert backend_path_app.app_instance is not None
    url = backend_path_app.frontend_url
    manager = backend_path_app.app_instance._session_token_manager
    rejected = _rejected_upload(backend_path_app)
    with pytest.MonkeyPatch.context() as mp:
        # Short lifetimes, so the browser renews the cookie every second.
        mp.setattr(manager, "ttl", 10)
        mp.setattr(manager, "refresh_interval", 1)

        # A fresh tab gets its cookie and keeps its state across a reload.
        with page.expect_response(
            lambda r: r.url.endswith("/_reflex/session")
        ) as exchanged:
            page.goto(url)
        assert exchanged.value.status == 200
        expect(page.locator("#token")).not_to_have_value("")
        token = page.locator("#token").input_value()
        page.click("#bump-btn")
        expect(page.locator("#counter")).to_have_text("1")
        page.reload()
        expect(page.locator("#token")).to_have_value(token)
        expect(page.locator("#counter")).to_have_text("1")

        # The idle tab renews its cookie and keeps its session and token.
        session = manager.decode(_session_cookie(page))
        assert session is not None
        with page.expect_response(
            lambda r: r.url.endswith("/_reflex/session") and r.status == 200
        ):
            pass
        renewed = manager.decode(_session_cookie(page))
        assert renewed is not None
        assert renewed.id == session.id
        assert renewed.expires_at > session.expires_at
        expect(page.locator("#token")).to_have_value(token)
        expect(page.locator("#counter")).to_have_text("1")

        # Another browser that presents this tab's client token gets a new
        # token and fresh state, and cannot change this tab's state.
        stored = page.evaluate("Object.entries(sessionStorage)")
        other_context = browser.new_context()
        try:
            other = other_context.new_page()
            other.add_init_script(
                "for (const [key, value] of "
                + json.dumps(stored)
                + ") sessionStorage.setItem(key, value);"
            )
            other.goto(url)
            expect(other.locator("#token")).not_to_have_value("")
            expect(other.locator("#token")).not_to_have_value(token)
            expect(other.locator("#counter")).to_have_text("0")
            other.click("#bump-btn")
            other.click("#bump-btn")
            expect(other.locator("#counter")).to_have_text("2")
        finally:
            other_context.close()
        page.reload()
        expect(page.locator("#token")).to_have_value(token)
        expect(page.locator("#counter")).to_have_text("1")

        # Without its cookie the tab cannot upload. Renewals fail, as behind a
        # proxy that drops the route, so no new cookie arrives first.
        page.route("**/_reflex/session", lambda route: route.abort())
        page.context.clear_cookies()
        with page.expect_response(lambda r: r.url.endswith("/_upload")) as upload:
            _upload(page, b"without a cookie")
        assert upload.value.status == 403
        expect(_upload_error(page)).to_have_text(rejected)
        expect(page.locator("#uploaded")).to_have_text("")

        # A reload starts a new session. It does not own the old client token,
        # so the tab gets a new one and fresh state, and uploads work again.
        page.unroute("**/_reflex/session")
        with page.expect_response(
            lambda r: r.url.endswith("/_reflex/session") and r.status == 200
        ):
            page.reload()
        expect(page.locator("#token")).not_to_have_value("")
        expect(page.locator("#token")).not_to_have_value(token)
        expect(page.locator("#counter")).to_have_text("0")
        token = page.locator("#token").input_value()
        _upload(page, b"in a new session")
        expect(page.locator("#uploaded")).to_have_text("in a new session")

        # At the maximum age the session ends: the next renewal gives the tab
        # a new session, a new client token and fresh state.
        page.click("#bump-btn")
        expect(page.locator("#counter")).to_have_text("1")
        session = manager.decode(_session_cookie(page))
        assert session is not None
        # A maximum age of a few seconds lets the next session outlive the
        # renewal that follows it.
        page.wait_for_timeout(max(0, session.created_at + 5 - time.time()) * 1000)
        with pytest.MonkeyPatch.context() as aged:
            aged.setattr(manager, "max_age", int(time.time()) - session.created_at)
            expect(page.locator("#token")).not_to_have_value(token, timeout=15000)
            expect(page.locator("#token")).not_to_have_value("")
            expect(page.locator("#counter")).to_have_text("0")
        _upload(page, b"after the maximum age")
        expect(page.locator("#uploaded")).to_have_text("after the maximum age")


def test_session_server_code_needs_the_owning_session(
    backend_path_app: AppHarness, page: Page, browser: Browser
):
    """Server code changes another tab's state only as trusted SYSTEM code.

    Args:
        backend_path_app: The running app.
        page: The browser page of the tab whose state is targeted.
        browser: The browser, for a second context with its own session.
    """
    assert backend_path_app.frontend_url is not None
    url = backend_path_app.frontend_url
    page.goto(url)
    expect(page.locator("#token")).not_to_have_value("")
    token = page.locator("#token").input_value()
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("1")

    other_context = browser.new_context()
    try:
        other = other_context.new_page()
        other.goto(url)
        expect(other.locator("#token")).not_to_have_value("")
        other.fill("#target", token)
        other.click("#poke-btn")
        expect(other.locator("#poke-result")).to_have_text(
            "SessionAuthorizationError: "
            "The session does not authorize this client token."
        )
        page.reload()
        expect(page.locator("#counter")).to_have_text("1")

        other.click("#poke-system-btn")
        expect(other.locator("#poke-result")).to_have_text("ok")
        expect(page.locator("#counter")).to_have_text("99")
    finally:
        other_context.close()


def test_session_legacy_token_gets_fresh_state(
    backend_path_app: AppHarness, page: Page, browser: Browser
):
    """A tab that kept a token from before sessions cannot claim its state.

    Args:
        backend_path_app: The running app.
        page: The browser page that seeds the legacy token's state.
        browser: The browser, for the context that upgrades.
    """
    assert backend_path_app.frontend_url is not None
    url = backend_path_app.frontend_url
    legacy = str(uuid.uuid4())
    page.goto(url)
    expect(page.locator("#token")).not_to_have_value("")
    page.fill("#target", legacy)
    page.click("#poke-system-btn")
    expect(page.locator("#poke-result")).to_have_text("ok")

    upgraded_context = browser.new_context()
    try:
        upgraded = upgraded_context.new_page()
        # Versions before sessions kept the client token under this key.
        upgraded.add_init_script(
            f"sessionStorage.setItem('token', {json.dumps(legacy)});"
        )
        upgraded.goto(url)
        expect(upgraded.locator("#token")).not_to_have_value("")
        expect(upgraded.locator("#token")).not_to_have_value(legacy)
        expect(upgraded.locator("#counter")).to_have_text("0")
    finally:
        upgraded_context.close()


@pytest.mark.parametrize("failure", ["lasting", "untrusted-origin"])
def test_session_exchange_failure(
    backend_path_app: AppHarness, page: Page, failure: str
):
    """The app keeps working when the cookie exchange fails, but uploads do not.

    A lasting failure, such as a proxy that drops the route, retries while the
    first uploads wait for three attempts. A 403, which the backend sends to
    an origin that it does not trust, is not retried and releases uploads at
    once. The browser then has no session cookie, so uploads are rejected.

    Args:
        backend_path_app: The running app.
        page: The browser page.
        failure: The kind of exchange failure.
    """
    assert backend_path_app.frontend_url is not None
    attempts: list[str] = []
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    def exchange(route: Route):
        """Fail every exchange the way the failure under test does.

        Args:
            route: The intercepted exchange request.
        """
        attempts.append(route.request.url)
        if failure == "lasting":
            route.abort()
        else:
            route.fulfill(
                status=403,
                content_type="application/json",
                body='{"detail": "Session exchange requires a trusted Origin."}',
            )

    page.route("**/_reflex/session", exchange)
    page.goto(backend_path_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")
    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("1")

    with page.expect_response(
        lambda r: r.url.endswith("/_upload"), timeout=20000
    ) as upload:
        _upload(page, b"without a session cookie")
    assert upload.value.status == 403
    assert len(attempts) >= (3 if failure == "lasting" else 1)
    expect(_upload_error(page)).to_have_text(_rejected_upload(backend_path_app))
    expect(page.locator("#uploaded")).to_have_text("")

    page.click("#bump-btn")
    expect(page.locator("#counter")).to_have_text("2")
    if failure == "untrusted-origin":
        page.wait_for_timeout(3000)
        assert len(attempts) == 1
        # Only a development page names the backend settings to check.
        assert (
            "Session request failed: 403."
            if isinstance(backend_path_app, AppHarnessProd)
            else (
                "Session request failed: 403. The backend does not trust the "
                f"origin {page.evaluate('window.location.origin')}; add it to "
                "deploy_url or cors_allowed_origins to persist the browser session."
            )
        ) in errors
