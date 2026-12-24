"""Integration tests for table and related components."""

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness

expected_col_headers = ["Name", "Age", "Location"]
expected_row_headers = ["John", "Jane", "Joe"]
expected_cells_data = [
    ["30", "New York"],
    ["31", "San Francisco"],
    ["32", "Los Angeles"],
]


def Table():
    """App using table component."""
    import reflex as rx

    app = rx.App()

    class RowsState(rx.State):
        rows: list[dict[str, str | int]] = [
            # Every seventh row takes several lines.
            {"id": i, "name": f"row {i}" + " long" * (100 if i % 7 == 3 else 0)}
            for i in range(1000)
        ]
        picked: str = ""

        @rx.event
        def reverse(self):
            self.rows = self.rows[::-1]

        @rx.event
        def keep_three(self):
            self.rows = self.rows[:3]

        @rx.event
        def pick(self, row_id: int):
            self.picked = f"picked {row_id}"

    def virtual(**props):
        return rx.box(
            rx.button("reverse", on_click=RowsState.reverse),
            rx.button("keep three", on_click=RowsState.keep_three),
            rx.text(RowsState.picked, id="picked"),
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        rx.table.column_header_cell("Id"),
                        rx.table.column_header_cell("Name"),
                    ),
                ),
                rx.table.virtual_body(
                    rx.foreach(
                        RowsState.rows,
                        lambda row: rx.table.row(
                            rx.table.row_header_cell(
                                row["id"], on_click=RowsState.pick(row["id"].to(int))
                            ),
                            rx.table.cell(row["name"]),
                            key=row["id"].to(int),
                        ),
                    ),
                    id="rows",
                ),
                **props,
            ),
        )

    app.add_page(lambda: virtual(height="400px"), route="virtual")
    app.add_page(virtual, route="virtual-page")

    @app.add_page
    def index():
        return rx.center(
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        rx.table.column_header_cell("Name"),
                        rx.table.column_header_cell("Age"),
                        rx.table.column_header_cell("Location"),
                    ),
                ),
                rx.table.body(
                    rx.table.row(
                        rx.table.row_header_cell("John"),
                        rx.table.cell(30),
                        rx.table.cell("New York"),
                    ),
                    rx.table.row(
                        rx.table.row_header_cell("Jane"),
                        rx.table.cell(31),
                        rx.table.cell("San Francisco"),
                    ),
                    rx.table.row(
                        rx.table.row_header_cell("Joe"),
                        rx.table.cell(32),
                        rx.table.cell("Los Angeles"),
                    ),
                ),
                width="100%",
            ),
        )


@pytest.fixture(scope="module")
def table_app(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start Table app at tmp_path via AppHarness.

    Args:
        tmp_path_factory: pytest tmp_path_factory fixture

    Yields:
        running AppHarness instance

    """
    with AppHarness.create(
        root=tmp_path_factory.mktemp("table"),
        app_source=Table,
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


def test_table(page: Page, table_app: AppHarness):
    """Test that a table component is rendered properly.

    Args:
        table_app: Harness for Table app
        page: Playwright page instance
    """
    assert table_app.frontend_url is not None, "frontend url is not available"

    page.goto(table_app.frontend_url)
    table = page.get_by_role("table")

    # Check column headers
    expect(table.get_by_role("columnheader")).to_have_count(3)
    headers = table.get_by_role("columnheader")
    for header, exp_value in zip(headers.all(), expected_col_headers, strict=True):
        expect(header).to_have_text(exp_value)

    # Check rows headers
    rows = table.get_by_role("rowheader")
    for row, expected_row in zip(rows.all(), expected_row_headers, strict=True):
        expect(row).to_have_text(expected_row)

    # Check cells
    rows = table.get_by_role("cell").all_inner_texts()
    for i, expected_row in enumerate(expected_cells_data):
        idx = i * 2
        assert [rows[idx], rows[idx + 1]] == expected_row


# The scrolling element, and the rows with the part of them that can be seen.
VIRTUAL_ROWS = """
([fraction]) => {
  const body = document.getElementById("rows");
  const viewport = body.closest(".rt-ScrollAreaViewport");
  const inner = viewport.scrollHeight > viewport.clientHeight + 1;
  const scroller = inner ? viewport : document.scrollingElement;
  if (fraction !== null) {
    scroller.scrollTop =
      (scroller.scrollHeight - scroller.clientHeight) * fraction;
  }
  return new Promise((resolve) => setTimeout(() => {
    const box = inner
      ? viewport.getBoundingClientRect()
      : { top: 0, bottom: window.innerHeight };
    const all = body.getBoundingClientRect();
    const rows = [...body.querySelectorAll("tr:not([aria-hidden])")];
    const first = rows[0].getBoundingClientRect();
    const last = rows.at(-1).getBoundingClientRect();
    resolve({
      ids: rows.map((row) => Number(row.cells[0].textContent)),
      indexes: rows.map((row) => Number(row.getAttribute("aria-rowindex"))),
      covered:
        first.top <= Math.max(box.top, all.top) + 1 &&
        last.bottom >= Math.min(box.bottom, all.bottom) - 1,
      count: body.closest("table").getAttribute("aria-rowcount"),
      width: body.closest("table").tHead.rows[0].cells[0].offsetWidth,
    });
  }, 150));
}
"""


@pytest.mark.parametrize("route", ["virtual", "virtual-page"])
def test_virtual_body(page: Page, table_app: AppHarness, route: str):
    """Only the rows around the visible part are on the page, wherever it is.

    Args:
        page: Playwright page instance
        table_app: Harness for Table app
        route: The page with the table, scrolled in itself or by the page
    """
    assert table_app.frontend_url is not None, "frontend url is not available"
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    page.goto(f"{table_app.frontend_url.rstrip('/')}/{route}")
    first_header = page.locator("#rows th").first
    expect(first_header).to_have_text("0")
    first_header.click()
    expect(page.locator("#picked")).to_have_text("picked 0")

    for size in ({"width": 1280, "height": 720}, {"width": 500, "height": 900}):
        page.set_viewport_size(size)  # pyright: ignore [reportArgumentType]
        width = page.evaluate(VIRTUAL_ROWS, [None])["width"]
        for fraction in (0, 0.13, 0.5, 0.98, 1, 0.4, 0):
            shown = page.evaluate(VIRTUAL_ROWS, [fraction])
            ids = shown["ids"]
            assert ids == list(range(ids[0], ids[0] + len(ids)))
            assert shown["indexes"] == [row_id + 2 for row_id in ids]
            assert shown["covered"]
            assert shown["count"] == "1001"
            assert shown["width"] == width
            assert len(ids) < 80
            if fraction == 0:
                assert ids[0] == 0
            if fraction == 1:
                assert ids[-1] == 999

    page.evaluate(VIRTUAL_ROWS, [0])
    page.get_by_role("button", name="reverse").click()
    expect(page.locator("#rows th").first).to_have_text("999")

    # Fewer rows than were rendered, from the end of the table.
    page.evaluate(VIRTUAL_ROWS, [1])
    page.get_by_role("button", name="keep three").evaluate("(b) => b.click()")
    expect(page.locator("#rows tr")).to_have_count(3)
    assert page.evaluate(VIRTUAL_ROWS, [None])["ids"] == [999, 998, 997]
    assert errors == []
