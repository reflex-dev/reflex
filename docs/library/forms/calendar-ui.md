---
components:
  - rx.ui.calendar.root
  - rx.ui.calendar.previous
  - rx.ui.calendar.heading
  - rx.ui.calendar.next
  - rx.ui.calendar.month_select
  - rx.ui.calendar.year_select
  - rx.ui.calendar.grid
  - rx.ui.calendar.weekdays
  - rx.ui.calendar.weekday
  - rx.ui.calendar.weeks
  - rx.ui.calendar.day
---
```python exec
import datetime

import reflex as rx
from reflex_components_ui.event import ChangeDetails
```

# Calendar

`rx.ui.calendar` shows a month grid to choose one date, several dates, or a range from. Its behaviour comes from UI SDK's calendar: the arrow keys move through the days, Page Up and Page Down turn the month, and every day, grid and button is named to screen readers. Its look follows Radix Themes. It has no counterpart in `rx`; [rx.ui](/rx-ui/overview/) covers installing the package. For a text field that opens a calendar, use [Date Picker](/docs/library/forms/date-picker).

## Basic Example

A calendar given no children renders its heading between Previous and Next, over a grid of the month.

```python demo
rx.ui.calendar(default_value="2026-10-16")
```

```python test
def test_ui_calendar_picks_and_turns_month(demo, page):
    heading = demo.get_by_role("heading", level=2)
    grid = demo.get_by_role("grid")
    expect(heading).to_have_text("October 2026")
    expect(grid).to_have_accessible_name("October 2026")
    expect(grid.get_by_role("columnheader")).to_have_text([
        "Sun",
        "Mon",
        "Tue",
        "Wed",
        "Thu",
        "Fri",
        "Sat",
    ])
    selected = grid.locator('[aria-selected="true"]')
    expect(selected).to_have_accessible_name("Friday, October 16, 2026")
    grid.get_by_role("gridcell", name="Tuesday, October 20, 2026").click()
    expect(selected).to_have_accessible_name("Tuesday, October 20, 2026")
    # The arrow keys move the focus; Enter selects.
    page.keyboard.press("ArrowRight")
    expect(
        grid.get_by_role("gridcell", name="Wednesday, October 21, 2026")
    ).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(
        grid.get_by_role("gridcell", name="Wednesday, October 28, 2026")
    ).to_be_focused()
    page.keyboard.press("Enter")
    expect(selected).to_have_accessible_name("Wednesday, October 28, 2026")
    demo.get_by_role("button", name="Next month").click()
    expect(heading).to_have_text("November 2026")
    expect(grid).to_have_accessible_name("November 2026")
    demo.get_by_role("button", name="Previous month").click()
    demo.get_by_role("button", name="Previous month").click()
    expect(heading).to_have_text("September 2026")
```

## Dates in State

A value is an ISO string such as `"2026-10-16"`. A state field typed `datetime.date` is sent as one (a `datetime.datetime` as its own date), and a handler whose argument is typed `datetime.date` receives one. `on_value_change` passes the new value and the details of the change: its `reason`, such as `"item-press"`, and its `source`, such as `"keyboard"`, `"mouse"` or `"agent"`. A handler may take the value alone.

