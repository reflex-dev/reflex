---
components:
  - rx.ui.drawer.root
  - rx.ui.drawer.trigger
  - rx.ui.drawer.overlay
  - rx.ui.drawer.portal
  - rx.ui.drawer.content
  - rx.ui.drawer.title
  - rx.ui.drawer.description
  - rx.ui.drawer.handle
  - rx.ui.drawer.close
---
```python exec
import reflex as rx
```

# Drawer

`rx.ui.drawer` takes the props of `rx.drawer` and renders the parts of a UI SDK drawer, which slides in from an edge, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.drawer.root(
    rx.ui.drawer.trigger(rx.ui.button("Open Drawer")),
    rx.ui.drawer.overlay(),
    rx.ui.drawer.portal(
        rx.ui.drawer.content(
            rx.ui.flex(
                rx.ui.drawer.title("Settings"),
                rx.ui.drawer.description("A drawer from the right edge."),
                rx.ui.drawer.close(rx.ui.button("Close", variant="soft")),
                direction="column",
                spacing="3",
                align="start",
            ),
            style={
                "top": "auto",
                "right": "auto",
                "height": "100%",
                "width": "20em",
                "padding": "2em",
                "background_color": rx.ui.tokens.color.panel_solid,
            },
        ),
    ),
    direction="right",
)
```

`direction` is the edge it slides in from: `"left"`, `"right"`, `"top"` or
`"bottom"`.
