# rx.ui.slider

Provides user selection from a range of values.

Human docs, with live demos: https://reflex.dev/docs/library/forms/slider/ui/

## Example

```python
class UISliderState(rx.State):
    value: int = 50

    @rx.event
    def set_end(self, value: list[int | float]):
        self.value = value[0]


def ui_slider_example():
    return rx.ui.flex(
        rx.ui.heading(UISliderState.value, as_="h3", size="4"),
        rx.ui.slider(default_value=50, on_change=UISliderState.set_end.throttle(100)),
        direction="column",
        spacing="3",
        style={"width": "100%"},
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.slider` | UI SDK's `Slider` `[data-slot="slider"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.slider` | `list[float]`, `ChangeDetails` | Fired when the value of the slider changes. |
| `on_value_commit` | `rx.ui.slider` | `list[float]`, `ChangeDetails` | Fired when a thumb is released after being dragged. |

## API Reference

### rx.ui.slider

Provides user selection from a range of values.

- Renders: UI SDK's `Slider` `[data-slot="slider"]`.
- Attributes: `aria_label` → UI SDK's `SliderThumb` `[data-slot="slider-thumb"]`. `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Slider` `[data-slot="slider"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | Button size "1" - "3" |
| `variant` | `"classic" \| "surface" \| "soft"` | Variant of button |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `high_contrast` | `bool` | Whether to render the button with higher contrast color against background |
| `radius` | `"none" \| "small" \| "full"` | Override theme radius for button: "none" \| "small" \| "full" |
| `default_value` | `Sequence[float \| int] \| float \| int` | The value of the slider when initially rendered. Use when you do not need to control the state of the slider. |
| `value` | `Sequence[float \| int]` | The controlled value of the slider. Must be used in conjunction with onValueChange. |
| `name` | `str` | The name of the slider. Submitted with its owning form as part of a name/value pair. |
| `width` | `str` | The width of the slider. |
| `min` | `float \| int` | The minimum value of the slider. |
| `max` | `float \| int` | The maximum value of the slider. |
| `step` | `float \| int` | The step value of the slider. |
| `disabled` | `bool` | Whether the slider is disabled |
| `orientation` | `"vertical" \| "horizontal"` | The orientation of the slider. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `list[float]`, `ChangeDetails` | Fired when the value of the slider changes. |
| `on_value_commit` | `list[float]`, `ChangeDetails` | Fired when a thumb is released after being dragged. |

Styling hooks:

- Selector: `[data-slot="slider"]`
- `data-orientation` (`horizontal`, `vertical`): The slider's axis.
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-dragging`: Present while a thumb is being dragged.
- rx.ui's own styles select it by `[data-disabled]`, `:active`, `:focus-visible`.
