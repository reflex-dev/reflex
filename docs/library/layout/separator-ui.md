---
components:
  - rx.ui.separator

Separator: |
  lambda **props: rx.ui.separator(**props)
---
```python exec
import reflex as rx
```

# Separator

`rx.ui.separator` takes the props of `rx.separator` and renders a line between content whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.divider` is the same component.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.text("Above"),
    rx.ui.separator(size="4"),
    rx.ui.text("Below"),
    direction="column",
    gap="3",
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
    gap="3",
    align="center",
)
```
