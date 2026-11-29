---
components:
  - rx.ui.button
  - rx.ui.icon_button

Button: |
  lambda **props: rx.ui.button("Basic Button", **props)

IconButton: |
  lambda **props: rx.ui.icon_button(rx.icon("heart"), aria_label="Like", **props)
---

```python exec
import reflex as rx
```

# Button

`rx.ui.button` and `rx.ui.icon_button` take the props of `rx.button` and
`rx.icon_button` and render a plain `button` element whose styles are compiled
at build time. See [rx.ui](/rx-ui/overview/) for how to install the package and
opt in.

## Basic Example

```python demo exec
class UICountState(rx.State):
    count: int = 0

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1


def ui_counter():
    return rx.ui.flex(
        rx.ui.button("Decrement", color_scheme="red", on_click=UICountState.decrement),
        rx.ui.heading(UICountState.count, as_="h2"),
        rx.ui.button("Increment", color_scheme="grass", on_click=UICountState.increment),
        gap="3",
    )
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.button("Classic", variant="classic"),
    rx.ui.button("Solid", variant="solid"),
    rx.ui.button("Soft", variant="soft"),
    rx.ui.button("Surface", variant="surface"),
    rx.ui.button("Outline", variant="outline"),
    rx.ui.button("Ghost", variant="ghost"),
    gap="3",
    align="center",
    wrap="wrap",
)
```

```python demo
rx.ui.flex(
    rx.ui.button("Size 1", size="1"),
    rx.ui.button("Size 2", size="2"),
    rx.ui.button("Size 3", size="3"),
    rx.ui.button("Size 4", size="4"),
    gap="3",
    align="center",
)
```

## Loading and Disabled

`loading=True` shows a spinner over the children and disables the button, so
it cannot be pressed twice. `disabled=True` disables it without a spinner.

```python demo
rx.ui.flex(
    rx.ui.button("Regular"),
    rx.ui.button("Loading", loading=True),
    rx.ui.button("Disabled", disabled=True),
    gap="2",
)
```

## Icon Button

`rx.ui.icon_button` is a square button for one icon. Give it an `aria_label`:
the icon has no text a screen reader can announce.

```python demo
rx.ui.flex(
    rx.ui.icon_button(rx.icon("plus"), aria_label="Add", variant="solid"),
    rx.ui.icon_button(rx.icon("pencil"), aria_label="Edit", variant="soft"),
    rx.ui.icon_button(rx.icon("trash-2"), aria_label="Delete", color_scheme="red", variant="outline"),
    gap="3",
)
```
