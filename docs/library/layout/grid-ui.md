---
components:
  - rx.ui.grid

Grid: |
  lambda **props: rx.ui.grid(
      *[rx.ui.card(f"Card {i}") for i in range(1, 7)],
      columns="3",
      gap="2",
      **props,
  )
---
```python exec
import reflex as rx
```

# Grid

`rx.ui.grid` takes the props of `rx.grid` and renders a `div` laid out with CSS grid whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`columns` and `rows` take a number of tracks or a template.

```python demo
rx.ui.grid(
    *[rx.ui.card(f"Card {i}") for i in range(1, 7)],
    columns="3",
    gap="3",
)
```

## Responsive Columns

```python demo
rx.ui.grid(
    *[rx.ui.card(f"Card {i}") for i in range(1, 9)],
    columns=rx.breakpoints(initial="2", sm="4"),
    gap="3",
)
```

## Flow

```python demo
rx.ui.grid(
    *[rx.ui.card(f"Card {i}") for i in range(1, 7)],
    rows="2",
    flow="column",
    gap="3",
)
```
