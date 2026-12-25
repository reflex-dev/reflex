"""Integration tests for table and related components."""

import re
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
        row_height: int = 40

        @rx.event
        def expect_higher_rows(self):
            self.row_height = 90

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
            rx.button("higher", on_click=RowsState.expect_higher_rows),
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
                    row_height=RowsState.row_height,
                    id="rows",
                ),
                **props,
            ),
        )

    class GridState(rx.State):
        rows: list[list[int | str]] = [
            # One name is longer than the others, and decides the column width.
            [i, f"row {i}" + " long" * (4 if i == 777 else 0)]
            for i in range(1000)
        ]

        @rx.event
        def edit(self):
            self.rows[998][1] = f"{self.rows[998][1]}!"

        @rx.event
        def keep(self, count: int):
            self.rows = self.rows[:count]

        @rx.event
        def append(self):
            self.rows.extend([1000 + i, f"row {1000 + i}"] for i in range(500))

    def grid(**props):
        return rx.box(
            rx.button("edit", on_click=GridState.edit),
            rx.button("append", on_click=GridState.append),
            rx.button("keep 600", on_click=GridState.keep(600)),
            rx.button("keep 3", on_click=GridState.keep(3)),
            rx.data_table(
                data=GridState.rows,
                columns=["Id", "Name"],
                search=True,
                sort=True,
                **props,
            ),
        )

    app.add_page(lambda: grid(height="400px"), route="grid")
    app.add_page(grid, route="grid-page")
    app.add_page(lambda: grid(virtual=False), route="grid-all")
    app.add_page(lambda: grid(pagination=True), route="grid-paged")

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
  const body = document.querySelector("#rows, .gridjs-tbody");
  let viewport = body.parentElement;
  while (
    viewport &&
    !(
      /auto|scroll/.test(getComputedStyle(viewport).overflowY) &&
      viewport.scrollHeight > viewport.clientHeight + 1
    )
  ) {
    viewport = viewport.parentElement;
  }
  const inner = viewport && viewport !== document.documentElement;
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

    # The rows shown are measured again; the others take the new height.
    page.get_by_role("button", name="higher").evaluate("(b) => b.click()")
    page.wait_for_function(
        "() => document.querySelector('#rows').offsetHeight > 80 * 900"
    )
    for fraction in (0.5, 1, 0):
        shown = page.evaluate(VIRTUAL_ROWS, [fraction])
        ids = shown["ids"]
        assert ids == list(range(ids[0], ids[0] + len(ids)))
        assert shown["covered"]
        assert shown["width"] == width
    page.evaluate(VIRTUAL_ROWS, [0])
    page.get_by_role("button", name="reverse").click()
    expect(page.locator("#rows th").first).to_have_text("999")

    # Fewer rows than were rendered, from the end of the table.
    page.evaluate(VIRTUAL_ROWS, [1])
    page.get_by_role("button", name="keep three").evaluate("(b) => b.click()")
    expect(page.locator("#rows tr")).to_have_count(3)
    assert page.evaluate(VIRTUAL_ROWS, [None])["ids"] == [999, 998, 997]
    assert errors == []


@pytest.mark.parametrize("route", ["grid", "grid-page"])
def test_data_table_draws_rows_in_view(page: Page, table_app: AppHarness, route: str):
    """A long data table draws the rows in view, through changes of its data.

    Args:
        page: Playwright page instance
        table_app: Harness for Table app
        route: The page with the table, scrolled in itself or by the page
    """
    assert table_app.frontend_url is not None, "frontend url is not available"
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def shown_rows(fraction: float | None, count: int) -> list[int]:
        shown = page.evaluate(VIRTUAL_ROWS, [fraction])
        ids = shown["ids"]
        assert ids == list(range(ids[0], ids[0] + len(ids)))
        assert shown["indexes"] == [row_id + 2 for row_id in ids]
        assert shown["covered"]
        assert shown["count"] == str(count + 1)
        assert len(ids) < 80
        return ids

    page.goto(f"{table_app.frontend_url.rstrip('/')}/{route}")
    rows = page.locator(".gridjs-tbody tr")
    expect(rows.first).to_have_text("0row 0")
    expect(page.locator(".gridjs-table")).to_have_attribute("aria-rowcount", "1001")
    width = page.evaluate(VIRTUAL_ROWS, [None])["width"]
    heights = set()
    for fraction in (0, 0.13, 0.5, 0.777, 0.98, 0.4, 0):
        shown_rows(fraction, 1000)
        assert page.evaluate(VIRTUAL_ROWS, [None])["width"] == width
        heights.update(rows.evaluate_all("(rows) => rows.map((r) => r.offsetHeight)"))
    assert shown_rows(0, 1000)[0] == 0
    # The column fits the longest name, so no row is on two lines.
    assert max(heights) - min(heights) <= 1

    def click(name: str):
        # Without scrolling to the button.
        page.get_by_role("button", name=name, exact=True).evaluate("(b) => b.click()")

    assert shown_rows(1, 1000)[-1] == 999
    click("edit")
    expect(rows.nth(-2)).to_have_text("998row 998!")
    assert shown_rows(None, 1000)[-1] == 999

    # Rows added out of view make room for themselves.
    click("append")
    expect(page.locator(".gridjs-table")).to_have_attribute("aria-rowcount", "1501")
    shown_rows(None, 1500)
    assert shown_rows(1, 1500)[-1] == 1499

    click("keep 600")
    expect(page.locator(".gridjs-table")).to_have_attribute("aria-rowcount", "601")
    assert shown_rows(None, 600)[-1] == 599
    click("keep 3")
    expect(rows).to_have_text(["0row 0", "1row 1", "2row 2"])
    expect(page.locator(".gridjs-table")).not_to_have_attribute(
        "aria-rowcount", re.compile(r"")
    )
    body = page.locator(".gridjs-tbody").bounding_box()
    last = rows.last.bounding_box()
    assert body is not None
    assert last is not None
    assert abs(body["y"] + body["height"] - last["y"] - last["height"]) <= 1
    assert errors == []


