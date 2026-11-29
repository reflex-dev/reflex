---
components:
  - rx.ui.section

Section: |
  lambda **props: rx.ui.section(rx.ui.heading("Section", size="4", as_="h3"), **props)
---
```python exec
import reflex as rx
```

# Section

`rx.ui.section` takes the props of `rx.section` and renders a `section` element with the vertical padding of a Radix section whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.box(
    rx.ui.section(
        rx.ui.heading("First", size="4", as_="h3"),
        rx.ui.text("A section of size 1."),
        size="1",
    ),
    rx.ui.section(
        rx.ui.heading("Second", size="4", as_="h3"),
        rx.ui.text("A section of size 2, with more space."),
        size="2",
        style={"background_color": rx.ui.tokens.gray[3]},
    ),
)
```
