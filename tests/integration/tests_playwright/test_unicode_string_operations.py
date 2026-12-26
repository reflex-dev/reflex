"""Browser tests for Unicode-aware StringVar indexing and slicing."""

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


def UnicodeStringApp():
    """Render StringVar code-point operations for an astral character."""
    import reflex as rx

    class UnicodeState(rx.State):
        value: str = "a\U0001f600b"
        repeat_count: int = 2
        separator: str = ""
        words: str = "  alpha  beta "
        plain: str = "hello"
        missing: str | None = None

    app = rx.App(_state=UnicodeState)

    @app.add_page
    def index():
        return rx.vstack(
            rx.text(
                UnicodeState.value.length(),  # pyright: ignore[reportAttributeAccessIssue]
                id="length",
            ),
            rx.text(UnicodeState.value[::-1], id="reverse"),
            rx.text(
                UnicodeState.value.reversed(),  # pyright: ignore[reportAttributeAccessIssue]
                id="reversed",
            ),
            rx.text(UnicodeState.value * 2, id="repeat"),
            rx.text(
                UnicodeState.value * UnicodeState.repeat_count, id="repeat-dynamic"
            ),
            rx.text(2 * UnicodeState.value, id="repeat-left"),
            rx.text(UnicodeState.value * -1, id="repeat-negative"),
            rx.box(
                rx.foreach(UnicodeState.value, lambda char: rx.text(char)),
                id="foreach",
            ),
            rx.text(
                UnicodeState.value.split("").length(),  # pyright: ignore[reportAttributeAccessIssue]
                id="split-length",
            ),
            rx.box(
                rx.foreach(UnicodeState.value.split(""), lambda char: rx.text(char)),
                id="split-foreach",
            ),
            rx.text(
                UnicodeState.words.split().length(),  # pyright: ignore[reportAttributeAccessIssue]
                id="words-split-length",
            ),
            rx.box(
                rx.foreach(UnicodeState.words.split(), lambda word: rx.text(word)),
                id="words-split-foreach",
            ),
            rx.box(
                rx.foreach(
                    UnicodeState.value.split(UnicodeState.separator),
                    lambda char: rx.text(char),
                ),
                id="split-runtime-separator",
            ),
            rx.text(UnicodeState.value[1], id="character"),
            rx.text(UnicodeState.value[1:], id="slice"),
            rx.text(
                UnicodeState.plain.length(),  # pyright: ignore[reportAttributeAccessIssue]
                id="plain-length",
            ),
            rx.text(UnicodeState.plain[1:3], id="plain-slice"),
            rx.text(UnicodeState.plain[-1], id="plain-character"),
            rx.text(
                UnicodeState.missing.length(),  # pyright: ignore[reportAttributeAccessIssue, reportOptionalMemberAccess]
                id="missing-length",
            ),
        )


@pytest.fixture(scope="module")
def unicode_string_app(
    tmp_path_factory, app_harness_env
) -> Generator[AppHarness, None, None]:
    """Start the Unicode string app in dev and production harnesses.

    Yields:
        The running app harness.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("unicode_string_app"),
        app_source=UnicodeStringApp,
    ) as harness:
        yield harness


def test_unicode_string_operations_preserve_code_points(
    unicode_string_app: AppHarness, page: Page
):
    """Length, slicing, and indexing keep surrogate pairs intact and handle None."""
    assert unicode_string_app.frontend_url is not None
    page_errors: list[str] = []
    console_errors: list[str] = []
    page.on("pageerror", lambda error: page_errors.append(str(error)))
    page.on(
        "console",
        lambda message: (
            console_errors.append(message.text) if message.type == "error" else None
        ),
    )

    page.goto(unicode_string_app.frontend_url)

    expect(page.locator("#length")).to_have_text("3")
    expect(page.locator("#reverse")).to_have_text("b\U0001f600a")
    expect(page.locator("#reversed")).to_have_text("b\U0001f600a")
    expect(page.locator("#repeat")).to_have_text("a\U0001f600ba\U0001f600b")
    expect(page.locator("#repeat-dynamic")).to_have_text("a\U0001f600ba\U0001f600b")
    expect(page.locator("#repeat-left")).to_have_text("a\U0001f600ba\U0001f600b")
    expect(page.locator("#repeat-negative")).to_be_empty()
    foreach_items = page.locator("#foreach > *")
    expect(foreach_items).to_have_count(3)
    assert foreach_items.all_text_contents() == ["a", "\U0001f600", "b"]
    expect(page.locator("#split-length")).to_have_text("3")
    split_items = page.locator("#split-foreach > *")
    expect(split_items).to_have_count(3)
    assert split_items.all_text_contents() == ["a", "\U0001f600", "b"]
    expect(page.locator("#words-split-length")).to_have_text("2")
    words_split_items = page.locator("#words-split-foreach > *")
    expect(words_split_items).to_have_count(2)
    assert words_split_items.all_text_contents() == ["alpha", "beta"]
    runtime_split_items = page.locator("#split-runtime-separator > *")
    expect(runtime_split_items).to_have_count(3)
    assert runtime_split_items.all_text_contents() == ["a", "\U0001f600", "b"]
    expect(page.locator("#character")).to_have_text("\U0001f600")
    expect(page.locator("#slice")).to_have_text("\U0001f600b")
    expect(page.locator("#plain-length")).to_have_text("5")
    expect(page.locator("#plain-slice")).to_have_text("el")
    expect(page.locator("#plain-character")).to_have_text("o")
    expect(page.locator("#missing-length")).to_have_text("0")
    assert not page_errors
    assert not console_errors
