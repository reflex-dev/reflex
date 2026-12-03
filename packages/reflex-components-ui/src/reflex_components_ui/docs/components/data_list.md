# rx.ui.data_list

Root element for a DataList component.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/data_list/ui/

## Example

```python
rx.ui.data_list.root(
    rx.ui.data_list.item(
        rx.ui.data_list.label("Status"),
        rx.ui.data_list.value(
            rx.ui.badge("Authorized", variant="soft", color_scheme="jade")
        ),
        align="center",
    ),
    rx.ui.data_list.item(
        rx.ui.data_list.label("ID"),
        rx.ui.data_list.value(rx.ui.code("U-474747")),
    ),
    rx.ui.data_list.item(
        rx.ui.data_list.label("Name"),
        rx.ui.data_list.value("Vlad Moroz"),
        align="center",
    ),
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.data_list.root` | `<dl>` |   |
| `rx.ui.data_list.item` | `<div>` |   |
| `rx.ui.data_list.label` | `<dt>` |   |
| `rx.ui.data_list.value` | `<dd>` |   |

## API Reference

### rx.ui.data_list.root

Root element for a DataList component.

- Renders: `<dl>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<dl>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `orientation` | `Responsive["horizontal" \| "vertical"]` | The orientation of the data list item: "horizontal" \| "vertical" |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the data list item: "1" \| "2" \| "3" |
| `trim` | `Responsive["normal" \| "start" \| "end" \| "both"]` | Trims the leading whitespace from the start or end of the text. |

### rx.ui.data_list.item

An item in the DataList component.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `align` | `Responsive["start" \| "center" \| "end" \| "baseline" \| "stretch"]` | The alignment of the data list item within its container. |

### rx.ui.data_list.label

A label in the DataList component.

- Renders: `<dt>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<dt>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `width` | `Responsive[str]` | The width of the component |
| `min_width` | `Responsive[str]` | The minimum width of the component |
| `max_width` | `Responsive[str]` | The maximum width of the component |
| `color_scheme` | `AccentColor` | The color scheme for the DataList component. |

### rx.ui.data_list.value

A value in the DataList component.

- Renders: `<dd>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<dd>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
