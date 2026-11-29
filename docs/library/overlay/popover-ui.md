---
components:
  - rx.ui.popover.root
  - rx.ui.popover.trigger
  - rx.ui.popover.content
  - rx.ui.popover.close

PopoverRoot: |
  lambda **props: rx.ui.popover.root(
      rx.ui.popover.trigger(rx.ui.button("Popover")),
      rx.ui.popover.content(rx.ui.text("Hello from the popover.")),
      **props,
  )
---
```python exec
import reflex as rx
```

# Popover

`rx.ui.popover` takes the props of `rx.popover` and renders a native popover anchored to its trigger whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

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
            gap="3",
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
    gap="3",
)
```
