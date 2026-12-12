---
components:
  - rx.ui.visually_hidden
---
```python exec
import reflex as rx
```

# Visually Hidden

`rx.ui.visually_hidden` renders a `span` whose content a screen reader reads and the page does not show. It takes no room, and it hides under every look of the app: Radix's, UI SDK's and none. [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

A button that shows an icon alone is named by text a screen reader reads:

```python demo
rx.ui.icon_button(
    rx.icon("trash-2"),
    rx.ui.visually_hidden("Delete the file"),
    color_scheme="red",
    variant="soft",
)
```

## A Title No One Sees

A dialog or a drawer is named by its title. Where the design shows none, keep
the title for screen readers:

```python demo
rx.ui.drawer.root(
    rx.ui.drawer.trigger(rx.ui.button("Open filters")),
    rx.ui.drawer.portal(
        rx.ui.drawer.overlay(),
        rx.ui.drawer.content(
            rx.ui.visually_hidden(rx.ui.drawer.title("Filters")),
            rx.ui.drawer.close(rx.ui.button("Apply")),
        ),
    ),
    direction="right",
)
```

The drawer is still announced as "Filters", and its title takes no room in the panel.
