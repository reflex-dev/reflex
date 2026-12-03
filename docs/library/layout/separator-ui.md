---
components:
  - rx.ui.separator
---
```python exec
import reflex as rx
```

# Separator

`rx.ui.separator` takes the props of `rx.separator` and renders a line between content whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.divider` is the same component.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.text("Above"),
    rx.ui.separator(size="4"),
    rx.ui.text("Below"),
    direction="column",
    spacing="3",
)
```

## Orientation

```python demo
rx.ui.flex(
    rx.ui.text("Blog"),
    rx.ui.separator(orientation="vertical"),
    rx.ui.text("Docs"),
    rx.ui.separator(orientation="vertical"),
    rx.ui.text("Source"),
    spacing="3",
    align="center",
)
```
