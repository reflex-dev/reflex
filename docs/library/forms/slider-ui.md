---
components:
  - rx.ui.slider

Slider: |
  lambda **props: rx.ui.slider(default_value=40, style={"width": "300px"}, **props)
---
```python exec
import reflex as rx
```

# Slider

`rx.ui.slider` takes the props of `rx.slider` and renders native range `input`s, one per thumb whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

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
        gap="3",
        style={"width": "100%"},
    )
```

## Range

```python demo
rx.ui.slider(default_value=[25, 75], style={"width": "100%"})
```

The thumbs of a range stop at their neighbours, and Shift with an arrow key
moves a thumb by one step.

## Sizes and Variants

```python demo
rx.ui.flex(
    rx.ui.slider(default_value=25, size="1"),
    rx.ui.slider(default_value=50, size="2", variant="soft"),
    rx.ui.slider(default_value=75, size="3", color_scheme="orange"),
    direction="column",
    gap="4",
    style={"width": "100%"},
)
```
