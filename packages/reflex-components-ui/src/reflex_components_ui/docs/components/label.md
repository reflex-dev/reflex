# rx.ui.label

Names a control, and moves focus to it, checks it or clicks it on a press.

Human docs, with live demos: https://reflex.dev/docs/library/forms/label/ui/

## Example

```python
rx.ui.flex(
    rx.ui.label("Volume", html_for="volume"),
    rx.ui.slider(id="volume", default_value=75),
    direction="column",
    spacing="2",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.label` | UI SDK's `Label` |   |

## API Reference

### rx.ui.label

Names a control, and moves focus to it, checks it or clicks it on a press.

- Renders: UI SDK's `Label`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Label`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `html_for` | `str` | The id of the control the label names. Without it, the label names the control inside it. |
| `form` | `str` | Associates the label with a form (by id) |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the text: "1" \| "2" \| "3". Defaults to "2". |
| `weight` | `Responsive["bold" \| "light" \| "medium" \| "regular"]` | The weight of the text: "light" \| "regular" \| "medium" \| "bold". Defaults to "medium". |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the theme. |
| `high_contrast` | `bool` | Whether to print the text in the high contrast color of its accent. |
