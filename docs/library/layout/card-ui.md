---
components:
  - rx.ui.card

Card: |
  lambda **props: rx.ui.card("Basic Card", **props)
---
```python exec
import reflex as rx
```

# Card

`rx.ui.card` takes the props of `rx.card` and renders a `div` with the frame of a Radix card whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.card(
    rx.ui.flex(
        rx.ui.avatar(fallback="RX", size="3"),
        rx.ui.box(
            rx.ui.heading("Quick Start", size="3", as_="h3"),
            rx.ui.text("Get started with Reflex in 5 minutes.", size="2", color_scheme="gray"),
        ),
        gap="3",
        align="center",
    ),
    style={"max_width": "360px"},
)
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.card("Surface", variant="surface"),
    rx.ui.card("Classic", variant="classic"),
    rx.ui.card("Ghost", variant="ghost"),
    gap="3",
)
```

```python demo
rx.ui.flex(
    rx.ui.card("Size 1", size="1"),
    rx.ui.card("Size 2", size="2"),
    rx.ui.card("Size 3", size="3"),
    gap="3",
    align="start",
)
```

## As a Link

With `as_child`, the card styles the element it wraps, such as a link, instead
of rendering its own `div`.

```python demo
rx.ui.card(
    rx.ui.link(rx.ui.text("A card that is a link", weight="bold"), href="#as-a-link"),
    as_child=True,
    style={"max_width": "360px"},
)
```
