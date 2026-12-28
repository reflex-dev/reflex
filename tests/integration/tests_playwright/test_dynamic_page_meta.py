"""Integration tests for dynamic page metadata in initial HTML and hydration."""

from __future__ import annotations

import functools
from collections.abc import Generator

import httpx2
import pytest
from playwright.sync_api import Page, expect
from reflex_base.config import get_config

from reflex.testing import AppHarnessProd, chdir
from reflex.utils.exec import get_frontend_mount
from reflex.utils.page_meta import page_has_dynamic_meta, resolve_page_html_meta
from tests.integration.utils import CLIENT_TOKEN_JS


def DynamicMetaApp():
    """Reflex app with dynamic and static page metadata."""
    import reflex as rx

    class ArticleState(rx.State):
        name: str = "Default Title"
        summary: str = ""
        image: str = ""
        load_count: int = 0

        @rx.event
        def load_page(self):
            slug = self.router.page.params.get("slug", "")
            self.load_count += 1
            self.name = f"Article: {slug}"
            self.summary = f"Summary for {slug}"
            self.image = f"https://cdn.example.com/{slug}.png"

    app = rx.App()  # noqa: F841

    @rx.page(
        route="/page/[slug]/",
        on_load=ArticleState.load_page,
        title=ArticleState.name,
        description=ArticleState.summary,
        image=ArticleState.image,
        meta=[
            {"name": "og:image", "content": ArticleState.image},
            {"name": "title", "content": ArticleState.name},
        ],
    )
    def article_page():
        return rx.fragment(
            rx.text(ArticleState.name, id="article-name"),
            rx.text(ArticleState.load_count, id="load-count"),
        )

    @rx.page(
        route="/about",
        title="About Static",
        description="About description",
    )
    def about_page():
        return rx.text("About", id="about-text")


@pytest.fixture(scope="module")
def dynamic_meta_app(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[AppHarnessProd, None, None]:
    """Start the dynamic metadata app in production mode.

    Yields:
        The running production app harness.
    """
    with AppHarnessProd.create(
        root=tmp_path_factory.mktemp("dynamic_meta"),
        app_name="dynamic_meta",
        app_source=DynamicMetaApp,
    ) as harness:
        app_instance = harness.app_instance
        assert app_instance is not None
        api = app_instance._api
        assert api is not None
        with chdir(harness.app_path):
            app_name = get_config().app_name
            dynamic_meta_routes = frozenset(
                route
                for route, page in app_instance._unevaluated_pages.items()
                if page_has_dynamic_meta(page)
            )
            api.routes.append(
                get_frontend_mount(
                    router=app_instance.router,
                    html_transformer=functools.partial(
                        resolve_page_html_meta, app_instance, app_name
                    ),
                    should_transform_html=lambda route, is_fallback: (
                        is_fallback or route in dynamic_meta_routes
                    ),
                )
            )
        yield harness


def test_dynamic_page_meta_initial_html_and_hydration(
    dynamic_meta_app: AppHarnessProd,
    page: Page,
) -> None:
    """Initial HTTP GET returns resolved metadata and Playwright hydrates cleanly."""
    backend_url = get_config().api_url
    assert backend_url is not None
    assert dynamic_meta_app.frontend_url is not None

    # 1. Initial HTTP GET to single-port ASGI backend+frontend before JS runs.
    resp = httpx2.get(f"{backend_url}/page/hello-reflex/")
    assert resp.status_code == 200
    assert "<title>Article: hello-reflex</title>" in resp.text
    assert '<meta name="description" content="Summary for hello-reflex"/>' in resp.text
    assert (
        '<meta property="og:image" content="https://cdn.example.com/hello-reflex.png"/>'
        in resp.text
    )
    assert (
        '<meta name="og:image" content="https://cdn.example.com/hello-reflex.png"/>'
        in resp.text
    )
    assert '<meta name="title" content="Article: hello-reflex"/>' in resp.text

    # 2. Static-only route continues to serve its prerendered HTML.
    about_resp = httpx2.get(f"{backend_url}/about/")
    assert about_resp.status_code == 200
    assert "<title>About Static</title>" in about_resp.text

    # 3. Smoke check: two-port standalone frontend serves 200 SPA fallback without App.
    frontend_base = dynamic_meta_app.frontend_url.rstrip("/")
    two_port_resp = httpx2.get(f"{frontend_base}/page/hello-reflex/")
    assert two_port_resp.status_code == 200
    assert "<title>Article: hello-reflex</title>" not in two_port_resp.text

    # 4. Browser navigation + hydration: verify no hydration errors and client state.
    console_errors: list[str] = []
    page.on(
        "console",
        lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
    )
    page.goto(f"{backend_url}/page/hello-reflex/")
    page.wait_for_function(f"() => {CLIENT_TOKEN_JS} !== null")

    expect(page.locator("#article-name")).to_have_text("Article: hello-reflex")
    # Client session state runs on_load once after hydration (while HTTP GET used an ephemeral State).
    expect(page.locator("#load-count")).to_have_text("1")
    assert console_errors == []
