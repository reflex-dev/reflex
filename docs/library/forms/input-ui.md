---
components:
  - rx.ui.input
  - rx.ui.input.slot

TextFieldRoot: |
  lambda **props: rx.ui.input(placeholder="Search the docs", **props)
---
```python exec
import reflex as rx
```

# Input

`rx.ui.input` takes the props of `rx.input` and renders an `input` element in a styled field whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.text_field` is the same component.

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
        gap="3",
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
    gap="3",
)
```
