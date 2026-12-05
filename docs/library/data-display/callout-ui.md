---
components:
  - rx.ui.callout
  - rx.ui.callout.root
  - rx.ui.callout.icon
  - rx.ui.callout.text
---
```python exec
import reflex as rx
```

# Callout

`rx.ui.callout` takes the props of `rx.callout` and renders a `div` with an icon and a message whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.callout(
    "You will need admin privileges to install and access this application.",
    icon="info",
)
```

## Variants and Colors

```python demo
rx.ui.flex(
    rx.ui.callout("Soft", icon="info", variant="soft"),
    rx.ui.callout("Surface", icon="info", variant="surface"),
    rx.ui.callout("Outline", icon="info", variant="outline"),
    rx.ui.callout("Access denied.", icon="triangle-alert", color_scheme="red"),
    direction="column",
    spacing="3",
)
```

## Composing the Parts

```python demo
rx.ui.callout.root(
    rx.ui.callout.icon(rx.icon("info")),
    rx.ui.callout.text("Composed from root, icon and text."),
    color_scheme="grass",
)
```
