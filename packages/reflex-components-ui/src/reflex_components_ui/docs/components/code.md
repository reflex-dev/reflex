# rx.ui.code

Marks inline code, such as a name or a short command.

Human docs, with live demos: https://reflex.dev/docs/library/typography/code/ui/

## Example

```python
rx.ui.text("Install it with ", rx.ui.code("pip install 'reflex[ui]'"), ".")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.code` | `<code>` |   |

## API Reference

### rx.ui.code

Marks inline code, such as a name or a short command.

- Renders: `<code>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<code>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The visual variant to apply: "solid" \| "soft" \| "outline" \| "ghost" |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Text size: "1" - "9" |
| `weight` | `Responsive["bold" \| "light" \| "medium" \| "regular"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the Theme. |
| `high_contrast` | `bool` | Whether to render the text with higher contrast color |

Styling hooks:

- rx.ui's own styles select it by `:hover`.
