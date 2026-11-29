---
components:
  - rx.ui.center

Center: |
  lambda **props: rx.ui.center(rx.ui.text("Centered"), style={"height": "80px", "border": "1px dashed var(--gray-7)"}, **props)
---
```python exec
import reflex as rx
```

# Center

`rx.ui.center` takes the props of `rx.center` and renders a flex `div` that centers its children on both axes whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.center(
    rx.ui.text("Hello World!"),
    style={
        "height": "120px",
        "border_radius": rx.ui.tokens.radius[3],
        "background_color": rx.ui.tokens.accent[3],
    },
)
```
