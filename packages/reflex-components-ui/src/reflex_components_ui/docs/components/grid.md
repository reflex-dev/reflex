# rx.ui.grid

Component for creating grid layouts.

Human docs, with live demos: https://reflex.dev/docs/library/layout/grid/ui/

## Example

```python
rx.ui.grid(
    *[rx.ui.card(f"Card {i}") for i in range(1, 7)],
    columns="3",
    spacing="3",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.grid` | `<div>` |   |

## API Reference

### rx.ui.grid

Component for creating grid layouts.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `columns` | `Responsive[str]` | Number of columns |
| `rows` | `Responsive[str]` | Number of rows |
| `flow` | `Responsive["row" \| "column" \| "dense" \| "row-dense" \| "column-dense"]` | How the grid items are laid out: "row" \| "column" \| "dense" \| "row-dense" \| "column-dense" |
| `align` | `Responsive["start" \| "center" \| "end" \| "baseline" \| "stretch"]` | Alignment of children along the main axis: "start" \| "center" \| "end" \| "baseline" \| "stretch" |
| `justify` | `Responsive["start" \| "center" \| "end" \| "between"]` | Alignment of children along the cross axis: "start" \| "center" \| "end" \| "between" |
| `spacing` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Gap between children: "0" - "9" |
| `spacing_x` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Gap between children horizontal: "0" - "9" |
| `spacing_y` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Gap between children vertical: "0" - "9" |
