"""Integration tests for sanitizing state-dependent rx.html and rx.markdown."""

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


def SanitizeApp():
    """App rendering script-injecting HTML from state, sanitized and not."""
    import reflex as rx

    def html_payload(name: str) -> str:
        return (
            f'<style>b {{ color: red }}</style><b style="color: red">safe</b>'
            f'<img src="x" onerror="(window.xss ||= []).push(\'{name}\')">'
        )

    def markdown_payload(name: str) -> str:
        return (
            "Math $x^2$ and a note[^1].\n\n"
            f"<iframe srcdoc=\"<script>(parent.xss ||= []).push('{name}')</script>\"></iframe>\n\n"
            "[^1]: The note.\n"
        )

    class State(rx.State):
        # A prod build prerenders the page with this default.
        html_default: str = html_payload("html_default")
        html_sanitized: str = ""
        html_raw: str = ""
        markdown_sanitized: str = ""
        markdown_raw: str = ""

        @rx.event
        def load_payloads(self):
            # Delivered from the backend, as stored user input would be.
            self.html_sanitized = html_payload("html_sanitized")
            self.html_raw = html_payload("html_raw")
            self.markdown_sanitized = markdown_payload("markdown_sanitized")
            self.markdown_raw = markdown_payload("markdown_raw")

    def index():
        return rx.vstack(
            rx.html(State.html_default, id="html_default"),
            rx.html(State.html_sanitized, id="html_sanitized"),
            rx.html(State.html_raw, sanitize=False, id="html_raw"),
            rx.markdown(State.markdown_sanitized, id="markdown_sanitized"),
            rx.markdown(State.markdown_raw, sanitize=False, id="markdown_raw"),
            rx.markdown(
                "# Mapped",
                component_map={
                    "h1": lambda _: rx.html(State.html_sanitized, id="html_mapped")
                },
            ),
        )

    app = rx.App()
    app.add_page(index, on_load=State.load_payloads)


@pytest.fixture(scope="module")
def sanitize_app(
    app_harness_env: type[AppHarness], tmp_path_factory
) -> Generator[AppHarness, None, None]:
    """Start SanitizeApp in dev and prod, where pages are prerendered.

    Args:
        app_harness_env: The development or production app harness.
        tmp_path_factory: pytest tmp_path_factory fixture

    Yields:
        The running app harness.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("sanitize_app"), app_source=SanitizeApp
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


def test_state_html_is_sanitized(sanitize_app: AppHarness, page: Page):
    """Scripts in state-dependent HTML run only when sanitizing is turned off.

    Args:
        sanitize_app: Running app harness.
        page: Playwright page.
    """
    assert sanitize_app.frontend_url is not None
    page.goto(sanitize_app.frontend_url)

    # The unsanitized components prove the payloads would run.
    page.wait_for_function("(window.xss ?? []).length >= 2")
    assert sorted(page.evaluate("window.xss")) == ["html_raw", "markdown_raw"]

    for html_id in ("html_default", "html_sanitized", "html_mapped"):
        assert page.locator(f"#{html_id}").inner_html() == '<b>safe</b><img src="x">'

    markdown = page.locator("#markdown_sanitized")
    expect(markdown.locator(".katex")).to_have_count(1)
    expect(markdown.locator("iframe")).to_have_count(0)
    expect(page.locator("#markdown_raw iframe")).to_have_count(1)
    footnote_link = markdown.locator("a[data-footnote-ref]")
    assert footnote_link.get_attribute("href") == "#user-content-fn-1"
    expect(markdown.locator("li#user-content-fn-1")).to_have_text("The note. ↩")

    # Nothing ran late from the sanitized components.
    page.wait_for_timeout(500)
    assert sorted(page.evaluate("window.xss")) == ["html_raw", "markdown_raw"]
