---
components:
  - rx.ui.stack
  - rx.ui.hstack
  - rx.ui.vstack

Stack: |
  lambda **props: rx.ui.stack(rx.ui.card("Card 1"), rx.ui.card("Card 2"), rx.ui.card("Card 3"), **props)

HStack: |
  lambda **props: rx.ui.hstack(rx.ui.card("Card 1"), rx.ui.card("Card 2"), rx.ui.card("Card 3"), **props)

VStack: |
  lambda **props: rx.ui.vstack(rx.ui.card("Card 1"), rx.ui.card("Card 2"), rx.ui.card("Card 3"), **props)
---
```python exec
import reflex as rx
```

# Stack

`rx.ui.stack` and `rx.ui.hstack` and `rx.ui.vstack` take the props of `rx.stack` and `rx.hstack` and `rx.vstack` and render a flex `div` with a default gap whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`rx.ui.vstack` stacks its children in a column and `rx.ui.hstack` in a row;
`rx.ui.stack` takes a `direction`.

```python demo
rx.ui.flex(
    rx.ui.vstack(rx.ui.badge("One"), rx.ui.badge("Two"), rx.ui.badge("Three")),
    rx.ui.hstack(rx.ui.badge("One"), rx.ui.badge("Two"), rx.ui.badge("Three")),
    rx.ui.stack(rx.ui.badge("One"), rx.ui.badge("Two"), direction="row-reverse"),
    gap="6",
    align="start",
)
```

## Spacing

`spacing` sets the gap on the space scale, `"0"` to `"9"`.

```python demo
rx.ui.hstack(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    spacing="6",
)
```
