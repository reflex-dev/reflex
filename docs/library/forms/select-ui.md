---
components:
  - rx.ui.select
  - rx.ui.select.root
  - rx.ui.select.trigger
  - rx.ui.select.content
  - rx.ui.select.group
  - rx.ui.select.item
  - rx.ui.select.label
  - rx.ui.select.separator

HighLevelSelect: |
  lambda **props: rx.ui.select(["apple", "grape", "pear"], default_value="pear", **props)
---
```python exec
import reflex as rx
```

# Select

`rx.ui.select` takes the props of `rx.select` and renders a button and a list of options in a native popover whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
class UISelectState(rx.State):
    value: str = "apple"

    @rx.event
    def set_value(self, value: str):
        self.value = value


def ui_select_example():
    return rx.ui.flex(
        rx.ui.select(["apple", "grape", "pear"], value=UISelectState.value, on_change=UISelectState.set_value),
        rx.ui.badge(UISelectState.value),
        gap="3",
        align="center",
    )
```

## Composing the Parts

```python demo
rx.ui.select.root(
    rx.ui.select.trigger(placeholder="Pick a food"),
    rx.ui.select.content(
        rx.ui.select.group(
            rx.ui.select.label("Fruits"),
            rx.ui.select.item("Orange", value="orange"),
            rx.ui.select.item("Apple", value="apple"),
            rx.ui.select.item("Grape", value="grape", disabled=True),
        ),
        rx.ui.select.separator(),
        rx.ui.select.group(
            rx.ui.select.label("Vegetables"),
            rx.ui.select.item("Carrot", value="carrot"),
            rx.ui.select.item("Potato", value="potato"),
        ),
    ),
    default_value="apple",
)
```

The list is a native popover, so the page behind it stays interactive, and a
long list scrolls natively. `position="item-aligned"` places it as
`"popper"` does, and the trigger shows the chosen option's text.
