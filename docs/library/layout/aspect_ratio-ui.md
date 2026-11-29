---
components:
  - rx.ui.aspect_ratio
---
```python exec
import reflex as rx
```

# Aspect Ratio

`rx.ui.aspect_ratio` takes the props of `rx.aspect_ratio` and renders a `div` that keeps its content at a ratio whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.box(
    rx.ui.aspect_ratio(
        rx.ui.center(
            rx.ui.text("16 / 9"),
            style={
                "width": "100%",
                "height": "100%",
                "background_color": rx.ui.tokens.accent[4],
                "border_radius": rx.ui.tokens.radius[3],
            },
        ),
        ratio=16 / 9,
    ),
    style={"width": "320px"},
)
```
