# rx.ui.theme

A block whose content follows a theme of its own.

Human docs, with live demos: https://reflex.dev/docs/library/other/theme/ui/

## Example

```python
rx.ui.flex(
    rx.ui.theme(
        rx.ui.button("Crimson, small radius"), accent_color="crimson", radius="small"
    ),
    rx.ui.theme(rx.ui.button("Teal, full radius"), accent_color="teal", radius="full"),
    rx.ui.theme(
        rx.ui.card(rx.ui.text("Dark"), style={"padding": "12px"}),
        appearance="dark",
    ),
    spacing="3",
    align="center",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.theme` | `<div>` |   |

## API Reference

### rx.ui.theme

A block whose content follows a theme of its own.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
