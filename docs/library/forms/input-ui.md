---
components:
  - rx.ui.input
  - rx.ui.input.slot
---
```python exec
import reflex as rx
```

# Input

`rx.ui.input` takes the props of `rx.input` and renders an `input` element in a styled field whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.text_field` is the same component.

## Basic Example

```python demo exec
class UIInputState(rx.State):
    text: str = "Hello World!"

    @rx.event
    def set_text(self, value: str):
        self.text = value


def ui_input_example():
    return rx.ui.flex(
        rx.ui.heading(UIInputState.text, as_="h3", size="4"),
        rx.ui.input(value=UIInputState.text, on_change=UIInputState.set_text),
        direction="column",
        spacing="3",
    )
```

## Slots

`rx.ui.input.slot` places an icon or a button at either end of the field.

```python demo
rx.ui.input(
    rx.ui.input.slot(rx.icon("search")),
    placeholder="Search the docs",
)
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.input(placeholder="Surface", variant="surface", size="1"),
    rx.ui.input(placeholder="Classic", variant="classic", size="2"),
    rx.ui.input(placeholder="Soft", variant="soft", size="3"),
    direction="column",
    spacing="3",
)
```

## Invalid

`aria_invalid=True` marks the input invalid: its border is red, and so is the
ring while it has the focus, as for a date out of range. Bind it to state to
show an error once the value is checked; a disabled or read-only input keeps
its own look.

```python demo
rx.ui.input(placeholder="Email", default_value="ada@", aria_invalid=True)
```
