# rx.ui.date_picker

A text field to type a date in, and a calendar in a popup to choose one from.

Human docs, with live demos: https://reflex.dev/docs/library/forms/date_picker/ui/

## Example

```python
rx.ui.date_picker(default_value="2026-10-16")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.date_picker` | UI SDK's `DatePicker` `[data-slot="date-picker"]` |   |
| `rx.ui.date_picker.root` | UI SDK's `DatePicker` `[data-slot="date-picker"]` |   |
| `rx.ui.date_picker.field` | `<div>` |   |
| `rx.ui.date_picker.input` | UI SDK's `DatePickerInput` `[data-slot="date-picker-input"]` |   |
| `rx.ui.date_picker.trigger` | UI SDK's `DatePickerTrigger` `[data-slot="date-picker-trigger"]` |   |
| `rx.ui.date_picker.clear` | UI SDK's `DatePickerClear` `[data-slot="date-picker-clear"]` |   |
| `rx.ui.date_picker.hint` | UI SDK's `DatePickerHint` |   |
| `rx.ui.date_picker.content` | UI SDK's `DatePickerContent` `[data-slot="date-picker-content"]` |   |
| `rx.ui.date_picker.preset` | UI SDK's `DatePickerPreset` `[data-slot="date-picker-preset"]` |   |
| `rx.ui.date_picker.presets` | `<div>` |   |
| `rx.ui.date_picker.previous` | UI SDK's `CalendarPrevious` `[data-slot="calendar-previous"]` |   |
| `rx.ui.date_picker.heading` | UI SDK's `CalendarHeading` |   |
| `rx.ui.date_picker.next` | UI SDK's `CalendarNext` `[data-slot="calendar-next"]` |   |
| `rx.ui.date_picker.month_select` | UI SDK's `CalendarMonthSelect` `[data-slot="calendar-month-select"]` |   |
| `rx.ui.date_picker.year_select` | UI SDK's `CalendarYearSelect` `[data-slot="calendar-year-select"]` |   |
| `rx.ui.date_picker.grid` | UI SDK's `CalendarGrid` `[data-slot="calendar-grid"]` |   |
| `rx.ui.date_picker.weekdays` | UI SDK's `CalendarWeekdays` |   |
| `rx.ui.date_picker.weekday` | UI SDK's `CalendarWeekday` |   |
| `rx.ui.date_picker.weeks` | UI SDK's `CalendarWeeks` |   |
| `rx.ui.date_picker.day` | UI SDK's `CalendarDay` `[data-slot="calendar-day"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_month_change` | `rx.ui.date_picker`, `rx.ui.date_picker.root` | `str`, `ChangeDetails` | Fires when the months shown change: with the first month, like `"2026-11"`, and the reason (`"previous-press"`, `"next-press"`, `"list-navigation"`, `"item-press"` or `"select-change"`). |
| `on_value_change` | `rx.ui.date_picker`, `rx.ui.date_picker.root` | `date \| Sequence \| str`, `ChangeDetails` | Fires when a date is picked, a typed date is committed on Enter or blur, a preset or Clear is pressed, or the form resets: with the new value and the reason (`"item-press"`, `"input-commit"`, `"preset-press"`, `"clear-press"`, `"reset"`). A range changes once both ends are set. |
| `on_open_change` | `rx.ui.date_picker`, `rx.ui.date_picker.root` | `bool`, `ChangeDetails` | Fires when the popup opens or closes: with whether it opens and the reason (`"trigger-press"`, `"item-press"`, `"outside-press"`, `"escape-key"`, `"focus-out"` and others). |
| `on_open_change_complete` | `rx.ui.date_picker`, `rx.ui.date_picker.root` | `bool` | Fires once the popup has finished opening or closing, after any animation. |
| `on_dismiss_attempt` | `rx.ui.date_picker`, `rx.ui.date_picker.root` | `str` | Fires when `dismissible=False` refused a dismissal made on purpose, with its reason. |

## API Reference

### rx.ui.date_picker

A text field to type a date in, and a calendar in a popup to choose one from.

