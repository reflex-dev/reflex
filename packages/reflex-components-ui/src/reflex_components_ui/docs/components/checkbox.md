# rx.ui.checkbox

A checkbox component with a label.

Human docs, with live demos: https://reflex.dev/docs/library/forms/checkbox/ui/

## Example

```python
class UICheckboxState(rx.State):
    checked: bool = False

    @rx.event
    def set_checked(self, value: bool):
        self.checked = value


def ui_checkbox_example():
    return rx.ui.flex(
        rx.ui.checkbox(
            "Agree to terms",
            checked=UICheckboxState.checked,
            on_change=UICheckboxState.set_checked,
        ),
        rx.ui.badge(rx.cond(UICheckboxState.checked, "Checked", "Unchecked")),
        spacing="3",
        align="center",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.checkbox` | `<input>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.checkbox` | `bool`, `ChangeDetails` | Fired when the checkbox is checked or unchecked. |

## API Reference

### rx.ui.checkbox

A checkbox component with a label.

- Renders: `<input>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<input>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `"1" \| "2" \| "3"` | The size of the checkbox "1" - "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | Variant of checkbox: "classic" \| "surface" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for checkbox |
| `high_contrast` | `bool` | Whether to render the checkbox with higher contrast color against background |
| `default_checked` | `bool` | Whether the checkbox is checked by default |
| `checked` | `bool` | Whether the checkbox is checked |
| `disabled` | `bool` | Whether the checkbox is disabled |
| `required` | `bool` | Whether the checkbox is required |
| `name` | `str` | The name of the checkbox control when submitting the form. |
| `value` | `str` | The value of the checkbox control when submitting the form. |
| `text` | `str` | The text label for the checkbox. |
| `spacing` | `"0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"` | The gap between the checkbox and the label. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `bool`, `ChangeDetails` | Fired when the checkbox is checked or unchecked. |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `:focus-visible`, `:checked`, `:indeterminate`, `:active`.
