# rx.ui.container

Constrains the maximum width of page content.

Human docs, with live demos: https://reflex.dev/docs/library/layout/container/ui/

## Example

```python
rx.ui.box(
    rx.ui.container(
        rx.ui.card("This content is constrained to a max width of 448px."),
        size="1",
    ),
    style={"background_color": rx.ui.tokens.gray[3], "width": "100%"},
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.container` | `<div>` |   |

## API Reference

### rx.ui.container

Constrains the maximum width of page content.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the container: "1" - "4" (default "3") |