- Renders: UI SDK's `DatePicker` `[data-slot="date-picker"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DatePicker` `[data-slot="date-picker"]`.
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
| `mode` | `"range" \| "single"` | How many dates it selects: `"single"` (the default) one, or `"range"` a start and an end, with an input for each. |
| `value` | `date \| Sequence[date \| str] \| str` | The selected value: an ISO date such as `"2026-10-16"`, `[start, end]` in range mode, or None. Pass it to control the date picker, with `on_value_change`. |
| `default_value` | `date \| Sequence[date \| str] \| str` | The value it starts with, when uncontrolled, and goes back to when its form resets. |
| `open` | `bool` | Whether the popup is open. Pass it to control the popup, with `on_open_change`. |
| `default_open` | `bool` | Whether the popup starts open, when uncontrolled. |
| `close_on_select` | `bool` | Whether picking a date, a range's end, or a preset closes the popup. Defaults to True. |
| `presentation` | `"auto" \| "popover" \| "sheet"` | How the popup presents: `"popover"` (the default), `"sheet"` up from the bottom of the screen, or `"auto"` a sheet on small touch screens. |
| `dismissible` | `bool` | Whether Escape, an outside press or focus leaving can close the popup. Pass False while a choice is unfinished, and explain in `on_dismiss_attempt`. |
| `name` | `str` | The name the date submits under, as an ISO date. In range mode both ends submit under it unless `start_name` and `end_name` are set. |
| `start_name` | `str` | The name a range's start submits under. |
| `end_name` | `str` | The name a range's end submits under. |
| `form` | `str` | The id of the form it belongs to, when it isn't inside it. |
| `required` | `bool` | Whether a date must be entered before its form submits. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field, as a text field's: `"classic"`, `"surface"` (the default) or `"soft"`. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_month_change` | `str`, `ChangeDetails` | Fires when the months shown change: with the first month, like `"2026-11"`, and the reason (`"previous-press"`, `"next-press"`, `"list-navigation"`, `"item-press"` or `"select-change"`). |
| `on_value_change` | `date \| Sequence \| str`, `ChangeDetails` | Fires when a date is picked, a typed date is committed on Enter or blur, a preset or Clear is pressed, or the form resets: with the new value and the reason (`"item-press"`, `"input-commit"`, `"preset-press"`, `"clear-press"`, `"reset"`). A range changes once both ends are set. |
| `on_open_change` | `bool`, `ChangeDetails` | Fires when the popup opens or closes: with whether it opens and the reason (`"trigger-press"`, `"item-press"`, `"outside-press"`, `"escape-key"`, `"focus-out"` and others). |
| `on_open_change_complete` | `bool` | Fires once the popup has finished opening or closing, after any animation. |
| `on_dismiss_attempt` | `str` | Fires when `dismissible=False` refused a dismissal made on purpose, with its reason. |

Styling hooks:

