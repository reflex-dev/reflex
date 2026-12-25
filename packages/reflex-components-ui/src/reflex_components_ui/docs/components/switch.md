# rx.ui.switch

A toggle switch alternative to the checkbox.

Human docs, with live demos: https://reflex.dev/docs/library/forms/switch/ui/

## Example

```python
class UISwitchState(rx.State):
    on: bool = True

    @rx.event
    def set_on(self, value: bool):
        self.on = value


def ui_switch_example():
    return rx.ui.flex(
        rx.ui.switch(checked=UISwitchState.on, on_change=UISwitchState.set_on),
        rx.ui.badge(rx.cond(UISwitchState.on, "On", "Off")),
        spacing="3",
        align="center",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.switch` | `<input>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.switch` | `bool`, `ChangeDetails` | Fired when the value of the switch changes |

## API Reference

### rx.ui.switch

A toggle switch alternative to the checkbox.

- Renders: `<input>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<input>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `default_checked` | `bool` | Whether the switch is checked by default |
| `checked` | `bool` | Whether the switch is checked |
| `disabled` | `bool` | If true, prevent the user from interacting with the switch |
| `required` | `bool` | If true, the user must interact with the switch to submit the form |
| `name` | `str` | The name of the switch (when submitting a form) |
| `value` | `str` | The value associated with the "on" position |
| `size` | `Responsive["1" \| "2" \| "3"]` | Switch size "1" - "4" |
| `variant` | `"classic" \| "soft" \| "surface"` | Variant of switch: "classic" \| "surface" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for switch |
| `high_contrast` | `bool` | Whether to render the switch with higher contrast color against background |
| `radius` | `"full" \| "none" \| "small"` | Override theme radius for switch: "none" \| "small" \| "full" |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `bool`, `ChangeDetails` | Fired when the value of the switch changes |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `:checked`, `:active`, `:focus-visible`.
