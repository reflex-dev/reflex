---
components:
  - rx.ui.flex
---
```python exec
import reflex as rx
```

# Flex

`rx.ui.flex` takes the props of `rx.flex` and renders a `div` laid out with flexbox whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    spacing="2",
)
```

## Direction, Alignment and Wrapping

`direction`, `align`, `justify`, `wrap` and `spacing` take the values of
Radix Themes, and each takes `rx.breakpoints(...)` for a value per breakpoint.
`spacing="3"` is a step of the space scale; a `gap` style needs a unit, such as
`gap="12px"` or `gap=rx.ui.tokens.space[3]`.

```python demo
rx.ui.flex(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    direction=rx.breakpoints(initial="column", sm="row"),
    justify="between",
    spacing="3",
)
```

```python demo
rx.ui.flex(
    *[rx.ui.badge(f"Item {i}") for i in range(1, 13)],
    wrap="wrap",
    spacing="2",
    style={"max_width": "320px"},
)
```
