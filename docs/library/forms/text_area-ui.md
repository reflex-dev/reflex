---
components:
  - rx.ui.text_area

TextArea: |
  lambda **props: rx.ui.text_area(placeholder="Type here...", **props)
---
```python exec
import reflex as rx
```

# Text Area

`rx.ui.text_area` takes the props of `rx.text_area` and renders a `textarea` element whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
class UITextAreaState(rx.State):
    text: str = "Hello World!"

    @rx.event
    def set_text(self, value: str):
        self.text = value


def ui_text_area_example():
    return rx.ui.flex(
        rx.ui.heading(UITextAreaState.text, as_="h3", size="4"),
        rx.ui.text_area(value=UITextAreaState.text, on_change=UITextAreaState.set_text),
        direction="column",
        gap="3",
    )
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.text_area(placeholder="Surface", variant="surface"),
    rx.ui.text_area(placeholder="Classic", variant="classic"),
    rx.ui.text_area(placeholder="Soft", variant="soft", size="3"),
    direction="column",
    gap="3",
)
```
