# rx.ui.separator

Visually or semantically separates content.

Same component: `rx.ui.divider`.

Human docs, with live demos: https://reflex.dev/docs/library/layout/separator/ui/

## Example

```python
rx.ui.flex(
    rx.ui.text("Above"),
    rx.ui.separator(size="4"),
    rx.ui.text("Below"),
    direction="column",
    spacing="3",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.separator` | `<span>` |   |

## API Reference

### rx.ui.separator

Visually or semantically separates content.

- Renders: `<span>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<span>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the separator: "1" \| "2" \| "3" \| "4" |
| `color_scheme` | `AccentColor` | The color of the separator |
| `orientation` | `Responsive["horizontal" \| "vertical"]` | The orientation of the separator. |
| `decorative` | `bool` | When true, signifies that it is purely visual, carries no semantic meaning, and ensures it is not present in the accessibility tree. |
