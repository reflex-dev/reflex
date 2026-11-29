---
components:
  - rx.ui.scroll_area

ScrollArea: |
  lambda **props: rx.ui.scroll_area(
      rx.ui.text("Three fundamental aspects of typography are legibility, readability, and aesthetics. " * 8),
      style={"height": "120px", "width": "300px"},
      **props,
  )
---
```python exec
import reflex as rx
```

# Scroll Area

`rx.ui.scroll_area` takes the props of `rx.scroll_area` and renders a `div` that scrolls natively whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.scroll_area(
    rx.ui.flex(
        *[
            rx.ui.text(
                "Three fundamental aspects of typography are legibility, readability, and aesthetics. "
                "Legibility describes how easily individual characters can be distinguished from one another."
            )
            for _ in range(4)
        ],
        direction="column",
        gap="4",
    ),
    scrollbars="vertical",
    style={"height": "180px", "max_width": "420px"},
)
```

The browser draws the scrollbars, so `type` and `scroll_hide_delay` have no
effect, and the area is a stop of the Tab key, from which the arrow keys
scroll it.
