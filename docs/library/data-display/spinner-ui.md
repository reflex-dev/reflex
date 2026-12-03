---
components:
  - rx.ui.spinner
---
```python exec
import reflex as rx
```

# Spinner

`rx.ui.spinner` takes the props of `rx.spinner` and renders an animated `span` whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.spinner(size="1"),
    rx.ui.spinner(size="2"),
    rx.ui.spinner(size="3"),
    spacing="4",
    align="center",
)
```

## Around Content

With children, `loading` chooses between them and the spinner: the spinner
shows while `loading=True`, and the children otherwise.

```python demo
rx.ui.flex(
    rx.ui.spinner(rx.ui.badge("Ready"), loading=False),
    rx.ui.spinner(rx.ui.badge("Ready"), loading=True),
    spacing="4",
    align="center",
)
```
