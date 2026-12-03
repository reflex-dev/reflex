---
components:
  - rx.ui.link
---
```python exec
import reflex as rx
```

# Link

`rx.ui.link` takes the props of `rx.link` and renders an `a` element; a relative `href` navigates in the app as `rx.link` does, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.link("Reflex docs", href="/getting-started/introduction/"),
    rx.ui.link("GitHub", href="https://github.com/reflex-dev/reflex", is_external=True),
    spacing="4",
)
```

## Underline and Color

```python demo
rx.ui.flex(
    rx.ui.link("Auto", href="#underline-and-color", underline="auto"),
    rx.ui.link("Hover", href="#underline-and-color", underline="hover"),
    rx.ui.link("Always", href="#underline-and-color", underline="always"),
    rx.ui.link("Crimson", href="#underline-and-color", color_scheme="crimson"),
    spacing="4",
)
```
