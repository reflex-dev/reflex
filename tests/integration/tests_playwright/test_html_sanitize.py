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
            f'<b>safe</b><img src="x" onerror="(window.xss ||= []).push(\'{name}\')">'
        )

    def markdown_payload(name: str) -> str:
        return (
            "Math $x^2$ and a note[^1].\n\n"
            f"<iframe srcdoc=\"<script>(parent.xss ||= []).push('{name}')</script>\"></iframe>\n\n"
            "[^1]: The note.\n"
        )

    class State(rx.State):
        html_sanitized: str = html_payload("html_sanitized")
        html_raw: str = html_payload("html_raw")
        markdown_sanitized: str = markdown_payload("markdown_sanitized")
        markdown_raw: str = markdown_payload("markdown_raw")

    def index():
        return rx.vstack(
            rx.html(State.html_sanitized, id="html_sanitized"),
            rx.html(State.html_raw, sanitize=False, id="html_raw"),
            rx.markdown(State.markdown_sanitized, id="markdown_sanitized"),
            rx.markdown(State.markdown_raw, sanitize=False, id="markdown_raw"),
        )

    app = rx.App()
    app.add_page(index)


@pytest.fixture(scope="module")
def sanitize_app(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start SanitizeApp app at tmp_path via AppHarness.

    Args:
        tmp_path_factory: pytest tmp_path_factory fixture

    Yields:
        The running app harness.
    """
    with AppHarness.create(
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

    assert page.locator("#html_sanitized").inner_html() == '<b>safe</b><img src="x">'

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
