---
components:
  - rx.ui.blockquote
---
```python exec
import reflex as rx
```

# Blockquote

`rx.ui.blockquote` takes the props of `rx.blockquote` and renders a `blockquote` element whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.blockquote("Perfect typography is certainly the most elusive of all arts.")
```

## Size and Color

```python demo
rx.ui.flex(
    rx.ui.blockquote("Size 2", size="2"),
    rx.ui.blockquote("Size 5", size="5"),
    rx.ui.blockquote("Cyan", color_scheme="cyan"),
    direction="column",
    spacing="3",
)
```