```python demo exec
class UICalendarState(rx.State):
    day: datetime.date | None = datetime.date(2026, 10, 16)
    reason: str = ""

    @rx.event
    def set_day(self, day: datetime.date | None, details: ChangeDetails):
        self.day = day
        self.reason = details["reason"]

    @rx.var
    def label(self) -> str:
        return self.day.strftime("%A, %B %d") if self.day else "No date"


def ui_calendar_state_example():
    return rx.ui.flex(
        rx.ui.calendar(
            value=UICalendarState.day,
            on_value_change=UICalendarState.set_day,
        ),
        rx.ui.text(UICalendarState.label, " (", UICalendarState.reason, ")"),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_calendar_sets_state(demo, page):
    label = demo.locator("p")
    grid = demo.get_by_role("grid")
    expect(label).to_have_text("Friday, October 16 ()")
    grid.get_by_role("gridcell", name="Tuesday, October 20, 2026").click()
    expect(label).to_have_text("Tuesday, October 20 (item-press)")
    # Page Down moves the focus one month on, turning the month at once.
    page.keyboard.press("PageDown")
    expect(demo.get_by_role("heading", level=2)).to_have_text("November 2026")
    expect(
        grid.get_by_role("gridcell", name="Friday, November 20, 2026")
    ).to_be_focused()
    page.keyboard.press("Enter")
    expect(label).to_have_text("Friday, November 20 (item-press)")
    expect(grid.locator('[aria-selected="true"]')).to_have_accessible_name(
        "Friday, November 20, 2026"
    )
```

`month` controls the month shown, like `"2026-10"`, with `on_month_change`. Bound to state with a handler, the value and the month each show what the calendar last reported until state sends it back, so a key that moves the focus into another month turns it at once. To only hear the month, use `default_month` and `on_month_change`.

## Range and Multiple

`mode="range"` picks a start and then an end; moving the pointer or the focus previews the range, and Escape drops an unfinished one. The value is `[start, end]`. `mode="multiple"` toggles each date, and its value is a sorted list. A handler of either takes a `list[str]`.

```python demo
rx.ui.flex(
    rx.ui.calendar(mode="range", default_value=["2026-10-12", "2026-10-16"]),
    rx.ui.calendar(
        mode="multiple",
        default_value=["2026-10-07", "2026-10-16", "2026-10-26"],
        variant="soft",
    ),
    spacing="6",
    wrap="wrap",
)
```

```python test
def test_ui_calendar_range_and_multiple(demo):
    range_grid, multiple_grid = demo.get_by_role("grid").all()
    expect(range_grid.locator('[aria-selected="true"]')).to_have_text([
        "12",
        "13",
        "14",
        "15",
        "16",
    ])
    expect(range_grid.locator("[data-range-start]")).to_have_accessible_name(
        "Monday, October 12, 2026"
    )
    expect(range_grid.locator("[data-range-end]")).to_have_accessible_name(
        "Friday, October 16, 2026"
    )
    range_grid.get_by_role("gridcell", name="Tuesday, October 20, 2026").click()
    expect(range_grid.locator('[aria-selected="true"]')).to_have_text(["20"])
    range_grid.get_by_role("gridcell", name="Thursday, October 22, 2026").click()
    expect(range_grid.locator('[aria-selected="true"]')).to_have_text([
        "20",
        "21",
        "22",
    ])
    expect(range_grid.locator("[data-range-end]")).to_have_accessible_name(
        "Thursday, October 22, 2026"
    )
    expect(multiple_grid.locator('[aria-selected="true"]')).to_have_text([
        "7",
        "16",
        "26",
    ])
    multiple_grid.get_by_role("gridcell", name="Friday, October 16, 2026").click()
    expect(multiple_grid.locator('[aria-selected="true"]')).to_have_text(["7", "26"])
    multiple_grid.get_by_role("gridcell", name="Thursday, October 1, 2026").click()
    expect(multiple_grid.locator('[aria-selected="true"]')).to_have_text([
        "1",
        "7",
        "26",
    ])
```

`min_days` and `max_days` limit a range, counting both ends. `allow_unavailable` lets a range hold unavailable dates between its ends.

## Two Months

`months` shows that many grids side by side. `page_by="page"` makes Previous, Next and the keys turn all of them.

```python demo
rx.ui.calendar(
    mode="range",
    months=2,
    page_by="page",
    month_format="short",
    default_month="2026-10",
)
```

