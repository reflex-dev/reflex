# rx.ui.center

A center component.

Human docs, with live demos: https://reflex.dev/docs/library/layout/center/ui/

## Example

```python
rx.ui.center(
    rx.ui.text("Hello World!"),
    style={
        "height": "120px",
        "border_radius": rx.ui.tokens.radius[3],
        "background_color": rx.ui.tokens.accent[3],
    },
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.center` | `<div>` |   |

## API Reference

### rx.ui.center

A center component.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `direction` | `Responsive["row" \| "column" \| "row-reverse" \| "column-reverse"]` | How child items are laid out: "row" \| "column" \| "row-reverse" \| "column-reverse" |
| `align` | `Responsive["start" \| "center" \| "end" \| "baseline" \| "stretch"]` | Alignment of children along the main axis: "start" \| "center" \| "end" \| "baseline" \| "stretch" |
| `justify` | `Responsive["start" \| "center" \| "end" \| "between"]` | Alignment of children along the cross axis: "start" \| "center" \| "end" \| "between" |
| `wrap` | `Responsive["nowrap" \| "wrap" \| "wrap-reverse"]` | Whether children should wrap when they reach the end of their container: "nowrap" \| "wrap" \| "wrap-reverse" |
| `spacing` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Gap between children: "0" - "9" |