def test_data_table_keeps_what_the_user_chose(page: Page, table_app: AppHarness):
    """A change of the data keeps the page, sort and search of a data table.

    Args:
        page: Playwright page instance
        table_app: Harness for Table app
    """
    assert table_app.frontend_url is not None, "frontend url is not available"
    url = table_app.frontend_url.rstrip("/")

    page.goto(f"{url}/grid-all")
    expect(page.locator(".gridjs-tbody tr")).to_have_count(1000)

    page.goto(f"{url}/grid-paged")
    rows = page.locator(".gridjs-tbody tr")
    expect(rows.first).to_have_text("0row 0")
    id_header = page.locator("th").first
    id_header.click()
    expect(id_header.locator(".gridjs-sort-asc")).to_have_count(1)
    id_header.click()
    expect(rows.first).to_have_text("999row 999")
    page.get_by_role("button", name="edit").click()
    expect(rows.nth(1)).to_have_text("998row 998!")
    page.get_by_role("button", name="Page 2", exact=True).click()
    expect(rows.first).to_have_text("989row 989")
    page.get_by_role("button", name="append").click()
    expect(page.locator(".gridjs-summary")).to_have_text(
        "Showing 11 to 20 of 1500 results"
    )
    expect(rows.first).to_have_text("1489row 1489")

    search = page.get_by_role("searchbox")
    search.fill("row 998")
    expect(rows).to_have_text(["998row 998!"])
    page.get_by_role("button", name="edit").evaluate("(b) => b.click()")
    expect(rows).to_have_text(["998row 998!!"])
    expect(search).to_be_focused()


# Scroll a little in each frame, as a wheel does, and collect the positions that
# are not where the scrolling led.
SCROLL_STEPS = """
async (step) => {
  let scroller = document.querySelector("#rows, .gridjs-tbody").parentElement;
  while (
    scroller !== document.documentElement &&
    !(
      /auto|scroll/.test(getComputedStyle(scroller).overflowY) &&
      scroller.scrollHeight > scroller.clientHeight + 1
    )
  ) {
    scroller = scroller.parentElement;
  }
  const strays = [];
  for (let i = 0; i < 40; i++) {
    const expected = Math.max(0, scroller.scrollTop + step);
    scroller.scrollTop = expected;
    await new Promise(requestAnimationFrame);
    await new Promise((resolve) => setTimeout(resolve));
    if (Math.abs(scroller.scrollTop - expected) > 1) {
      strays.push([i, expected, scroller.scrollTop]);
    }
  }
  return strays;
}
"""


@pytest.mark.parametrize("route", ["grid", "grid-page", "virtual", "virtual-page"])
def test_rows_in_view_scroll_steadily(page: Page, table_app: AppHarness, route: str):
    """Replacing rows while scrolling does not move the scroll position.

    Args:
        page: Playwright page instance
        table_app: Harness for Table app
        route: The page with the table
    """
    assert table_app.frontend_url is not None, "frontend url is not available"
    page.goto(f"{table_app.frontend_url.rstrip('/')}/{route}")
    expect(page.locator("table")).to_have_attribute("aria-rowcount", "1001")
    assert page.evaluate(SCROLL_STEPS, 150) == []
    shown = page.evaluate(VIRTUAL_ROWS, [None])
    assert shown["covered"]
    assert shown["ids"][0] > 20
    assert page.evaluate(SCROLL_STEPS, -150) == []
    shown = page.evaluate(VIRTUAL_ROWS, [None])
    assert shown["covered"]
    assert shown["ids"][0] == 0