```python test
def test_ui_calendar_two_months(demo):
    heading = demo.get_by_role("heading", level=2)
    grids = demo.get_by_role("grid")
    expect(heading).to_have_text("Oct – Nov 2026")
    expect(grids).to_have_count(2)
    expect(grids.first).to_have_accessible_name("October 2026")
    expect(grids.nth(1)).to_have_accessible_name("November 2026")
    # page_by="page": Next turns both months.
    demo.get_by_role("button", name="Next month").click()
    expect(heading).to_have_text("Dec 2026 – Jan 2027")
    expect(grids.first).to_have_accessible_name("December 2026")
    expect(grids.nth(1)).to_have_accessible_name("January 2027")
    demo.get_by_role("button", name="Previous month").click()
    grids.first.get_by_role("gridcell", name="Friday, October 30, 2026").click()
    grids.nth(1).get_by_role("gridcell", name="Tuesday, November 3, 2026").click()
    expect(grids.first.locator('[aria-selected="true"]')).to_have_text(["30", "31"])
    expect(grids.nth(1).locator('[aria-selected="true"]')).to_have_text(["1", "2", "3"])
```

## Unavailable Dates, Min and Max

`unavailable` takes dates as data: an ISO date, `{"from": ..., "to": ...}`, `{"weekday": [0, 6]}` for weekends, `{"before": ...}`, `{"after": ...}`, or a list of these. Unavailable days stay focusable, so keyboard users hear them, but cannot be picked. `min` and `max` stop the keys and the buttons.

```python demo
rx.ui.calendar(
    default_month="2026-10",
    min="2026-10-05",
    max="2026-11-20",
    unavailable=[
        "2026-10-08",
        {"from": "2026-10-20", "to": "2026-10-23"},
        {"weekday": [0, 6]},
    ],
)
```

```python test
def test_ui_calendar_unavailable_min_and_max(demo, page):
    grid = demo.get_by_role("grid")
    selected = grid.locator('[aria-selected="true"]')
    expect(demo.get_by_role("button", name="Previous month")).to_have_attribute(
        "aria-disabled", "true"
    )
    for name in [
        "Thursday, October 8, 2026",
        "Wednesday, October 21, 2026",
        "Saturday, October 10, 2026",
    ]:
        expect(grid.get_by_role("gridcell", name=name)).to_have_attribute(
            "data-unavailable", ""
        )
    unavailable = grid.get_by_role("gridcell", name="Thursday, October 8, 2026")
    expect(unavailable).to_have_attribute("aria-disabled", "true")
    # A press on an unavailable day picks nothing.
    unavailable.click(force=True)
    expect(selected).to_have_count(0)
    grid.get_by_role("gridcell", name="Friday, October 9, 2026").click()
    expect(selected).to_have_accessible_name("Friday, October 9, 2026")
    # It stays focusable, so keyboard users hear it, but Enter does not pick it.
    page.keyboard.press("ArrowLeft")
    expect(unavailable).to_be_focused()
    page.keyboard.press("Enter")
    expect(selected).to_have_accessible_name("Friday, October 9, 2026")
    # Before min, a day is disabled.
    expect(
        grid.get_by_role("gridcell", name="Sunday, October 4, 2026")
    ).to_have_attribute("aria-disabled", "true")
    demo.get_by_role("button", name="Next month").click()
    expect(demo.get_by_role("heading", level=2)).to_have_text("November 2026")
    expect(demo.get_by_role("button", name="Next month")).to_have_attribute(
        "aria-disabled", "true"
    )
```

`disabled` stops everything; `read_only` lets dates be focused but not picked; `deselectable` lets a second press clear the date in single mode.

## Language and Week

`locale` writes the month names, weekday headers and labels, and sets the first day of the week unless `week_starts_on` does (0 is Sunday). `weekday_format` and `month_format` take `"narrow"`, `"short"` or `"long"`. Pass `aria_label` to Previous and Next to name them in another language.

