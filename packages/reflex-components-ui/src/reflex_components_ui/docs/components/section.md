# rx.ui.section

Denotes a section of page content.

Human docs, with live demos: https://reflex.dev/docs/library/layout/section/ui/

## Example

```python
rx.ui.box(
    rx.ui.section(
        rx.ui.heading("First", size="4", as_="h3"),
        rx.ui.text("A section of size 1."),
        size="1",
    ),
    rx.ui.section(
        rx.ui.heading("Second", size="4", as_="h3"),
        rx.ui.text("A section of size 2, with more space."),
        size="2",
        style={"background_color": rx.ui.tokens.gray[3]},
    ),
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.section` | `<section>` |   |

## API Reference

### rx.ui.section

Denotes a section of page content.

- Renders: `<section>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<section>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the section: "1" - "3" (default "2") |
