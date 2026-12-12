# rx.ui.heading

A heading: an ``h1``, or the level ``as_`` names.

Human docs, with live demos: https://reflex.dev/docs/library/typography/heading/ui/

## Example

```python
rx.ui.heading("The quick brown fox jumps over the lazy dog.", as_="h2")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.heading` | `<h1>` |   |

## API Reference

### rx.ui.heading

A heading: an ``h1``, or the level ``as_`` names.

- Renders: `<h1>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<h1>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |
| `as_` | `str` | Change the default rendered element into a semantically appropriate alternative (cannot be used with asChild) |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Text size: "1" - "9" |
| `weight` | `Responsive["bold" \| "light" \| "medium" \| "regular"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `align` | `Responsive["center" \| "left" \| "right"]` | Alignment of text in element: "left" \| "center" \| "right" |
| `trim` | `Responsive["both" \| "end" \| "normal" \| "start"]` | Removes the leading trim space: "normal" \| "start" \| "end" \| "both" |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the Theme. |
| `high_contrast` | `bool` | Whether to render the text with higher contrast color |
