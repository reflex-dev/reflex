---
components:
  - rx.ui.text_area
---
```python exec
import reflex as rx
```

# Text Area

`rx.ui.text_area` takes the props of `rx.text_area` and renders a `textarea` element whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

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
        spacing="3",
    )
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.text_area(placeholder="Surface", variant="surface"),
    rx.ui.text_area(placeholder="Classic", variant="classic"),
    rx.ui.text_area(placeholder="Soft", variant="soft", size="3"),
    direction="column",
    spacing="3",
)
```

## Invalid

`aria_invalid=True` marks the text area invalid: its border is red, and so is
the ring while it has the focus. A disabled or read-only text area keeps its
own look.

```python demo
rx.ui.text_area(default_value="Too short", aria_invalid=True)
```
