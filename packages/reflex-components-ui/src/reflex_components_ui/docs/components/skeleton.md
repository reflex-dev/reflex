# rx.ui.skeleton

Skeleton component.

Human docs, with live demos: https://reflex.dev/docs/library/other/skeleton/ui/

## Example

```python
rx.ui.flex(
    rx.ui.skeleton(rx.ui.button("Loading"), loading=True),
    rx.ui.skeleton(rx.ui.button("Loaded"), loading=False),
    rx.ui.skeleton(style={"width": "120px", "height": "24px"}),
    spacing="3",
    align="center",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.skeleton` | `<span>` |   |

## API Reference

### rx.ui.skeleton

Skeleton component.

- Renders: `<span>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<span>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `loading` | `bool` | If set, show an rx.spinner instead of the component children. |
| `width` | `Responsive[str]` | The width of the skeleton |
| `min_width` | `Responsive[str]` | The minimum width of the skeleton |
| `max_width` | `Responsive[str]` | The maximum width of the skeleton |
| `height` | `Responsive[str]` | The height of the skeleton |
| `min_height` | `Responsive[str]` | The minimum height of the skeleton |
| `max_height` | `Responsive[str]` | The maximum height of the skeleton |
