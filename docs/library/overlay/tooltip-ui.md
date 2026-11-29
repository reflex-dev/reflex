---
components:
  - rx.ui.tooltip

Tooltip: |
  lambda **props: rx.ui.tooltip(rx.ui.button("Hover over me"), content="This is the tooltip content.", **props)
---
```python exec
import reflex as rx
```

# Tooltip

`rx.ui.tooltip` takes the props of `rx.tooltip` and renders a native popover that names its trigger while it is hovered or focused whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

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
        rx.ui.tooltip(rx.ui.button(side, variant="outline"), content=f"On the {side}", side=side)
        for side in ["top", "right", "bottom", "left"]
    ],
    gap="3",
)
```
