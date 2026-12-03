# rx.ui.flex

Component for creating flex layouts.

Human docs, with live demos: https://reflex.dev/docs/library/layout/flex/ui/

## Example

```python
rx.ui.flex(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    spacing="2",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.flex` | `<div>` |   |

## API Reference

### rx.ui.flex

Component for creating flex layouts.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `direction` | `Responsive["column" \| "column-reverse" \| "row" \| "row-reverse"]` | How child items are laid out: "row" \| "column" \| "row-reverse" \| "column-reverse" |
| `align` | `Responsive["baseline" \| "center" \| "end" \| "start" \| "stretch"]` | Alignment of children along the main axis: "start" \| "center" \| "end" \| "baseline" \| "stretch" |
| `justify` | `Responsive["between" \| "center" \| "end" \| "start"]` | Alignment of children along the cross axis: "start" \| "center" \| "end" \| "between" |
| `wrap` | `Responsive["nowrap" \| "wrap" \| "wrap-reverse"]` | Whether children should wrap when they reach the end of their container: "nowrap" \| "wrap" \| "wrap-reverse" |
| `spacing` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Gap between children: "0" - "9" |
