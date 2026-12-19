# rx.ui.visually_hidden

Content a screen reader reads that the page does not show.

Human docs, with live demos: https://reflex.dev/docs/library/other/visually_hidden/ui/

## Example

```python
rx.ui.icon_button(
    rx.icon("trash-2"),
    rx.ui.visually_hidden("Delete the file"),
    color_scheme="red",
    variant="soft",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.visually_hidden` | `<span>` |   |

## API Reference

### rx.ui.visually_hidden

Content a screen reader reads that the page does not show.

- Renders: `<span>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<span>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
