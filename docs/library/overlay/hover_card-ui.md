---
components:
  - rx.ui.hover_card.root
  - rx.ui.hover_card.trigger
  - rx.ui.hover_card.content
---
```python exec
import reflex as rx
```

# Hover Card

`rx.ui.hover_card` takes the props of `rx.hover_card` and renders the parts of a UI SDK hover card, which opens while its trigger is hovered or focused, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.text("Hover over the link to see the card:"),
    rx.ui.hover_card.root(
        rx.ui.hover_card.trigger(
            rx.ui.link(
                "@reflex_dev", href="https://github.com/reflex-dev", color_scheme="blue"
            )
        ),
        rx.ui.hover_card.content(
            rx.ui.flex(
                rx.ui.avatar(fallback="RX", radius="full"),
                rx.ui.box(
                    rx.ui.text("Reflex", size="3", weight="bold", as_="div"),
                    rx.ui.text("Web apps in pure Python.", size="2"),
                ),
                spacing="3",
            ),
        ),
    ),
    spacing="2",
    align="center",
)
```
