---
components:
  - rx.ui.waterfall.root
  - rx.ui.waterfall.header_row
  - rx.ui.waterfall.column_header
  - rx.ui.waterfall.axis
  - rx.ui.waterfall.tick
  - rx.ui.waterfall.mark
  - rx.ui.waterfall.row
  - rx.ui.waterfall.row_header
  - rx.ui.waterfall.indicator
  - rx.ui.waterfall.cell
  - rx.ui.waterfall.bar
---
```python exec
import reflex as rx
```

# Waterfall

`rx.ui.waterfall` shows a trace's spans, or a page's network requests, as bars on one time axis, in rows like a table's. It renders the parts of a UI SDK waterfall, whose styles are compiled at build time: UI SDK makes the rows a treegrid with one tab stop, places each bar, expands and collapses spans with children, selects a row, moves between rows and cells with the arrow keys, Home, End, Page Up and Page Down and by typing, and tells screen readers when each span starts and how long it lasts. [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.waterfall.root` | a `div`, a `treegrid` | Holds the spans and the axis's range, the selection and the expanded spans. |
| `rx.ui.waterfall.header_row` | a `div`, a `row` | The row of column headers. Optional. |
| `rx.ui.waterfall.column_header` | a `div`, a `columnheader` | A column's header, or the one that holds the axis. |
| `rx.ui.waterfall.axis` | a `div` | The ruler of round times, hidden from screen readers. Shows its ticks when given no children. |
| `rx.ui.waterfall.tick` | a `span` | One time on the axis. Shows the time when given no children. |
| `rx.ui.waterfall.mark` | a `span` | A moment drawn across every row, like DOMContentLoaded. |
| `rx.ui.waterfall.row` | a `div`, a `row` | One span's row: `value` names the span. |
| `rx.ui.waterfall.row_header` | a `div`, a `rowheader` | Names the span, indented by its depth. |
| `rx.ui.waterfall.indicator` | a `span` | Expands and collapses a span with children: a chevron that turns, unless given something else to show. |
| `rx.ui.waterfall.cell` | a `div`, a `gridcell` | Any other column, like a status or a size. |
| `rx.ui.waterfall.bar` | a `div`, a `gridcell` | Draws the span's bar on the axis. |

## Basic Example

`rx.ui.waterfall` takes the spans, each a dict of `value`, `label`, `start` and `duration` in milliseconds and the spans it started as `children`, and renders a header with the axis and a row for every span. The rows of a collapsed span are hidden. Name the waterfall with `aria_label`.

```python demo
rx.ui.waterfall(
    [
        {
            "value": "checkout",
            "label": "POST /checkout",
            "start": 0,
            "duration": 920,
            "children": [
                {"value": "auth", "label": "auth.verify", "start": 12, "duration": 64},
                {"value": "cart", "label": "cart.load", "start": 80, "duration": 310},
                {
                    "value": "payment",
                    "label": "payments.charge",
                    "start": 400,
                    "duration": 470,
                },
            ],
        },
        {"value": "email", "label": "email.enqueue", "start": 880, "duration": 30},
    ],
    default_expanded=["checkout"],
    aria_label="Checkout trace",
    variant="surface",
)
```

```python test
def test_ui_waterfall_spans(demo, page):
    grid = demo.get_by_role("treegrid", name="Checkout trace")
    headers = grid.get_by_role("rowheader")
    expect(headers).to_have_text([
        "POST /checkout",
        "auth.verify",
        "cart.load",
        "payments.charge",
        "email.enqueue",
    ])
    bars = grid.locator('[data-slot="waterfall-bar"]').evaluate_all(
        "els => els.map(el => el.getAttribute('aria-label'))"
    )
    assert bars == [
        "Starts at 0 ms, lasts 920 ms",
        "Starts at 12 ms, lasts 64 ms",
        "Starts at 80 ms, lasts 310 ms",
        "Starts at 400 ms, lasts 470 ms",
        "Starts at 880 ms, lasts 30 ms",
    ]
    expect(grid.locator('[data-slot="waterfall-tick"]')).to_have_text([
        "0 ms",
        "200 ms",
        "400 ms",
        "600 ms",
    ])
    rows = grid.locator('[data-slot="waterfall-row"]')
    expect(rows.first).to_have_attribute("aria-expanded", "true")
    rows.first.focus()
    page.keyboard.press("ArrowLeft")
    expect(rows.first).to_have_attribute("aria-expanded", "false")
    expect(headers).to_have_text(["POST /checkout", "email.enqueue"])
    # Down skips the hidden rows of the collapsed span.
    page.keyboard.press("ArrowDown")
    expect(rows.nth(4)).to_be_focused()
```

Use the arrow keys to move between spans: Right expands a span, then moves into its cells, where each bar reads out when its span starts and how long it lasts.

## Network Requests

