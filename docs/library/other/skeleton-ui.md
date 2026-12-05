---
components:
  - rx.ui.skeleton
---
```python exec
import reflex as rx
```

# Skeleton

`rx.ui.skeleton` takes the props of `rx.skeleton` and renders a placeholder that hides its children while content loads whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.skeleton(rx.ui.button("Loading"), loading=True),
    rx.ui.skeleton(rx.ui.button("Loaded"), loading=False),
    rx.ui.skeleton(style={"width": "120px", "height": "24px"}),
    spacing="3",
    align="center",
)
```
