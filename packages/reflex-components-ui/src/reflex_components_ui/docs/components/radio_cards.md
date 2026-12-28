# rx.ui.radio_cards

Root element for RadioCards component.

Human docs, with live demos: https://reflex.dev/docs/library/forms/radio_group/ui/

## Example

```python
rx.ui.radio_cards.root(
    rx.ui.radio_cards.item(rx.ui.text("8-core CPU", weight="bold"), value="1"),
    rx.ui.radio_cards.item(rx.ui.text("6-core CPU", weight="bold"), value="2"),
    rx.ui.radio_cards.item(rx.ui.text("4-core CPU", weight="bold"), value="3"),
    default_value="1",
    columns=rx.breakpoints(initial="1", sm="3"),
    aria_label="Processor",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.radio_cards.root` | `<div>` |   |
| `rx.ui.radio_cards.item` | `<label>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.radio_cards.root` | `str`, `ChangeDetails` | Event handler called when the value changes. |

## API Reference

### rx.ui.radio_cards.root

Root element for RadioCards component.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `aria_label` | `str` | The name of the group for assistive technology, where no visible label names it. |
| `aria_labelledby` | `str` | The id of the element whose text names the group, such as its heading. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the checkbox cards: "1" \| "2" \| "3" |
| `variant` | `"classic" \| "surface"` | Variant of button: "classic" \| "surface" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `high_contrast` | `bool` | Uses a higher contrast color for the component. |
| `columns` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9" \| str]` | The number of columns: |
| `gap` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9" \| str]` | The gap between the checkbox cards: |
| `default_value` | `str` |   |
| `value` | `str` | The controlled value of the radio item to check. Should be used in conjunction with onValueChange. |
| `name` | `str` | The name of the group. Submitted with its owning form as part of a name/value pair. |
| `disabled` | `bool` | When true, prevents the user from interacting with radio items. |
| `required` | `bool` | When true, indicates that the user must check a radio item before the owning form can be submitted. |
| `orientation` | `"horizontal" \| "undefined" \| "vertical"` | The orientation of the component. |
| `loop` | `bool` | When true, keyboard navigation will loop from last item to first, and vice versa. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Event handler called when the value changes. |

### rx.ui.radio_cards.item

Item element for RadioCards component.

- Renders: `<label>`.
- Attributes: `aria_label`, `id`, `custom_attrs`, `on_click` → `<input>`. `class_name`, `style` → `<label>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value given as data when submitted with a name. |
| `disabled` | `bool` | When true, prevents the user from interacting with the radio item. |
| `required` | `bool` | When true, indicates that the user must check the radio item before the owning form can be submitted. |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `:checked`, `:focus-visible`, `:hover`.
