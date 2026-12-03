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
| `rx.ui.checkbox` | `<label>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.checkbox` | `bool` | Fired when the checkbox is checked or unchecked. |

## API Reference

### rx.ui.checkbox

A checkbox component with a label.

- Renders: `<label>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<input>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `"1" \| "2" \| "3"` | The size of the checkbox "1" - "3". |
| `variant` | `"classic" \| "surface" \| "soft"` | Variant of checkbox: "classic" \| "surface" \| "soft" |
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
| `as_` | `"p" \| "label" \| "div" \| "span" \| "b" \| "i" \| "u" \| "abbr" \| "cite" \| "del" \| "em" \| "ins" \| "kbd" \| "mark" \| "s" \| "samp" \| "sub" \| "sup"` | Change the default rendered element into a semantically appropriate alternative (cannot be used with asChild) |
| `weight` | `Responsive["light" \| "regular" \| "medium" \| "bold"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `align` | `Responsive["left" \| "center" \| "right"]` | Alignment of text in element: "left" \| "center" \| "right" |
| `trim` | `Responsive["normal" \| "start" \| "end" \| "both"]` | Removes the leading trim space: "normal" \| "start" \| "end" \| "both" |
| `html_for` | `str` | The id of the control a label names, when as_ is "label". |
| `form` | `str` | Associates a label with a form (by id), when as_ is "label". |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `bool` | Fired when the checkbox is checked or unchecked. |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `:focus-visible`, `:checked`, `:indeterminate`, `:active`.
