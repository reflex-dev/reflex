# rx.ui.calendar

A month grid to choose one date, several dates, or a range.

Human docs, with live demos: https://reflex.dev/docs/library/forms/calendar/ui/

## Example

```python
rx.ui.calendar(default_value="2026-10-16")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.calendar` | UI SDK's `Calendar` `[data-slot="calendar"]` |   |
| `rx.ui.calendar.root` | UI SDK's `Calendar` `[data-slot="calendar"]` |   |
| `rx.ui.calendar.previous` | UI SDK's `CalendarPrevious` `[data-slot="calendar-previous"]` |   |
| `rx.ui.calendar.heading` | UI SDK's `CalendarHeading` |   |
| `rx.ui.calendar.next` | UI SDK's `CalendarNext` `[data-slot="calendar-next"]` |   |
| `rx.ui.calendar.month_select` | UI SDK's `CalendarMonthSelect` `[data-slot="calendar-month-select"]` |   |
| `rx.ui.calendar.year_select` | UI SDK's `CalendarYearSelect` `[data-slot="calendar-year-select"]` |   |
| `rx.ui.calendar.grid` | UI SDK's `CalendarGrid` `[data-slot="calendar-grid"]` |   |
| `rx.ui.calendar.weekdays` | UI SDK's `CalendarWeekdays` |   |
| `rx.ui.calendar.weekday` | UI SDK's `CalendarWeekday` |   |
| `rx.ui.calendar.weeks` | UI SDK's `CalendarWeeks` |   |
| `rx.ui.calendar.day` | UI SDK's `CalendarDay` `[data-slot="calendar-day"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_month_change` | `rx.ui.calendar`, `rx.ui.calendar.root` | `str`, `ChangeDetails` | Fires when the months shown change: with the first month, like `"2026-11"`, and the reason (`"previous-press"`, `"next-press"`, `"list-navigation"`, `"item-press"` or `"select-change"`). |
| `on_value_change` | `rx.ui.calendar`, `rx.ui.calendar.root` | `date \| Sequence \| str`, `ChangeDetails` | Fires when a date is pressed, or chosen with Enter or Space: with the new value, in the shape of the mode, and the reason (`"item-press"`). A range changes once both ends are picked. |
| `on_focused_change` | `rx.ui.calendar`, `rx.ui.calendar.root` | `str`, `ChangeDetails` | Fires when keys, a press or a screen reader move the focus to another day: with its ISO date and the reason (`"list-navigation"`, `"item-press"` or `"focus-in"`). |
| `on_anchor_change` | `rx.ui.calendar`, `rx.ui.calendar.root` | `str`, `ChangeDetails` | Fires when a range's start is picked, with its ISO date, and when the range ends or Escape drops it, with None; and the reason (`"item-press"` or `"escape-key"`). |

## API Reference

### rx.ui.calendar

A month grid to choose one date, several dates, or a range.

