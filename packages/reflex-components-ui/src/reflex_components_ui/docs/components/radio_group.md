# rx.ui.radio_group

A set of interactive radio buttons where only one can be selected at a time.

Same component: `rx.ui.radio`.

Human docs, with live demos: https://reflex.dev/docs/library/forms/radio_group/ui/

## Example

```python
class UIRadioState(rx.State):
    choice: str = "1"

    @rx.event
    def set_choice(self, value: str):
        self.choice = value


def ui_radio_example():
    return rx.ui.flex(
        rx.ui.radio_group(
            ["1", "2", "3"],
            value=UIRadioState.choice,
            on_change=UIRadioState.set_choice,
            direction="row",
        ),
        rx.ui.badge(UIRadioState.choice),
        spacing="3",
        align="center",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.radio_group` | `<div>` |   |
| `rx.ui.radio_group.root` | `<div>` |   |
| `rx.ui.radio_group.item` | `<input>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.radio_group`, `rx.ui.radio_group.root` | `str`, `ChangeDetails` | Fired when the value of the radio group changes. |

## API Reference

### rx.ui.radio_group

High level wrapper for the RadioGroup component.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `items` | `Sequence[str]` | The items of the radio group. |
| `direction` | `"column" \| "column-reverse" \| "row" \| "row-reverse"` | The direction of the radio group. |
| `spacing` | `"0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"` | The gap between the items of the radio group. |
| `size` | `"1" \| "2" \| "3"` | The size of the radio group. |
| `variant` | `"classic" \| "soft" \| "surface"` | The variant of the radio group |
| `color_scheme` | `AccentColor` | The color of the radio group |
| `high_contrast` | `bool` | Whether to render the radio group with higher contrast color against background |
| `value` | `str` | The controlled value of the radio item to check. Should be used in conjunction with on_change. |
| `default_value` | `str` | The initial value of checked radio item. Should be used in conjunction with on_change. |
| `disabled` | `bool` | Whether the radio group is disabled |
| `name` | `str` | The name of the group. Submitted with its owning form as part of a name/value pair. |
| `required` | `bool` | Whether the radio group is required |
| `aria_label` | `str` | The name of the group for assistive technology, where no visible label names it. |
| `aria_labelledby` | `str` | The id of the element whose text names the group, such as its heading. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `str`, `ChangeDetails` | Fired when the value of the radio group changes. |

### rx.ui.radio_group.root

A set of interactive radio buttons where only one can be selected at a time.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `aria_label` | `str` | The name of the group for assistive technology, where no visible label names it. |
| `aria_labelledby` | `str` | The id of the element whose text names the group, such as its heading. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the radio group: "1" \| "2" \| "3" |
| `variant` | `"classic" \| "soft" \| "surface"` | The variant of the radio group |
| `color_scheme` | `AccentColor` | The color of the radio group |
| `high_contrast` | `bool` | Whether to render the radio group with higher contrast color against background |
| `value` | `str` | The controlled value of the radio item to check. Should be used in conjunction with on_change. |
| `default_value` | `str` | The initial value of checked radio item. Should be used in conjunction with on_change. |
| `disabled` | `bool` | Whether the radio group is disabled |
| `name` | `str` | The name of the group. Submitted with its owning form as part of a name/value pair. |
| `required` | `bool` | Whether the radio group is required |
| `direction` | `Responsive["column" \| "column-reverse" \| "row" \| "row-reverse"]` | How the items are laid out: "column" by default, or "row" \| "row-reverse" \| "column-reverse". |
| `spacing` | `Responsive["0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | The gap between the items: "0" - "9", "1" by default. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `str`, `ChangeDetails` | Fired when the value of the radio group changes. |

### rx.ui.radio_group.item

An item in the group that can be checked.

- Renders: `<input>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<input>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the radio item to check. Should be used in conjunction with on_change. |
| `disabled` | `bool` | When true, prevents the user from interacting with the radio item. |
| `required` | `bool` | When true, indicates that the user must check the radio item before the owning form can be submitted. |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `:focus-visible`, `:checked`.
