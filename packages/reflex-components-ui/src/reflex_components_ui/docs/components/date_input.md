# rx.ui.date_input

A date typed one part at a time, in the order the locale writes it.

Human docs, with live demos: https://reflex.dev/docs/library/forms/date_input/ui/

## Example

```python
rx.ui.date_input(default_value="2026-11-02", aria_label="Start date")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.date_input` | UI SDK's `DateInput` `[data-slot="date-input"]` |   |
| `rx.ui.date_input.root` | UI SDK's `DateInput` `[data-slot="date-input"]` |   |
| `rx.ui.date_input.segment` | UI SDK's `DateInputSegment` `[data-slot="date-input-segment"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.date_input`, `rx.ui.date_input.root` | `date \| str \| time`, `ChangeDetails` | Fires once every segment holds something, with the ISO value, and again with None when one is emptied; and the reason (`"input-change"`, `"step-key"`, `"paste"`, `"reset"`, `"restore"`). |

## API Reference

### rx.ui.date_input

A date typed one part at a time, in the order the locale writes it.

- Renders: UI SDK's `DateInput` `[data-slot="date-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DateInput` `[data-slot="date-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `hour_cycle` | `12 \| 24` | A 12 or 24 hour clock for the time. Defaults to the locale's. |
| `locale` | `str` | The language whose order, separators and clock it shows. Defaults to the page's. |
| `disabled` | `bool` | Whether it can't be focused or used. |
| `read_only` | `bool` | Whether the value can be focused and seen but not changed. |
| `required` | `bool` | Whether a value must be entered before its form submits. |
| `name` | `str` | The name the value submits under, in its form. |
| `form` | `str` | The id of the form it belongs to, when it isn't inside it. |
| `debug` | `bool` | Logs every state change with its reason to the console, in development builds. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the box, as a text field's: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the box, as a text field's: `"classic"`, `"surface"` (the default) or `"soft"`. |
| `color_scheme` | `AccentColor` | The accent color of the box, its focus ring and the focused segment. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the box. |
| `value` | `date \| str` | The value: an ISO date like `"2026-11-02"`, with a time granularity a date and time like `"2026-11-02T14:30"`, or None. Pass it to control the input, with `on_value_change`. |
| `default_value` | `date \| str` | The value it starts with, when uncontrolled, and goes back to when its form resets. |
| `granularity` | `"day" \| "hour" \| "minute" \| "second"` | The smallest unit it shows: `"day"` (the default) a date, and `"hour"`, `"minute"` or `"second"` add the time. |
| `min` | `date \| str` | The earliest value, as an ISO date or date and time. A value before it is invalid. |
| `max` | `date \| str` | The latest value. A date alone takes any time that day. A value after it is invalid. |
| `unavailable` | `Mapping[str, Any] \| Sequence[Any] \| str` | Dates that can't be chosen, as in the calendar: an ISO date, `{"from": ..., "to": ...}`, `{"weekday": [0, 6]}`, `{"before": ...}`, `{"after": ...}`, or a list of these. A value on one is invalid. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `date \| str \| time`, `ChangeDetails` | Fires once every segment holds something, with the ISO value, and again with None when one is emptied; and the reason (`"input-change"`, `"step-key"`, `"paste"`, `"reset"`, `"restore"`). |

Styling hooks:

- Selector: `[data-slot="date-input"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-invalid`: Present while the date is before `min`, after `max` or unavailable.
- `data-empty`: Present while every segment is empty.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[data-invalid]`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.date_input.root

A date typed one part at a time, in the order the locale writes it.

- Renders: UI SDK's `DateInput` `[data-slot="date-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DateInput` `[data-slot="date-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `hour_cycle` | `12 \| 24` | A 12 or 24 hour clock for the time. Defaults to the locale's. |
| `locale` | `str` | The language whose order, separators and clock it shows. Defaults to the page's. |
| `disabled` | `bool` | Whether it can't be focused or used. |
| `read_only` | `bool` | Whether the value can be focused and seen but not changed. |
| `required` | `bool` | Whether a value must be entered before its form submits. |
| `name` | `str` | The name the value submits under, in its form. |
| `form` | `str` | The id of the form it belongs to, when it isn't inside it. |
| `debug` | `bool` | Logs every state change with its reason to the console, in development builds. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the box, as a text field's: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the box, as a text field's: `"classic"`, `"surface"` (the default) or `"soft"`. |
| `color_scheme` | `AccentColor` | The accent color of the box, its focus ring and the focused segment. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the box. |
| `value` | `date \| str` | The value: an ISO date like `"2026-11-02"`, with a time granularity a date and time like `"2026-11-02T14:30"`, or None. Pass it to control the input, with `on_value_change`. |
| `default_value` | `date \| str` | The value it starts with, when uncontrolled, and goes back to when its form resets. |
| `granularity` | `"day" \| "hour" \| "minute" \| "second"` | The smallest unit it shows: `"day"` (the default) a date, and `"hour"`, `"minute"` or `"second"` add the time. |
| `min` | `date \| str` | The earliest value, as an ISO date or date and time. A value before it is invalid. |
| `max` | `date \| str` | The latest value. A date alone takes any time that day. A value after it is invalid. |
| `unavailable` | `Mapping[str, Any] \| Sequence[Any] \| str` | Dates that can't be chosen, as in the calendar: an ISO date, `{"from": ..., "to": ...}`, `{"weekday": [0, 6]}`, `{"before": ...}`, `{"after": ...}`, or a list of these. A value on one is invalid. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `date \| str \| time`, `ChangeDetails` | Fires once every segment holds something, with the ISO value, and again with None when one is emptied; and the reason (`"input-change"`, `"step-key"`, `"paste"`, `"reset"`, `"restore"`). |

Styling hooks:

- Selector: `[data-slot="date-input"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-invalid`: Present while the date is before `min`, after `max` or unavailable.
- `data-empty`: Present while every segment is empty.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[data-invalid]`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.date_input.segment

A part of the date: a small input, or the text between two of them.

- Renders: UI SDK's `DateInputSegment` `[data-slot="date-input-segment"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DateInputSegment` `[data-slot="date-input-segment"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `segment` | `Mapping[str, Any]` | The segment it shows. Inside its input it is the segment it is rendered for, so you don't pass it. |

Styling hooks:

- Selector: `[data-slot="date-input-segment"]`
- `data-type` (`year`, `month`, `day`, `hour`, `minute`, `second`, `dayPeriod`, `literal`): The segment's unit, or `literal` for the text between segments.
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-invalid`: Present while the date is before `min`, after `max` or unavailable.
- `data-empty`: Present while the segment is empty. It shows its placeholder.
- rx.ui's own styles select it by `:focus`, `[data-type='literal']`, `[data-empty]`, `[data-disabled]`, `[data-readonly]`, `[data-type='year']`, `[data-type='dayPeriod']`.
