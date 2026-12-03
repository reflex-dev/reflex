---
components:
  - rx.ui.text
  - rx.ui.text.em
  - rx.ui.text.kbd
  - rx.ui.text.quote
  - rx.ui.text.span
  - rx.ui.text.strong
---
```python exec
import reflex as rx
```

# Text

`rx.ui.text` takes the props of `rx.text` and renders a `span`, or the element `as_` names, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.text("The quick brown fox jumps over the lazy dog.")
```

## As Another Element

```python demo
rx.ui.flex(
    rx.ui.text("A paragraph.", as_="p"),
    rx.ui.text("A div.", as_="div"),
    rx.ui.text("A label.", as_="label"),
    direction="column",
    spacing="2",
)
```

`rx.ui.text(as_="label", html_for=...)` renders `for` on the label, so
clicking the label focuses its control; `rx.text` passes `html_for` on as a
CSS key, which the browser ignores.

## Size, Weight and Color

```python demo
rx.ui.flex(
    rx.ui.text("Size 1", size="1"),
    rx.ui.text("Size 3", size="3"),
    rx.ui.text("Size 6", size="6"),
    rx.ui.text("Bold", weight="bold"),
    rx.ui.text("Crimson", color_scheme="crimson"),
    rx.ui.text("Gray, high contrast", color_scheme="gray", high_contrast=True),
    direction="column",
    spacing="1",
)
```

## Inline Elements

```python demo
rx.ui.text(
    "Press ",
    rx.ui.text.kbd("Ctrl"),
    " + ",
    rx.ui.text.kbd("K"),
    " to ",
    rx.ui.text.strong("search"),
    ", or read ",
    rx.ui.text.em("the docs"),
    ": ",
    rx.ui.text.quote("Web apps in pure Python"),
    ".",
)
```
