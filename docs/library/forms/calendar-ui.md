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
