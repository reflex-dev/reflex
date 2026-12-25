# rx.ui.spinner

A spinner component.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/spinner/ui/

## Example

```python
rx.ui.flex(
    rx.ui.spinner(size="1"),
    rx.ui.spinner(size="2"),
    rx.ui.spinner(size="3"),
    spacing="4",
    align="center",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.spinner` | `<span>` |   |

## API Reference

### rx.ui.spinner

A spinner component.

- Renders: `<span>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<span>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `loading` | `bool` | If set, show an rx.spinner instead of the component children. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the spinner. |