Compose the parts for columns of your own. With more than a name and the bars, set the grid's columns on the root with `grid_template_columns`. `rx.ui.waterfall.mark` draws a moment across every row.

```python demo
rx.ui.waterfall.root(
    rx.ui.waterfall.header_row(
        rx.ui.waterfall.column_header("Name"),
        rx.ui.waterfall.column_header("Size"),
        rx.ui.waterfall.column_header(
            rx.ui.waterfall.axis(max_ticks=5),
            rx.ui.waterfall.mark("DOMContentLoaded", time=620),
            aria_label="Timeline",
        ),
    ),
    *[
        rx.ui.waterfall.row(
            rx.ui.waterfall.row_header(label),
            rx.ui.waterfall.cell(size),
            rx.ui.waterfall.bar(),
            value=value,
        )
        for value, label, size in [
            ("document", "/", "14 kB"),
            ("styles", "app.css", "8 kB"),
            ("script", "app.js", "212 kB"),
            ("user", "api/user", "1 kB"),
        ]
    ],
    items=[
        {"value": "document", "label": "/", "start": 0, "duration": 182},
        {"value": "styles", "label": "app.css", "start": 190, "duration": 96},
        {"value": "script", "label": "app.js", "start": 192, "duration": 410},
        {"value": "user", "label": "api/user", "start": 610, "duration": 240},
    ],
    format={"style": "unit", "unit": "millisecond", "unitDisplay": "narrow"},
    aria_label="Network requests",
    size="1",
    style={
        "grid_template_columns": "minmax(max-content, 10rem) max-content minmax(8rem, 1fr)"
    },
)
```

```python test
def test_ui_waterfall_network_requests(demo):
    grid = demo.get_by_role("treegrid", name="Network requests")
    expect(grid.get_by_role("columnheader").first).to_have_text("Name")
    expect(grid.get_by_role("columnheader").nth(1)).to_have_text("Size")
    expect(grid.get_by_role("columnheader", name="Timeline")).to_have_count(1)
    expect(grid.get_by_role("rowheader")).to_have_text([
        "/",
        "app.css",
        "app.js",
        "api/user",
    ])
    expect(grid.locator('[data-slot="waterfall-cell"]')).to_have_text([
        "14 kB",
        "8 kB",
        "212 kB",
        "1 kB",
    ])
    bars = grid.locator('[data-slot="waterfall-bar"]').evaluate_all(
        "els => els.map(el => el.getAttribute('aria-label'))"
    )
    assert bars == [
        "Starts at 0ms, lasts 182ms",
        "Starts at 190ms, lasts 96ms",
        "Starts at 192ms, lasts 410ms",
        "Starts at 610ms, lasts 240ms",
    ]
    expect(grid.locator('[data-slot="waterfall-tick"]')).to_have_text([
        "0ms",
        "200ms",
        "400ms",
        "600ms",
    ])
    expect(grid.locator('[data-slot="waterfall-mark"]')).to_have_text(
        "DOMContentLoaded"
    )
```

## Selection, Expanded Spans and Zoom

`value` and `on_value_change` hold the selected span; `expanded` and `on_expanded_change` the spans that show their children. `range` sets the stretch of time the axis shows, as `[start, end]`: change it to zoom or pan.

