---
components:
  - rx.ui.data_list.root
  - rx.ui.data_list.item
  - rx.ui.data_list.label
  - rx.ui.data_list.value
---
```python exec
import reflex as rx
```

# Data List

`rx.ui.data_list` takes the props of `rx.data_list` and renders a description list of labels and values whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.data_list.root(
    rx.ui.data_list.item(
        rx.ui.data_list.label("Status"),
        rx.ui.data_list.value(
            rx.ui.badge("Authorized", variant="soft", color_scheme="jade")
        ),
        align="center",
    ),
    rx.ui.data_list.item(
        rx.ui.data_list.label("ID"),
        rx.ui.data_list.value(rx.ui.code("U-474747")),
    ),
    rx.ui.data_list.item(
        rx.ui.data_list.label("Name"),
        rx.ui.data_list.value("Vlad Moroz"),
        align="center",
    ),
)
```

## Orientation

```python demo
rx.ui.data_list.root(
    rx.ui.data_list.item(
        rx.ui.data_list.label("Name"),
        rx.ui.data_list.value("Vlad Moroz"),
    ),
    rx.ui.data_list.item(
        rx.ui.data_list.label("Email"),
        rx.ui.data_list.value("vlad@example.com"),
    ),
    orientation=rx.breakpoints(initial="vertical", sm="horizontal"),
)
```
