---
components:
  - rx.ui.progress

Progress: |
  lambda **props: rx.ui.progress(value=50, **props)
---
```python exec
import reflex as rx
```

# Progress

`rx.ui.progress` takes the props of `rx.progress` and renders a `div` with the progressbar role whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.progress(value=50)
```

## Size, Variant and Color

```python demo
rx.ui.flex(
    rx.ui.progress(value=25, size="1"),
    rx.ui.progress(value=50, size="2", variant="soft"),
    rx.ui.progress(value=75, size="3", color_scheme="orange"),
    direction="column",
    gap="4",
    style={"width": "100%"},
)
```

## Indeterminate

Without a `value` the bar shows indeterminate progress.

```python demo
rx.ui.progress()
```
