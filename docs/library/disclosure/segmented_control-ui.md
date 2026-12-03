---
components:
  - rx.ui.segmented_control.root
  - rx.ui.segmented_control.item
---
```python exec
import reflex as rx
```

# Segmented Control

`rx.ui.segmented_control` takes the props of `rx.segmented_control` and renders a group of native radio inputs drawn as one control whose styles are compiled at build time, so an item can be chosen before JavaScript loads. Tab stops on the control once, and the arrow keys move through its items and choose, as in any group of radio buttons; given a `name`, the control submits the value of the chosen item with its form, and without one it is no value of the form. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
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

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("Day", value="day"),
        rx.ui.segmented_control.item("Week", value="week"),
        default_value="day",
        variant="surface",
        size="1",
    ),
    rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("Day", value="day"),
        rx.ui.segmented_control.item("Week", value="week"),
        default_value="week",
        variant="classic",
        size="3",
    ),
    direction="column",
    spacing="3",
    align="start",
)
```
