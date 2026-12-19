# rx.ui.box

A fundamental layout building block, based on `div` element.

Human docs, with live demos: https://reflex.dev/docs/library/layout/box/ui/

## Example

```python
rx.ui.box(
    "A box with a border and padding.",
    style={
        "padding": rx.ui.tokens.space[4],
        "border": f"1px solid {rx.ui.tokens.gray[6]}",
        "border_radius": rx.ui.tokens.radius[3],
        "background_color": rx.ui.tokens.accent[2],
    },
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.box` | `<div>` |   |

## API Reference

### rx.ui.box

A fundamental layout building block, based on `div` element.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