```python demo
rx.ui.calendar(
    rx.ui.flex(
        rx.ui.calendar.previous(aria_label="Vorheriger Monat"),
        rx.ui.calendar.heading(),
        rx.ui.calendar.next(aria_label="Nächster Monat"),
        justify="between",
        align="center",
    ),
    rx.ui.calendar.grid(),
    locale="de-DE",
    week_starts_on=1,
    weekday_format="narrow",
    default_value="2026-10-16",
)
```

```python test
def test_ui_calendar_german_locale(demo):
    grid = demo.get_by_role("grid")
    expect(demo.get_by_role("heading", level=2)).to_have_text(
        "Oktober 2026"  # codespell:ignore
    )
    # Narrow weekdays, from Monday.
    expect(grid.get_by_role("columnheader")).to_have_text(list("MDMDFSS"))
    expect(grid.get_by_role("columnheader").first).to_have_accessible_name("Montag")
    expect(grid.locator('[aria-selected="true"]')).to_have_accessible_name(
        "Freitag, 16. Oktober 2026"  # codespell:ignore
    )
    demo.get_by_role("button", name="Nächster Monat").click()
    expect(demo.get_by_role("heading", level=2)).to_have_text("November 2026")
    demo.get_by_role("button", name="Vorheriger Monat").click()
    demo.get_by_role("button", name="Vorheriger Monat").click()
    expect(demo.get_by_role("heading", level=2)).to_have_text("September 2026")
```

`today` pins today's date, which gets `aria-current="date"`; `time_zone` says where today is. `fixed_weeks` shows six weeks in every month, and `show_outside_days=False` leaves the days of the months around blank.

## Month and Year Selects

`rx.ui.calendar.month_select` and `rx.ui.calendar.year_select` are native selects that jump to a month, for a date far away such as a birthday. The years run from `min` to `max`.

```python demo
rx.ui.calendar(
    rx.ui.flex(
        rx.ui.calendar.previous(),
        rx.ui.calendar.month_select(),
        rx.ui.calendar.year_select(),
        rx.ui.calendar.next(),
        spacing="2",
        align="center",
    ),
    rx.ui.calendar.grid(),
    default_month="1990-06",
    min="1920-01-01",
    max="2026-10-16",
)
```

```python test
def test_ui_calendar_month_and_year_selects(demo):
    month = demo.get_by_role("combobox", name="Month")
    year = demo.get_by_role("combobox", name="Year")
    grid = demo.get_by_role("grid")
    expect(month).to_have_value("6")
    expect(year).to_have_value("1990")
    expect(year.locator("option")).to_have_count(107)
    expect(year.locator("option").first).to_have_text("1920")
    expect(year.locator("option").last).to_have_text("2026")
    expect(grid).to_have_accessible_name("June 1990")
    month.select_option(label="December")
    expect(grid).to_have_accessible_name("December 1990")
    year.select_option("2000")
    expect(grid).to_have_accessible_name("December 2000")
    demo.get_by_role("button", name="Next month").click()
    expect(grid).to_have_accessible_name("January 2001")
    expect(month).to_have_value("1")
    expect(year).to_have_value("2001")
```

## Composing the Parts

A calendar is its root, Previous, the heading, Next and a grid for each month. A grid holds its weekdays and its weeks. UI SDK calls the weekdays with each column and the weeks with each cell of the month: give them the element to render for each, or a Python function that makes it from the column's index or the cell, a Var with `date` and `hidden`.

A day rendered by the weeks takes the date of its cell, and a weekday its column. A day, a weekday, the heading and a grid also take a function of their state, for content of your own: a day's state has `date`, `label`, `selected`, `today`, `outside`, `disabled`, `unavailable`, `rangeStart`, `rangeEnd` and `inRange`.

```python demo
rx.ui.calendar.root(
    rx.ui.calendar.heading(),
    rx.ui.calendar.grid(
        rx.ui.calendar.weekdays(),
        rx.ui.calendar.weeks(
            lambda cell: rx.ui.calendar.day(
                lambda state: rx.el.span(
                    state.label,
                    rx.el.br(),
                    rx.el.small("•"),
                ),
                value=cell.date,
            )
        ),
    ),
    default_value="2026-10-16",
    size="3",
)
```

