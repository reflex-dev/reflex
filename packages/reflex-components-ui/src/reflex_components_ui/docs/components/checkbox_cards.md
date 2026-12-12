# rx.ui.checkbox_cards

Root element for a CheckboxCards component.

Human docs, with live demos: https://reflex.dev/docs/library/forms/checkbox/ui/

## Example

```python
rx.ui.checkbox_cards.root(
    rx.ui.checkbox_cards.item(rx.ui.text("8-core CPU", weight="bold"), value="cpu"),
    rx.ui.checkbox_cards.item(rx.ui.text("32 GB RAM", weight="bold"), value="ram"),
    rx.ui.checkbox_cards.item(rx.ui.text("1 TB SSD", weight="bold"), value="ssd"),
    default_value=["cpu"],
    columns=rx.breakpoints(initial="1", sm="3"),
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.checkbox_cards.root` | `<div>` |   |
| `rx.ui.checkbox_cards.item` | `<label>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.checkbox_cards.root` | `list[str]`, `ChangeDetails` | Fired when the set of checked cards changes. |

## API Reference

### rx.ui.checkbox_cards.root

Root element for a CheckboxCards component.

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
| `default_value` | `Sequence[str]` | determines which cards, if any, are checked by default. |
| `value` | `Sequence[str]` | The controlled value of the checked cards. Should be used in conjunction with on_value_change. |
| `name` | `str` | The name of the group. Submitted with its owning form as part of a name/value pair. |
| `disabled` | `bool` | Whether the checkbox cards group is disabled |
| `required` | `bool` | When true, every card in the group must be checked before the owning form can be submitted. |
| `orientation` | `"horizontal" \| "vertical"` | The orientation of the component. |
| `loop` | `bool` | When true, keyboard navigation will loop from last item to first, and vice versa. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[str]`, `ChangeDetails` | Fired when the set of checked cards changes. |

### rx.ui.checkbox_cards.item

An item in the CheckboxCards component.

- Renders: `<label>`.
- Attributes: `aria_label`, `id`, `custom_attrs`, `on_click` → `<input>`. `class_name`, `style` → `<label>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value given as data when submitted with a name. |
| `disabled` | `bool` | When true, prevents the user from interacting with the checkbox item. |
| `required` | `bool` | When true, indicates that the user must check the checkbox item before the owning form can be submitted. |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `:focus-visible`, `:active`, `:hover`.
