---
components:
  - rx.ui.flex

Flex: |
  lambda **props: rx.ui.flex(
      rx.ui.card("Card 1"), rx.ui.card("Card 2"), rx.ui.card("Card 3"),
      gap="2",
      **props,
  )
---
```python exec
import reflex as rx
```

# Flex

`rx.ui.flex` takes the props of `rx.flex` and renders a `div` laid out with flexbox whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    gap="2",
)
```

## Direction, Alignment and Wrapping

`direction`, `align`, `justify`, `wrap` and `gap` take the values of Radix
Themes, and each takes `rx.breakpoints(...)` for a value per breakpoint.

```python demo
rx.ui.flex(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    direction=rx.breakpoints(initial="column", sm="row"),
    justify="between",
    gap="3",
)
```

```python demo
rx.ui.flex(
    *[rx.ui.badge(f"Item {i}") for i in range(1, 13)],
    wrap="wrap",
    gap="2",
    style={"max_width": "320px"},
)
```
