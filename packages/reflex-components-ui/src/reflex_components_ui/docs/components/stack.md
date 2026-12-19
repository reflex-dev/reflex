# rx.ui.stack

A stack component.

Human docs, with live demos: https://reflex.dev/docs/library/layout/stack/ui/

## Example

```python
rx.ui.flex(
    rx.ui.vstack(rx.ui.badge("One"), rx.ui.badge("Two"), rx.ui.badge("Three")),
    rx.ui.hstack(rx.ui.badge("One"), rx.ui.badge("Two"), rx.ui.badge("Three")),
    rx.ui.stack(rx.ui.badge("One"), rx.ui.badge("Two"), direction="row-reverse"),
    spacing="6",
    align="start",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.stack` | `<div>` |   |

## API Reference

### rx.ui.stack

A stack component.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `direction` | `Responsive["column" \| "column-reverse" \| "row" \| "row-reverse"]` | How child items are laid out: "row" \| "column" \| "row-reverse" \| "column-reverse" |
| `align` | `Responsive["baseline" \| "center" \| "end" \| "start" \| "stretch"]` | The alignment of the stack items. |
| `justify` | `Responsive["between" \| "center" \| "end" \| "start"]` | Alignment of children along the cross axis: "start" \| "center" \| "end" \| "between" |
| `wrap` | `Responsive["nowrap" \| "wrap" \| "wrap-reverse"]` | Whether children should wrap when they reach the end of their container: "nowrap" \| "wrap" \| "wrap-reverse" |
| `spacing` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | The spacing between each stack item. |
