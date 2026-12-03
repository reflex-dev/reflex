# rx.ui.meter

A measurement within a known range, such as the storage used of a quota.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/meter/ui/

## Example

```python
rx.ui.meter(value=68, label="Storage used", width="100%")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.meter` | UI SDK's `Meter` |   |
| `rx.ui.meter.root` | UI SDK's `Meter` |   |
| `rx.ui.meter.label` | UI SDK's `MeterLabel` |   |
| `rx.ui.meter.value` | UI SDK's `MeterValue` |   |
| `rx.ui.meter.track` | UI SDK's `MeterTrack` |   |
| `rx.ui.meter.indicator` | UI SDK's `MeterIndicator` |   |

## API Reference

### rx.ui.meter

A meter with its label, its value and its track.

- Renders: UI SDK's `Meter`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Meter`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the track and of the text above it: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the track: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The color of the indicator. |
| `high_contrast` | `bool` | Whether the indicator is drawn in the darkest step of its color. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the track: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `float \| int` | The reading, between `min` and `max`. Outside them, the fill and the percentage are clamped. |
| `min` | `float \| int` | The lowest value. 0 by default. |
| `max` | `float \| int` | The highest value. 100 by default. |
| `format` | `Mapping[str, Any]` | How the value reads, for screen readers and the value part: the options of `Intl.NumberFormat`, such as `{"style": "unit", "unit": "gigabyte"}`. A percent style, the default, says where the value sits between `min` and `max`. |
| `locale` | `str` | The locale the value is formatted in. The page's `lang` by default, or the browser's language without one. |
| `value_label` | `str` | What screen readers say for the value, when the formatted value says too little: "{value}", "{formatted}", "{percent}", "{min}" and "{max}" are replaced, as in "{value} of {max} files". |
| `label` | `str` | The visible name of the meter. Without one, give it an `aria_label`. |

### rx.ui.meter.root

A measurement within a known range, such as the storage used of a quota.

- Renders: UI SDK's `Meter`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Meter`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the track and of the text above it: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the track: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The color of the indicator. |
| `high_contrast` | `bool` | Whether the indicator is drawn in the darkest step of its color. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the track: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `float \| int` | The reading, between `min` and `max`. Outside them, the fill and the percentage are clamped. |
| `min` | `float \| int` | The lowest value. 0 by default. |
| `max` | `float \| int` | The highest value. 100 by default. |
| `format` | `Mapping[str, Any]` | How the value reads, for screen readers and the value part: the options of `Intl.NumberFormat`, such as `{"style": "unit", "unit": "gigabyte"}`. A percent style, the default, says where the value sits between `min` and `max`. |
| `locale` | `str` | The locale the value is formatted in. The page's `lang` by default, or the browser's language without one. |
| `value_label` | `str` | What screen readers say for the value, when the formatted value says too little: "{value}", "{formatted}", "{percent}", "{min}" and "{max}" are replaced, as in "{value} of {max} files". |

### rx.ui.meter.label

The visible name of the meter, which UI SDK points the meter at.

- Renders: UI SDK's `MeterLabel`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MeterLabel`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.meter.value

The formatted value, such as "68%": hidden from screen readers, which read the meter's own.

- Renders: UI SDK's `MeterValue`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MeterValue`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.meter.track

The bar the indicator fills.

- Renders: UI SDK's `MeterTrack`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MeterTrack`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.meter.indicator

The filled part of the track, as wide as the value.

- Renders: UI SDK's `MeterIndicator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MeterIndicator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
