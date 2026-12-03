---
components:
  - rx.ui.slider
---
```python exec
import reflex as rx
```

# Slider

`rx.ui.slider` takes the props of `rx.slider` and renders the parts of a UI SDK slider, a thumb per value, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`on_value_commit` fires when a thumb is released; `on_change` fires as it
moves.

```python demo exec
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

## Range

```python demo
rx.ui.slider(default_value=[25, 75], style={"width": "100%"})
```

The thumbs of a range stop at their neighbours, and Shift with an arrow key
moves a thumb by ten steps.

## Sizes and Variants

```python demo
rx.ui.flex(
    rx.ui.slider(default_value=25, size="1"),
    rx.ui.slider(default_value=50, size="2", variant="soft"),
    rx.ui.slider(default_value=75, size="3", color_scheme="orange"),
    direction="column",
    spacing="4",
    style={"width": "100%"},
)
```
