---
components:
  - rx.ui.list.item
  - rx.ui.list.ordered
  - rx.ui.list.unordered
---
```python exec
import reflex as rx
```

# List

`rx.ui.list` takes the props of `rx.list` and renders a `ul` or `ol` with its items whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.ordered_list`, `rx.ui.unordered_list` and `rx.ui.list_item` are the same components.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.list.unordered(
        rx.ui.list.item("Example 1"),
        rx.ui.list.item("Example 2"),
        rx.ui.list.item("Example 3"),
    ),
    rx.ui.list.ordered(
        rx.ui.list.item("First"),
        rx.ui.list.item("Second"),
        rx.ui.list.item("Third"),
    ),
    spacing="6",
)
```

## From a List of Items

```python demo
rx.ui.list.unordered(items=["Python", "Reflex", "StyleX"], list_style_type="square")
```
