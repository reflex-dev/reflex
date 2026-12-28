"""Playwright integration tests for optional default props on form controls."""

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


def OptionalFormDefaultsApp():
    """App exercising optional None and non-None defaults on uncontrolled controls."""
    import reflex as rx

    class State(rx.State):
        text_none: str | None = None
        choice_none: str | None = None
        enabled_none: bool | None = None
        text_set: str | None = "hello"
        choice_set: str | None = "B"
        enabled_set: bool | None = True

    app = rx.App()

    @app.add_page
    def index():
        return rx.vstack(
            rx.input(
                value=State.router.session.client_token,
                is_read_only=True,
                id="token",
            ),
            rx.text_area(default_value=State.text_none, id="ta_none"),
            rx.text_area(default_value=State.text_set, id="ta_set"),
            rx.select(
                ["A", "B"],
                placeholder="Choose",
                default_value=State.choice_none,
                id="sel_none",
            ),
            rx.select(
                ["A", "B"],
                placeholder="Choose",
                default_value=State.choice_set,
                id="sel_set",
            ),
            rx.checkbox(
                "Enabled None",
                default_checked=State.enabled_none,
                id="cb_none",
            ),
            rx.checkbox(
                "Enabled Set",
                default_checked=State.enabled_set,
                id="cb_set",
            ),
        )


@pytest.fixture(scope="module")
def optional_defaults_app(
    app_harness_env: type[AppHarness], tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Start the optional form defaults app in dev and prod modes.

    Args:
        app_harness_env: AppHarness class for dev or production mode.
        tmp_path_factory: Pytest fixture for creating temporary directories.

    Yields:
        The running app harness.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("optional_form_defaults"),
        app_source=OptionalFormDefaultsApp,
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


def test_optional_form_defaults_and_interactions(
    optional_defaults_app: AppHarness, page: Page
) -> None:
    """Optional None and non-None defaults render cleanly and stay interactive."""
    assert optional_defaults_app.frontend_url is not None
    page.goto(optional_defaults_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)

    ta_none = page.locator("#ta_none")
    ta_set = page.locator("#ta_set")
    sel_none = page.locator("#sel_none")
    sel_set = page.locator("#sel_set")
    cb_none = page.locator("#cb_none")
    cb_set = page.locator("#cb_set")

    expect(ta_none).to_have_value("")
    expect(ta_set).to_have_value("hello")
    expect(sel_none).to_have_text("Choose")
    expect(sel_set).to_have_text("B")
    expect(cb_none).to_have_attribute("data-state", "unchecked")
    expect(cb_none).to_have_attribute("aria-checked", "false")
    expect(cb_set).to_have_attribute("data-state", "checked")
    expect(cb_set).to_have_attribute("aria-checked", "true")

    ta_none.fill("typed")
    expect(ta_none).to_have_value("typed")
    ta_set.fill("updated")
    expect(ta_set).to_have_value("updated")

    sel_none.click()
    page.get_by_role("option", name="A").click()
    expect(sel_none).to_have_text("A")

    sel_set.click()
    page.get_by_role("option", name="A").click()
    expect(sel_set).to_have_text("A")

    cb_none.click()
    expect(cb_none).to_have_attribute("data-state", "checked")
    expect(cb_none).to_have_attribute("aria-checked", "true")

    cb_set.click()
    expect(cb_set).to_have_attribute("data-state", "unchecked")
    expect(cb_set).to_have_attribute("aria-checked", "false")
