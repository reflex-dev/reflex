# rx.ui.segmented_control

Root element for a SegmentedControl component.

Human docs, with live demos: https://reflex.dev/docs/library/disclosure/segmented_control/ui/

## Example

```python
class UISegmentedState(rx.State):
    control: str = "home"

    @rx.event
    def set_control(self, value: str):
        self.control = value


def ui_segmented_control():
    return rx.ui.flex(
        rx.ui.segmented_control.root(
            rx.ui.segmented_control.item("Home", value="home"),
            rx.ui.segmented_control.item("About", value="about"),
            rx.ui.segmented_control.item("Test", value="test"),
            on_change=UISegmentedState.set_control,
            value=UISegmentedState.control,
        ),
        rx.ui.text("Selected: ", rx.ui.code(UISegmentedState.control)),
        direction="column",
        spacing="3",
        align="start",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.segmented_control.root` | `<div>` |   |
| `rx.ui.segmented_control.item` | `<label>` | `rx.ui.segmented_control.root` |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.segmented_control.root` | `str`, `ChangeDetails` | Handles the `onChange` event for the SegmentedControl component. |

## API Reference

### rx.ui.segmented_control.root

Root element for a SegmentedControl component.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the segmented control: "1" \| "2" \| "3" |
| `variant` | `"classic" \| "surface"` | Variant of button: "classic" \| "surface" |
| `type` | `"multiple" \| "single"` | The type of the segmented control, either "single" for selecting one option or "multiple" for selecting multiple options. |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the segmented control: "none" \| "small" \| "medium" \| "large" \| "full" |
| `default_value` | `Sequence[str] \| str` | The default value of the segmented control. |
| `value` | `Sequence[str] \| str` | The current value of the segmented control. |
| `name` | `str` | The name of the control, under which its form submits the value of the chosen item. A control without one is no value of its form. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `str`, `ChangeDetails` | Handles the `onChange` event for the SegmentedControl component. |

Styling hooks:

- rx.ui's own styles select it by `:checked`, `:focus-visible`.

### rx.ui.segmented_control.item

An item in the SegmentedControl component.

- Renders: `<label>`.
- Goes inside: `rx.ui.segmented_control.root`.
- Attributes: `aria_label`, `id`, `custom_attrs`, `on_click` → `<input>`. `class_name`, `style` → `<label>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the item. |

Styling hooks:

- rx.ui's own styles select it by `:focus-visible`, `:checked`, `:hover`.
