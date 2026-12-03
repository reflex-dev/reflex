# rx.ui.time_input

A time of day typed one part at a time, on the clock of the locale.

Human docs, with live demos: https://reflex.dev/docs/library/forms/time_input/ui/

## Example

```python
rx.ui.time_input(default_value="09:30", aria_label="Meeting time")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.time_input` | UI SDK's `TimeInput` `[data-slot="time-input"]` |   |
| `rx.ui.time_input.root` | UI SDK's `TimeInput` `[data-slot="time-input"]` |   |
| `rx.ui.time_input.segment` | UI SDK's `TimeInputSegment` `[data-slot="time-input-segment"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.time_input`, `rx.ui.time_input.root` | `date \| str \| time`, `ChangeDetails` | Fires once every segment holds something, with the ISO value, and again with None when one is emptied; and the reason (`"input-change"`, `"step-key"`, `"paste"`, `"reset"`, `"restore"`). |

## API Reference

### rx.ui.time_input

A time of day typed one part at a time, on the clock of the locale.

- Renders: UI SDK's `TimeInput` `[data-slot="time-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimeInput` `[data-slot="time-input"]`.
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
| `value` | `str \| time` | The value: a time like `"14:30"`, or `"14:30:15"` with seconds, or None. Pass it to control the input, with `on_value_change`. |
| `default_value` | `str \| time` | The value it starts with, when uncontrolled, and goes back to when its form resets. |
| `granularity` | `"hour" \| "minute" \| "second"` | The smallest unit it shows: `"hour"`, `"minute"` (the default) or `"second"`. |
| `min` | `str \| time` | The earliest time, like `"09:00"`. A time before it is invalid. |
| `max` | `str \| time` | The latest time, like `"17:30"`. A time after it is invalid. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `date \| str \| time`, `ChangeDetails` | Fires once every segment holds something, with the ISO value, and again with None when one is emptied; and the reason (`"input-change"`, `"step-key"`, `"paste"`, `"reset"`, `"restore"`). |

Styling hooks:

- Selector: `[data-slot="time-input"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-invalid`: Present while the time is before `min` or after `max`.
- `data-empty`: Present while every segment is empty.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[data-invalid]`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.time_input.root

A time of day typed one part at a time, on the clock of the locale.

- Renders: UI SDK's `TimeInput` `[data-slot="time-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimeInput` `[data-slot="time-input"]`.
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
| `value` | `str \| time` | The value: a time like `"14:30"`, or `"14:30:15"` with seconds, or None. Pass it to control the input, with `on_value_change`. |
| `default_value` | `str \| time` | The value it starts with, when uncontrolled, and goes back to when its form resets. |
| `granularity` | `"hour" \| "minute" \| "second"` | The smallest unit it shows: `"hour"`, `"minute"` (the default) or `"second"`. |
| `min` | `str \| time` | The earliest time, like `"09:00"`. A time before it is invalid. |
| `max` | `str \| time` | The latest time, like `"17:30"`. A time after it is invalid. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `date \| str \| time`, `ChangeDetails` | Fires once every segment holds something, with the ISO value, and again with None when one is emptied; and the reason (`"input-change"`, `"step-key"`, `"paste"`, `"reset"`, `"restore"`). |

Styling hooks:

- Selector: `[data-slot="time-input"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-invalid`: Present while the time is before `min` or after `max`.
- `data-empty`: Present while every segment is empty.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[data-invalid]`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.time_input.segment

A part of the time: a small input, or the text between two of them.

- Renders: UI SDK's `TimeInputSegment` `[data-slot="time-input-segment"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimeInputSegment` `[data-slot="time-input-segment"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `segment` | `Mapping[str, Any]` | The segment it shows. Inside its input it is the segment it is rendered for, so you don't pass it. |

Styling hooks:

- Selector: `[data-slot="time-input-segment"]`
- `data-type` (`hour`, `minute`, `second`, `dayPeriod`, `literal`): The segment's unit, or `literal` for the text between segments.
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-invalid`: Present while the time is before `min` or after `max`.
- `data-empty`: Present while the segment is empty. It shows its placeholder.
- rx.ui's own styles select it by `:focus`, `[data-type='literal']`, `[data-empty]`, `[data-disabled]`, `[data-readonly]`, `[data-type='year']`, `[data-type='dayPeriod']`.
