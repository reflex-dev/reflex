# rx.ui.aspect_ratio

Displays content with a desired ratio.

Human docs, with live demos: https://reflex.dev/docs/library/layout/aspect_ratio/ui/

## Example

```python
rx.ui.box(
    rx.ui.aspect_ratio(
        rx.ui.center(
            rx.ui.text("16 / 9"),
            style={
                "width": "100%",
                "height": "100%",
                "background_color": rx.ui.tokens.accent[4],
                "border_radius": rx.ui.tokens.radius[3],
            },
        ),
        ratio=16 / 9,
    ),
    style={"width": "320px"},
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.aspect_ratio` | `<div>` |   |

## API Reference

### rx.ui.aspect_ratio

Displays content with a desired ratio.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `ratio` | `float \| int` | The ratio of the width to the height of the element |
