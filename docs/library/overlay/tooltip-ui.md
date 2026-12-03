---
components:
  - rx.ui.tooltip
---
```python exec
import reflex as rx
```

# Tooltip

`rx.ui.tooltip` takes the props of `rx.tooltip` and renders the parts of a UI SDK tooltip, which describes its trigger and shows while it is hovered or focused, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.tooltip(
    rx.ui.button("Hover over me"),
    content="This is the tooltip content.",
)
```

## Placement

```python demo
rx.ui.flex(
    *[
        rx.ui.tooltip(
            rx.ui.button(side, variant="outline"), content=f"On the {side}", side=side
        )
        for side in ["top", "right", "bottom", "left"]
    ],
    spacing="3",
)
```
