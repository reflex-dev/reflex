"""Integration tests for the data_table component."""

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


def DataTableApp():
    """Create an app with one table of dict rows and one of list rows."""
    import reflex as rx

    class State(rx.State):
        rows: list[dict[str, str]] = []

        @rx.event
        def load(self):
            self.rows = [{"Route": "1", "from": "Tsuen Wan", "firstName": "Ada"}]

    app = rx.App()

    @app.add_page
    def index():
        return rx.vstack(
            rx.el.input(
                id="token",
                value=State.router.session.client_token,
                is_read_only=True,
            ),
            rx.button("Load", id="load", on_click=State.load),
            rx.box(
                rx.data_table(
                    data=State.rows,
                    columns=["Route", "From", "First Name"],
                ),
                id="from-state",
            ),
            rx.box(
                rx.data_table(
                    data=[["1", "Tsuen Wan"]],
                    columns=["Route", "From"],
                ),
                id="lists",
            ),
        )


@pytest.fixture(scope="module")
def data_table_app(
    tmp_path_factory, app_harness_env: type[AppHarness]
) -> Generator[AppHarness, None, None]:
    """Start the data table app.

    Args:
        tmp_path_factory: Pytest fixture for creating temporary directories.
        app_harness_env: The harness class for the dev or prod mode under test.

    Yields:
        The running app harness.
    """
    with app_harness_env.create(
        root=tmp_path_factory.mktemp("data_table_app"), app_source=DataTableApp
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


def test_dict_rows_fill_their_columns(data_table_app: AppHarness, page: Page):
    """Rows match a column by its exact name or by the id Grid.js makes from it.

    Args:
        data_table_app: Harness for the data table app.
        page: Playwright page.
    """
    assert data_table_app.frontend_url is not None
    page.goto(data_table_app.frontend_url)
    expect(page.locator("#token")).not_to_have_value("")
    expect(page.locator("#lists td")).to_have_text(["1", "Tsuen Wan"])

    page.click("#load")
    expect(page.locator("#from-state th")).to_have_text(["Route", "From", "First Name"])
    expect(page.locator("#from-state td")).to_have_text(["1", "Tsuen Wan", "Ada"])
