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
---
```python exec
import reflex as rx
```

# Select

`rx.ui.select` takes the props of `rx.select` and renders the parts of a UI SDK select, a button and a list of options, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
class UISelectState(rx.State):
    value: str = "apple"

    @rx.event
    def set_value(self, value: str):
        self.value = value


def ui_select_example():
    return rx.ui.flex(
        rx.ui.select(
            ["apple", "grape", "pear"],
            value=UISelectState.value,
            on_change=UISelectState.set_value,
        ),
        rx.ui.badge(UISelectState.value),
        spacing="3",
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

The page behind an open list stays interactive, a long list scrolls, and
the trigger shows the chosen option's text. `position="item-aligned"` puts
the chosen option over the trigger.

A `value` of `""` chooses nothing, so the trigger shows its placeholder, as
with `rx.select`. The trigger has the `combobox` role, not `button`, so a test
that finds it by role looks for a combobox.

## Invalid

`aria_invalid=True` on the trigger marks the select invalid: its border is
red, and so is the ring while it has the focus. A disabled trigger keeps its
own look.

```python demo
rx.ui.select.root(
    rx.ui.select.trigger(placeholder="Plan", aria_invalid=True),
    rx.ui.select.content(
        rx.ui.select.item("Free", value="free"),
        rx.ui.select.item("Pro", value="pro"),
    ),
)
```
