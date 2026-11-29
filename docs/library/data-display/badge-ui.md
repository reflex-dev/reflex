---
components:
  - rx.ui.badge

Badge: |
  lambda **props: rx.ui.badge("Basic Badge", **props)
---
```python exec
import reflex as rx
```

# Badge

`rx.ui.badge` takes the props of `rx.badge` and renders a `span` that labels a status whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.badge("New")
```

## Variants and Colors

```python demo
rx.ui.flex(
    rx.ui.badge("Solid", variant="solid"),
    rx.ui.badge("Soft", variant="soft"),
    rx.ui.badge("Surface", variant="surface"),
    rx.ui.badge("Outline", variant="outline"),
    rx.ui.badge("Crimson", color_scheme="crimson"),
    rx.ui.badge("Cyan", color_scheme="cyan", high_contrast=True),
    gap="2",
    wrap="wrap",
)
```
