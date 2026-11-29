---
components:
  - rx.ui.inset

Inset: |
  lambda **props: rx.ui.card(
      rx.ui.inset(
          rx.image(src="https://web.reflex-assets.dev/other/reflex_banner.png", alt="Reflex banner image", width="100%", height="auto"),
          **props,
      ),
      style={"max_width": "320px"},
  )
---
```python exec
import reflex as rx
```

# Inset

`rx.ui.inset` takes the props of `rx.inset` and renders a `div` that extends its content to the edges of a card whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.card(
    rx.ui.inset(
        rx.image(src="https://web.reflex-assets.dev/other/reflex_banner.png", alt="Reflex banner image", width="100%", height="auto"),
        side="top",
        pb="current",
    ),
    rx.ui.text("Reflex is a web framework for building full-stack apps in Python.", size="2"),
    style={"max_width": "320px"},
)
```

`rx.ui.inset` declares the spacing props of Radix Themes (`p`, `px`, `pt`,
...), so it takes them as `rx.inset` does: `pb="current"` keeps the card's
padding below the image.
