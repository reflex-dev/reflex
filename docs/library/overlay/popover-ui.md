---
components:
  - rx.ui.popover.root
  - rx.ui.popover.trigger
  - rx.ui.popover.content
  - rx.ui.popover.close
---
```python exec
import reflex as rx
```

# Popover

`rx.ui.popover` takes the props of `rx.popover` and renders the parts of a UI SDK popover, placed beside its trigger, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.popover.root(
    rx.ui.popover.trigger(rx.ui.button("Comment", variant="soft")),
    rx.ui.popover.content(
        rx.ui.flex(
            rx.ui.text_area(placeholder="Write your comment..."),
            rx.ui.flex(
                rx.ui.popover.close(rx.ui.button("Comment", size="1")),
                justify="end",
            ),
            direction="column",
            spacing="3",
        ),
        style={"width": "300px"},
    ),
)
```

## Placement

```python demo
rx.ui.flex(
    *[
        rx.ui.popover.root(
            rx.ui.popover.trigger(rx.ui.button(side, variant="outline")),
            rx.ui.popover.content(rx.ui.text(f"On the {side}"), side=side),
        )
        for side in ["top", "right", "bottom", "left"]
    ],
    spacing="3",
)
```