- Renders: UI SDK's `Calendar` `[data-slot="calendar"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Calendar` `[data-slot="calendar"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `month` | `str` | The first month shown, like `"2026-10"`. Pass it to control the month shown, with `on_month_change`. |
| `default_month` | `str` | The first month it shows, when uncontrolled. Defaults to the selected date's month, else today's. |
| `min` | `date \| str` | The earliest date that can be picked. Keys stop there, and Previous stops at its month. |
| `max` | `date \| str` | The latest date that can be picked. |
| `unavailable` | `Mapping[str, Any] \| Sequence[Any] \| str` | Dates that can't be picked, like booked days: an ISO date, `{"from": ..., "to": ...}`, `{"weekday": [0, 6]}` for weekends, `{"before": ...}`, `{"after": ...}`, or a list of these. Weekday 0 is Sunday. They stay focusable, so keyboard users hear them. |
| `disabled` | `bool` | Whether nothing can be picked, focused or turned. |
| `read_only` | `bool` | Whether dates can be focused but not picked. |
| `months` | `int` | How many months show side by side, each in its own grid. A calendar given no children renders a grid for each. |
| `page_by` | `"month" \| "page"` | Whether Previous, Next and keys turn one month (`"month"`), or all the months shown (`"page"`). |
| `locale` | `str` | The language of the names and labels, like `"de-DE"`. Defaults to the page's `lang`, then the browser's. |
| `week_starts_on` | `int` | The first day of the week, 0 for Sunday. Defaults to the locale's. |
| `weekday_format` | `"long" \| "narrow" \| "short"` | How weekday headers are written: `"narrow"`, `"short"` or `"long"`. |
| `month_format` | `"long" \| "narrow" \| "short"` | How month names are written in the heading and the month select: `"narrow"`, `"short"` or `"long"`. |
| `fixed_weeks` | `bool` | Whether every month shows six weeks, so the calendar doesn't change height. |
| `show_outside_days` | `bool` | Whether the days of the months before and after show at the edges. |
| `today` | `date \| str` | Today's date, for `aria-current` and the starting month. Defaults to today in `time_zone`, read in the browser. |
| `time_zone` | `str` | The time zone that says what day today is, like `"America/New_York"`. Defaults to the browser's. |
| `min_days` | `int` | The fewest days a range can span, counting both ends. |
| `max_days` | `int` | The most days a range can span, counting both ends. |
| `allow_unavailable` | `bool` | Whether a range may hold unavailable dates between its ends, like a stay over a booked night. |
| `debug` | `bool` | Logs every state change with its reason to the console, in development builds. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the days, the buttons and the text: `"1"`, `"2"` (the default) or `"3"`. |
| `color_scheme` | `AccentColor` | The accent color of the selection, today and the buttons. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the days and the buttons. `"full"` makes them round. |
| `high_contrast` | `bool` | Whether the selection has the most contrast the accent gives. |
| `mode` | `"multiple" \| "range" \| "single"` | How many dates it selects: `"single"` (the default) one, `"multiple"` any number, `"range"` a start and an end. |
| `value` | `date \| Sequence[date \| str] \| str` | The selected value: an ISO date such as `"2026-10-16"` in single mode, a sorted list of them in `"multiple"`, `[start, end]` in `"range"`, or None. Pass it to control the calendar, with `on_value_change`. |
| `default_value` | `date \| Sequence[date \| str] \| str` | The value it starts with, when uncontrolled. |
| `deselectable` | `bool` | Whether pressing the selected date again clears it, in `"single"` mode. |
| `variant` | `"soft" \| "solid"` | How a selected day is filled: `"solid"` (the default) in the accent, or `"soft"` with a tint of it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_month_change` | `str`, `ChangeDetails` | Fires when the months shown change: with the first month, like `"2026-11"`, and the reason (`"previous-press"`, `"next-press"`, `"list-navigation"`, `"item-press"` or `"select-change"`). |
| `on_value_change` | `date \| Sequence \| str`, `ChangeDetails` | Fires when a date is pressed, or chosen with Enter or Space: with the new value, in the shape of the mode, and the reason (`"item-press"`). A range changes once both ends are picked. |
| `on_focused_change` | `str`, `ChangeDetails` | Fires when keys, a press or a screen reader move the focus to another day: with its ISO date and the reason (`"list-navigation"`, `"item-press"` or `"focus-in"`). |
| `on_anchor_change` | `str`, `ChangeDetails` | Fires when a range's start is picked, with its ISO date, and when the range ends or Escape drops it, with None; and the reason (`"item-press"` or `"escape-key"`). |

Styling hooks:

- Selector: `[data-slot="calendar"]`
- `data-mode` (`single`, `multiple`, `range`): How the calendar selects.
- `data-readonly`: Present when dates can be focused but not picked.
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.

### rx.ui.calendar.root

A month grid to choose one date, several dates, or a range.

- Renders: UI SDK's `Calendar` `[data-slot="calendar"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Calendar` `[data-slot="calendar"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `month` | `str` | The first month shown, like `"2026-10"`. Pass it to control the month shown, with `on_month_change`. |
| `default_month` | `str` | The first month it shows, when uncontrolled. Defaults to the selected date's month, else today's. |
| `min` | `date \| str` | The earliest date that can be picked. Keys stop there, and Previous stops at its month. |
| `max` | `date \| str` | The latest date that can be picked. |
| `unavailable` | `Mapping[str, Any] \| Sequence[Any] \| str` | Dates that can't be picked, like booked days: an ISO date, `{"from": ..., "to": ...}`, `{"weekday": [0, 6]}` for weekends, `{"before": ...}`, `{"after": ...}`, or a list of these. Weekday 0 is Sunday. They stay focusable, so keyboard users hear them. |
| `disabled` | `bool` | Whether nothing can be picked, focused or turned. |
| `read_only` | `bool` | Whether dates can be focused but not picked. |
| `months` | `int` | How many months show side by side, each in its own grid. A calendar given no children renders a grid for each. |
| `page_by` | `"month" \| "page"` | Whether Previous, Next and keys turn one month (`"month"`), or all the months shown (`"page"`). |
| `locale` | `str` | The language of the names and labels, like `"de-DE"`. Defaults to the page's `lang`, then the browser's. |
| `week_starts_on` | `int` | The first day of the week, 0 for Sunday. Defaults to the locale's. |
| `weekday_format` | `"long" \| "narrow" \| "short"` | How weekday headers are written: `"narrow"`, `"short"` or `"long"`. |
| `month_format` | `"long" \| "narrow" \| "short"` | How month names are written in the heading and the month select: `"narrow"`, `"short"` or `"long"`. |
| `fixed_weeks` | `bool` | Whether every month shows six weeks, so the calendar doesn't change height. |
| `show_outside_days` | `bool` | Whether the days of the months before and after show at the edges. |
| `today` | `date \| str` | Today's date, for `aria-current` and the starting month. Defaults to today in `time_zone`, read in the browser. |
| `time_zone` | `str` | The time zone that says what day today is, like `"America/New_York"`. Defaults to the browser's. |
| `min_days` | `int` | The fewest days a range can span, counting both ends. |
| `max_days` | `int` | The most days a range can span, counting both ends. |
| `allow_unavailable` | `bool` | Whether a range may hold unavailable dates between its ends, like a stay over a booked night. |
| `debug` | `bool` | Logs every state change with its reason to the console, in development builds. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the days, the buttons and the text: `"1"`, `"2"` (the default) or `"3"`. |
| `color_scheme` | `AccentColor` | The accent color of the selection, today and the buttons. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the days and the buttons. `"full"` makes them round. |
| `high_contrast` | `bool` | Whether the selection has the most contrast the accent gives. |
| `mode` | `"multiple" \| "range" \| "single"` | How many dates it selects: `"single"` (the default) one, `"multiple"` any number, `"range"` a start and an end. |
| `value` | `date \| Sequence[date \| str] \| str` | The selected value: an ISO date such as `"2026-10-16"` in single mode, a sorted list of them in `"multiple"`, `[start, end]` in `"range"`, or None. Pass it to control the calendar, with `on_value_change`. |
| `default_value` | `date \| Sequence[date \| str] \| str` | The value it starts with, when uncontrolled. |
| `deselectable` | `bool` | Whether pressing the selected date again clears it, in `"single"` mode. |
| `variant` | `"soft" \| "solid"` | How a selected day is filled: `"solid"` (the default) in the accent, or `"soft"` with a tint of it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_month_change` | `str`, `ChangeDetails` | Fires when the months shown change: with the first month, like `"2026-11"`, and the reason (`"previous-press"`, `"next-press"`, `"list-navigation"`, `"item-press"` or `"select-change"`). |
| `on_value_change` | `date \| Sequence \| str`, `ChangeDetails` | Fires when a date is pressed, or chosen with Enter or Space: with the new value, in the shape of the mode, and the reason (`"item-press"`). A range changes once both ends are picked. |
| `on_focused_change` | `str`, `ChangeDetails` | Fires when keys, a press or a screen reader move the focus to another day: with its ISO date and the reason (`"list-navigation"`, `"item-press"` or `"focus-in"`). |
| `on_anchor_change` | `str`, `ChangeDetails` | Fires when a range's start is picked, with its ISO date, and when the range ends or Escape drops it, with None; and the reason (`"item-press"` or `"escape-key"`). |

Styling hooks:

- Selector: `[data-slot="calendar"]`
- `data-mode` (`single`, `multiple`, `range`): How the calendar selects.
- `data-readonly`: Present when dates can be focused but not picked.
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.

### rx.ui.calendar.previous

Shows the month before. Named "Previous month"; disabled at `min`.

- Renders: UI SDK's `CalendarPrevious` `[data-slot="calendar-previous"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarPrevious` `[data-slot="calendar-previous"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="calendar-previous"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `:active`, `:focus-visible`.

### rx.ui.calendar.heading

Names the months shown, like "October 2026". Screen readers hear it change.

- Renders: UI SDK's `CalendarHeading`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarHeading`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.calendar.next

Shows the month after. Named "Next month"; disabled at `max`.

- Renders: UI SDK's `CalendarNext` `[data-slot="calendar-next"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarNext` `[data-slot="calendar-next"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="calendar-next"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `:active`, `:focus-visible`.

### rx.ui.calendar.month_select

A native select of the months, in the locale, that turns the first month shown.

- Renders: UI SDK's `CalendarMonthSelect` `[data-slot="calendar-month-select"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarMonthSelect` `[data-slot="calendar-month-select"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="calendar-month-select"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `:disabled`, `:hover`, `:focus-visible`.

### rx.ui.calendar.year_select

A native select of the years from `min` to `max`, or 10 either side of the year shown.

- Renders: UI SDK's `CalendarYearSelect` `[data-slot="calendar-year-select"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarYearSelect` `[data-slot="calendar-year-select"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="calendar-year-select"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `:disabled`, `:hover`, `:focus-visible`.

### rx.ui.calendar.grid

One month's grid, a table named by its month.

- Renders: UI SDK's `CalendarGrid` `[data-slot="calendar-grid"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarGrid` `[data-slot="calendar-grid"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `offset` | `int` | Which of the months shown it is, from 0. The second of two is `offset=1`. |

Styling hooks:

- Selector: `[data-slot="calendar-grid"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `[data-disabled]`.

### rx.ui.calendar.weekdays

The header row of weekday names: a weekday for each column.

- Renders: UI SDK's `CalendarWeekdays`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarWeekdays`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.calendar.weekday

A weekday's column header, which shows its name in `weekday_format`.

- Renders: UI SDK's `CalendarWeekday`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarWeekday`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `index` | `int` | The column, from 0. Inside `rx.ui.calendar.weekdays` it is the column the weekday is rendered for. |

### rx.ui.calendar.weeks

The weeks of the grid's month, a row each, with a day in each cell.

- Renders: UI SDK's `CalendarWeeks`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarWeeks`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.calendar.day

A day, which shows the day of the month unless it has children.

- Renders: UI SDK's `CalendarDay` `[data-slot="calendar-day"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarDay` `[data-slot="calendar-day"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `date \| str` | Its ISO date. Inside `rx.ui.calendar.weeks` it is the date of the cell it is rendered for. |
| `offset` | `int` | The offset of the grid it's in, read from that grid, so you don't pass it. |

Styling hooks:

- Selector: `[data-slot="calendar-day"]`
- `data-value` (`2026-10-01`, `2026-10-14`, `2026-10-16`, `2026-10-18`, `2026-10-24`, `2026-09-30`): A day's ISO date.
- `data-selected`: Present on selected days. In a range, every day from start to end.
- `data-today`: Present on today, beside `aria-current="date"`.
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- `data-unavailable`: Present on a day `unavailable` names. It stays focusable.
- `data-outside`: Present on a day of the month before or after its grid's.
- `data-range-start`: Present on the day a range starts, including one being picked.
- `data-range-middle`: Present on the days inside a range, between its ends.
- `data-range-end`: Present on the day a range ends, including one being picked.
- `data-preview`: Present on the days of a range being picked, from its start to the day under the pointer or focus.
- rx.ui's own styles select it by `[data-range-middle]`, `[data-preview]`, `[data-selected]`, `[data-range-start]`, `[data-range-end]`, `[data-outside]`, `[data-today]`, `[data-disabled]`, `[data-unavailable]`, `:hover`, `:focus-visible`.