```python test
def test_ui_calendar_composed_days(demo):
    grid = demo.get_by_role("grid")
    expect(demo.get_by_role("heading", level=2)).to_have_text("October 2026")
    expect(demo.get_by_role("button")).to_have_count(0)
    selected = grid.locator('[aria-selected="true"]')
    expect(selected).to_have_accessible_name("Friday, October 16, 2026")
    expect(selected).to_have_text("16•")
    grid.get_by_role("gridcell", name="Tuesday, October 20, 2026").click()
    expect(selected).to_have_accessible_name("Tuesday, October 20, 2026")
    expect(selected).to_have_text("20•")
```

## Look

`size` sets the size of the days, the buttons and the text (`"1"`, `"2"`, `"3"`). `variant="soft"` tints a selection instead of filling it, `color_scheme` sets its accent, `high_contrast` gives it the most contrast, and `radius` rounds the days and buttons (`"full"` makes them round).

```python demo
rx.ui.flex(
    rx.ui.calendar(default_value="2026-10-16", size="1", radius="full"),
    rx.ui.calendar(default_value="2026-10-16", color_scheme="grass", variant="soft"),
    rx.ui.calendar(default_value="2026-10-16", high_contrast=True),
    spacing="6",
    wrap="wrap",
)
```

```python test
def test_ui_calendar_looks(demo):
    calendars = demo.locator('[data-slot="calendar"]')
    expect(calendars).to_have_count(3)
    for calendar in calendars.all():
        expect(calendar.locator('[aria-selected="true"]')).to_have_accessible_name(
            "Friday, October 16, 2026"
        )
    small = calendars.first.get_by_role("gridcell", name="Friday, October 16, 2026")
    regular = calendars.nth(1).get_by_role("gridcell", name="Friday, October 16, 2026")
    assert small.bounding_box()["height"] < regular.bounding_box()["height"]
    calendars.nth(2).get_by_role("gridcell", name="Tuesday, October 20, 2026").click()
    expect(calendars.nth(2).locator('[aria-selected="true"]')).to_have_accessible_name(
        "Tuesday, October 20, 2026"
    )
    expect(calendars.first.locator('[aria-selected="true"]')).to_have_accessible_name(
        "Friday, October 16, 2026"
    )
```

Every part keeps UI SDK's `data-slot`, such as `calendar-day`, and its state attributes, so a style of your own can select them: a day has `data-selected`, `data-today`, `data-outside`, `data-unavailable`, `data-disabled`, `data-range-start`, `data-range-middle`, `data-range-end` and `data-preview`; Previous and Next have `data-disabled` at `min` and `max`; the root has `data-mode` and `data-readonly`.

## Events

| Event | Receives |
| --- | --- |
| `on_value_change` | The new value in the shape of the mode, and the details: reason `"item-press"`. |
| `on_month_change` | The first month shown, like `"2026-11"`, and the details, whose reason is `"previous-press"`, `"next-press"`, `"list-navigation"`, `"item-press"` or `"select-change"`. |
| `on_focused_change` | The ISO date the focus moves to, and the details, whose reason is `"list-navigation"`, `"item-press"` or `"focus-in"`. |
| `on_anchor_change` | A range's start once it is picked, None once the range ends or Escape drops it, and the details, whose reason is `"item-press"` or `"escape-key"`. |

UI SDK lets a callback cancel a change; a handler of Reflex runs on the server after the change, so it cannot.

## Keyboard

| Key | Action |
| --- | --- |
| Left / Right Arrow | Move one day. |
| Up / Down Arrow | Move one week. |
| Home / End | Move to the first or last day of the week. |
| Page Up / Page Down | Move one month. With Shift, one year. |
| Enter / Space | Select the focused date. |
| Escape | Cancel an unfinished range. |