```python demo exec
class UIWaterfallState(rx.State):
    selected: str = ""
    expanded: list[str] = ["render"]
    range: list[float] = [0, 1200]

    @rx.event
    def select(self, value: str | None):
        self.selected = value or ""

    @rx.event
    def expand(self, expanded: list[str]):
        self.expanded = expanded

    @rx.event
    def zoom(self, factor: float):
        start, end = self.range
        center, half = (start + end) / 2, min((end - start) * factor / 2, 600)
        start = min(max(0, center - half), 1200 - 2 * half)
        self.range = [start, start + 2 * half]


def ui_waterfall_trace():
    return rx.ui.flex(
        rx.ui.flex(
            rx.ui.button("Zoom In", on_click=UIWaterfallState.zoom(0.5)),
            rx.ui.button("Zoom Out", on_click=UIWaterfallState.zoom(2)),
            rx.ui.text("Selected: ", rx.ui.code(UIWaterfallState.selected)),
            spacing="3",
            align="center",
        ),
        rx.ui.waterfall(
            [
                {
                    "value": "render",
                    "label": "render /dashboard",
                    "start": 0,
                    "duration": 1200,
                    "children": [
                        {
                            "value": "session",
                            "label": "session",
                            "start": 20,
                            "duration": 80,
                        },
                        {
                            "value": "metrics",
                            "label": "metrics",
                            "start": 110,
                            "duration": 640,
                        },
                        {
                            "value": "html",
                            "label": "stream html",
                            "start": 760,
                            "duration": 420,
                        },
                    ],
                },
            ],
            value=UIWaterfallState.selected,
            on_value_change=UIWaterfallState.select,
            expanded=UIWaterfallState.expanded,
            on_expanded_change=UIWaterfallState.expand,
            range=UIWaterfallState.range,
            aria_label="Dashboard render",
        ),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_waterfall_selection_expansion_and_zoom(demo, page):
    grid = demo.get_by_role("treegrid", name="Dashboard render")
    selected = demo.locator("code")
    ticks = grid.locator('[data-slot="waterfall-tick"]')
    expect(selected).to_have_text("")
    expect(ticks).to_have_text([
        "0 sec",
        "0.2 sec",
        "0.4 sec",
        "0.6 sec",
        "0.8 sec",
        "1 sec",
    ])
    grid.get_by_role("rowheader", name="metrics").click()
    expect(selected).to_have_text("metrics")
    demo.get_by_role("button", name="Zoom In").click()
    expect(ticks).to_have_text([
        "300 ms",
        "400 ms",
        "500 ms",
        "600 ms",
        "700 ms",
        "800 ms",
    ])
    demo.get_by_role("button", name="Zoom Out").click()
    expect(ticks).to_have_text([
        "0 sec",
        "0.2 sec",
        "0.4 sec",
        "0.6 sec",
        "0.8 sec",
        "1 sec",
    ])
    rows = grid.locator('[data-slot="waterfall-row"]')
    rows.first.focus()
    page.keyboard.press("ArrowLeft")
    expect(grid.get_by_role("rowheader")).to_have_text(["render /dashboard"])
    expect(rows.first).to_have_attribute("aria-expanded", "false")
```

## Props

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `items` | root | `list[dict]` | The spans: `value`, `label`, `start`, `duration` and `children`. |
| `range` | root | `[start, end]` | The stretch of time the axis shows, in milliseconds. |
| `value` | root | `str \| None` | The selected span, with `on_value_change`. |
| `default_value` | root | `str \| None` | The span selected at first. |
| `expanded` | root | `list[str]` | The spans that show their children, with `on_expanded_change`. |
| `default_expanded` | root | `list[str]` | The spans expanded at first. |
| `format` | root | `dict` | `Intl.NumberFormat` options for a number of milliseconds. |
| `locale` | root | `str` | The locale times are formatted in; the page's `lang` by default. |
| `size` | root | `"1"` - `"3"` | The size of the rows and their text. |
| `variant` | root | `"ghost"`, `"surface"` | The rows alone, or in a bordered panel. |
| `color_scheme` | root | an accent color | The color of the bars and of the selected row. |
| `max_ticks` | axis | `int` | The most ticks the axis shows. |
| `time` | tick, mark | `float` | The moment it marks, in milliseconds. |
| `value` | row | `str` | The span the row shows. |

`rx.ui.waterfall(items, header="Name", max_ticks=None, **props)` takes the root's props too: `header=None` leaves the header row out.

| Event | On | Receives |
| --- | --- | --- |
| `on_value_change` | root | the selected span's value, or `None` |
| `on_expanded_change` | root | the values of the expanded spans |
| `on_highlight` | root | the value of the row the keyboard moved to, and its index among the rows that show |

## Styling

Each part keeps UI SDK's `data-slot` (`waterfall`, `waterfall-row`, `waterfall-bar` and the rest) and its state attributes: `data-selected`, `data-expanded`, `data-branch` and `data-level` on a row and its parts, `data-outside` on a tick or a mark outside the range. A row writes `--waterfall-level`, `--waterfall-start` and `--waterfall-size`, a tick `--waterfall-tick` and a mark `--waterfall-mark`. The bar is drawn in its `::before`, filled with `--rx-waterfall-bar-fill`.

```python demo
rx.ui.waterfall(
    [
        {"value": "build", "label": "build", "start": 0, "duration": 300},
        {"value": "test", "label": "test", "start": 300, "duration": 500},
    ],
    color_scheme="grass",
    aria_label="Pipeline",
)
```

```python test
def test_ui_waterfall_styling(demo):
    grid = demo.get_by_role("treegrid", name="Pipeline")
    expect(grid.get_by_role("rowheader")).to_have_text(["build", "test"])
    bars = grid.locator('[data-slot="waterfall-bar"]').evaluate_all(
        "els => els.map(el => el.getAttribute('aria-label'))"
    )
    assert bars == ["Starts at 0 ms, lasts 300 ms", "Starts at 300 ms, lasts 500 ms"]
    rows = grid.locator('[data-slot="waterfall-row"]').evaluate_all(
        """els => els.map(el => [
            el.style.getPropertyValue('--waterfall-start'),
            el.style.getPropertyValue('--waterfall-size'),
        ])"""
    )
    assert rows == [["0%", "37.5%"], ["37.5%", "62.5%"]]
```