- Selector: `[data-slot="date-picker"]`
- `data-mode` (`single`, `range`): How the date picker selects.
- `data-open`: Present while the popup is open.
- `data-closed`: Present while the popup is closed, including while it animates out.
- `data-readonly`: Present when the date can be seen but not changed.
- `data-disabled`: Present when the date picker is disabled.
- `data-invalid`: Present when an input holds text that isn't a date, or a date that can't be picked.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[data-invalid]`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.date_picker.root

A text field to type a date in, and a calendar in a popup to choose one from.

- Renders: UI SDK's `DatePicker` `[data-slot="date-picker"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DatePicker` `[data-slot="date-picker"]`.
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
| `mode` | `"range" \| "single"` | How many dates it selects: `"single"` (the default) one, or `"range"` a start and an end, with an input for each. |
| `value` | `date \| Sequence[date \| str] \| str` | The selected value: an ISO date such as `"2026-10-16"`, `[start, end]` in range mode, or None. Pass it to control the date picker, with `on_value_change`. |
| `default_value` | `date \| Sequence[date \| str] \| str` | The value it starts with, when uncontrolled, and goes back to when its form resets. |
| `open` | `bool` | Whether the popup is open. Pass it to control the popup, with `on_open_change`. |
| `default_open` | `bool` | Whether the popup starts open, when uncontrolled. |
| `close_on_select` | `bool` | Whether picking a date, a range's end, or a preset closes the popup. Defaults to True. |
| `presentation` | `"auto" \| "popover" \| "sheet"` | How the popup presents: `"popover"` (the default), `"sheet"` up from the bottom of the screen, or `"auto"` a sheet on small touch screens. |
| `dismissible` | `bool` | Whether Escape, an outside press or focus leaving can close the popup. Pass False while a choice is unfinished, and explain in `on_dismiss_attempt`. |
| `name` | `str` | The name the date submits under, as an ISO date. In range mode both ends submit under it unless `start_name` and `end_name` are set. |
| `start_name` | `str` | The name a range's start submits under. |
| `end_name` | `str` | The name a range's end submits under. |
| `form` | `str` | The id of the form it belongs to, when it isn't inside it. |
| `required` | `bool` | Whether a date must be entered before its form submits. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field, as a text field's: `"classic"`, `"surface"` (the default) or `"soft"`. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_month_change` | `str`, `ChangeDetails` | Fires when the months shown change: with the first month, like `"2026-11"`, and the reason (`"previous-press"`, `"next-press"`, `"list-navigation"`, `"item-press"` or `"select-change"`). |
| `on_value_change` | `date \| Sequence \| str`, `ChangeDetails` | Fires when a date is picked, a typed date is committed on Enter or blur, a preset or Clear is pressed, or the form resets: with the new value and the reason (`"item-press"`, `"input-commit"`, `"preset-press"`, `"clear-press"`, `"reset"`). A range changes once both ends are set. |
| `on_open_change` | `bool`, `ChangeDetails` | Fires when the popup opens or closes: with whether it opens and the reason (`"trigger-press"`, `"item-press"`, `"outside-press"`, `"escape-key"`, `"focus-out"` and others). |
| `on_open_change_complete` | `bool` | Fires once the popup has finished opening or closing, after any animation. |
| `on_dismiss_attempt` | `str` | Fires when `dismissible=False` refused a dismissal made on purpose, with its reason. |

Styling hooks:

- Selector: `[data-slot="date-picker"]`
- `data-mode` (`single`, `range`): How the date picker selects.
- `data-open`: Present while the popup is open.
- `data-closed`: Present while the popup is closed, including while it animates out.
- `data-readonly`: Present when the date can be seen but not changed.
- `data-disabled`: Present when the date picker is disabled.
- `data-invalid`: Present when an input holds text that isn't a date, or a date that can't be picked.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[data-invalid]`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.date_picker.field

The box of a text field around the inputs and the buttons of a date picker.

- Renders: `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.date_picker.input

The text input a date is typed in, in the locale's format.

- Renders: UI SDK's `DatePickerInput` `[data-slot="date-picker-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DatePickerInput` `[data-slot="date-picker-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `end` | `bool` | Whether it's a range's end. The input without it holds the start, or the date. |
| `placeholder` | `str` | What the input shows while it is empty. |

Styling hooks:

- Selector: `[data-slot="date-picker-input"]`
- `data-disabled`: Present when the date picker is disabled.
- `data-invalid`: Present when an input holds text that isn't a date, or a date that can't be picked.
- rx.ui's own styles select it by `[data-invalid]`, `:disabled`, `:read-only`, `:placeholder-shown`, `:autofill`.

### rx.ui.date_picker.trigger

Opens and closes the calendar. Named by the chosen date.

- Renders: UI SDK's `DatePickerTrigger` `[data-slot="date-picker-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DatePickerTrigger` `[data-slot="date-picker-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="date-picker-trigger"]`
- `data-open`: Present while the popup is open.
- `data-closed`: Present while the popup is closed, including while it animates out.
- `data-disabled`: Present when the date picker is disabled.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `:active`, `[data-empty]`, `:focus-visible`.

### rx.ui.date_picker.clear

Clears the value and focuses the input. Hidden while there is nothing to clear.

- Renders: UI SDK's `DatePickerClear` `[data-slot="date-picker-clear"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DatePickerClear` `[data-slot="date-picker-clear"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="date-picker-clear"]`
- `data-empty`: Present when there's no date to clear.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `:active`, `[data-empty]`, `:focus-visible`.

### rx.ui.date_picker.hint

Describes the expected format to the input, like "MM/DD/YYYY".

- Renders: UI SDK's `DatePickerHint`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DatePickerHint`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.date_picker.content

The popup that holds the calendar.

- Renders: UI SDK's `DatePickerContent` `[data-slot="date-picker-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DatePickerContent` `[data-slot="date-picker-content"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | Which side of the input the popup opens on. Flips when there isn't room. |
| `align` | `"center" \| "end" \| "start"` | How the popup lines up with the input along that side. |
| `side_offset` | `int` | Gap between the input and the popup, in pixels. |
| `align_offset` | `int` | Shift along the input, in pixels. |
| `collision_padding` | `int` | Space to keep from the viewport edges, in pixels. |
| `arrow_padding` | `int` | Space to keep between an arrow and the popup's corners, in pixels. |
| `anchor` | `str` | A CSS selector of the element to place the popup against instead of the input, like the field around both inputs of a range. |
| `keep_mounted` | `bool` | Whether the popup stays in the page, hidden, while closed. |

Styling hooks:

- Selector: `[data-slot="date-picker-content"]`
- `data-open`: Present while the popup is open.
- `data-presentation` (`popover`, `sheet`): How the popup presents this time it's open.
- `data-closed`: Present while the popup is closed, including while it animates out.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while the popup animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the popup ended up, after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How the popup lines up with the input.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`.

### rx.ui.date_picker.preset

Chooses its value and closes the popup. Selected while its value is the one chosen.

- Renders: UI SDK's `DatePickerPreset` `[data-slot="date-picker-preset"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DatePickerPreset` `[data-slot="date-picker-preset"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `date \| Sequence[date \| str] \| str` | The value it selects: an ISO date, or `[start, end]` in range mode. |

Styling hooks:

- Selector: `[data-slot="date-picker-preset"]`
- `data-selected`: Present while the preset's value is the one selected.
- rx.ui's own styles select it by `[data-selected]`, `[data-disabled]`, `:hover`, `:focus-visible`.

### rx.ui.date_picker.presets

A row of presets below the calendar.

- Renders: `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.date_picker.previous

Shows the month before. Named "Previous month"; disabled at `min`.

- Renders: UI SDK's `CalendarPrevious` `[data-slot="calendar-previous"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarPrevious` `[data-slot="calendar-previous"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="calendar-previous"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `:active`, `:focus-visible`.

### rx.ui.date_picker.heading

Names the months shown, like "October 2026". Screen readers hear it change.

- Renders: UI SDK's `CalendarHeading`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarHeading`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.date_picker.next

Shows the month after. Named "Next month"; disabled at `max`.

- Renders: UI SDK's `CalendarNext` `[data-slot="calendar-next"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarNext` `[data-slot="calendar-next"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="calendar-next"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `:active`, `:focus-visible`.

### rx.ui.date_picker.month_select

A native select of the months, in the locale, that turns the first month shown.

- Renders: UI SDK's `CalendarMonthSelect` `[data-slot="calendar-month-select"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarMonthSelect` `[data-slot="calendar-month-select"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="calendar-month-select"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `:disabled`, `:hover`, `:focus-visible`.

### rx.ui.date_picker.year_select

A native select of the years from `min` to `max`, or 10 either side of the year shown.

- Renders: UI SDK's `CalendarYearSelect` `[data-slot="calendar-year-select"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarYearSelect` `[data-slot="calendar-year-select"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="calendar-year-select"]`
- `data-disabled`: Present on the root, grids and selects when the calendar is disabled, on a day that can't be picked, and on Previous or Next at `min` or `max`.
- rx.ui's own styles select it by `:disabled`, `:hover`, `:focus-visible`.

### rx.ui.date_picker.grid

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

### rx.ui.date_picker.weekdays

The header row of weekday names: a weekday for each column.

- Renders: UI SDK's `CalendarWeekdays`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarWeekdays`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.date_picker.weekday

A weekday's column header, which shows its name in `weekday_format`.

- Renders: UI SDK's `CalendarWeekday`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarWeekday`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `index` | `int` | The column, from 0. Inside `rx.ui.calendar.weekdays` it is the column the weekday is rendered for. |

### rx.ui.date_picker.weeks

The weeks of the grid's month, a row each, with a day in each cell.

- Renders: UI SDK's `CalendarWeeks`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CalendarWeeks`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.date_picker.day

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
