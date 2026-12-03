---
components:
  - rx.ui.switch
---
```python exec
import reflex as rx
```

# Switch

`rx.ui.switch` takes the props of `rx.switch` and renders a native checkbox `input` with the switch role whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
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

## Sizes and Variants

```python demo
rx.ui.flex(
    rx.ui.switch(size="1", default_checked=True),
    rx.ui.switch(size="2", default_checked=True),
    rx.ui.switch(size="3", default_checked=True),
    rx.ui.switch(variant="soft", default_checked=True),
    rx.ui.switch(variant="surface", default_checked=True),
    rx.ui.switch(disabled=True),
    spacing="3",
    align="center",
)
```
