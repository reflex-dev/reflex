---
components:
  - rx.ui.hover_card.root
  - rx.ui.hover_card.trigger
  - rx.ui.hover_card.content

HoverCardRoot: |
  lambda **props: rx.ui.hover_card.root(
      rx.ui.hover_card.trigger(rx.ui.link("Hover over me", href="#")),
      rx.ui.hover_card.content(rx.ui.text("This is the hover card.")),
      **props,
  )
---
```python exec
import reflex as rx
```

# Hover Card

`rx.ui.hover_card` takes the props of `rx.hover_card` and renders a native popover that opens while its trigger is hovered or focused whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.text("Hover over the link to see the card:"),
    rx.ui.hover_card.root(
        rx.ui.hover_card.trigger(rx.ui.link("@reflex_dev", href="https://github.com/reflex-dev", color_scheme="blue")),
        rx.ui.hover_card.content(
            rx.ui.flex(
                rx.ui.avatar(fallback="RX", radius="full"),
                rx.ui.box(
                    rx.ui.text("Reflex", size="3", weight="bold", as_="div"),
                    rx.ui.text("Web apps in pure Python.", size="2"),
                ),
                gap="3",
            ),
        ),
    ),
    gap="2",
    align="center",
)
```
