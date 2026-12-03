---
components:
  - rx.ui.code
---
```python exec
import reflex as rx
```

# Code

`rx.ui.code` takes the props of `rx.code` and renders a `code` element whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.text("Install it with ", rx.ui.code("pip install 'reflex[ui]'"), ".")
```

## Variants

```python demo
rx.ui.flex(
    rx.ui.code("solid", variant="solid"),
    rx.ui.code("soft", variant="soft"),
    rx.ui.code("outline", variant="outline"),
    rx.ui.code("ghost", variant="ghost"),
    spacing="3",
)
```
