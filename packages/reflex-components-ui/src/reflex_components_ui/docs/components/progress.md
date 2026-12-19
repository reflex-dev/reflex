# rx.ui.progress

A progress bar component.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/progress/ui/

## Example

```python
rx.ui.progress(value=50)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.progress` | `<div>` |   |

## API Reference

### rx.ui.progress

A progress bar component.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `int` | The value of the progress bar: 0 to max (default 100) |
| `max` | `int` | The maximum progress value. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the progress bar: "1" \| "2" \| "3" |
| `variant` | `"classic" \| "soft" \| "surface"` | The variant of the progress bar: "classic" \| "surface" \| "soft" |
| `color_scheme` | `AccentColor` | The color theme of the progress bar |
| `high_contrast` | `bool` | Whether to render the progress bar with higher contrast color against background |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | Override theme radius for progress bar: "none" \| "small" \| "medium" \| "large" \| "full" |
| `duration` | `str` | The duration of the progress bar animation. Once the duration times out, the progress bar will start an indeterminate animation. |
| `fill_color` | `str` | The color of the progress bar fill animation. |

Styling hooks:

- rx.ui's own styles select it by `[data-state='indeterminate']`.
