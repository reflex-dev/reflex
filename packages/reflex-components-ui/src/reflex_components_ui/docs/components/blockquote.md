# rx.ui.blockquote

A block level extended quotation.

Human docs, with live demos: https://reflex.dev/docs/library/typography/blockquote/ui/

## Example

```python
rx.ui.blockquote("Perfect typography is certainly the most elusive of all arts.")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.blockquote` | `<blockquote>` |   |

## API Reference

### rx.ui.blockquote

A block level extended quotation.

- Renders: `<blockquote>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<blockquote>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `cite` | `str` | Define the title of a work. |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Text size: "1" - "9" |
| `weight` | `Responsive["bold" \| "light" \| "medium" \| "regular"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the Theme. |
| `high_contrast` | `bool` | Whether to render the text with higher contrast color |
