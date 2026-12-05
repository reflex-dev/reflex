---
components:
  - rx.ui.spacer
---
```python exec
import reflex as rx
```

# Spacer

`rx.ui.spacer` takes the props of `rx.spacer` and renders a flex item that takes the free space of its row or column whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.badge("Left"),
    rx.ui.spacer(),
    rx.ui.badge("Right"),
    style={"width": "100%"},
)
```
