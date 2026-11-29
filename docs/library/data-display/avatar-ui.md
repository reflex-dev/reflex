---
components:
  - rx.ui.avatar

Avatar: |
  lambda **props: rx.ui.avatar(fallback="RX", **props)
---
```python exec
import reflex as rx
```

# Avatar

`rx.ui.avatar` takes the props of `rx.avatar` and renders an image with a fallback whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.avatar(src="https://web.reflex-assets.dev/other/logo.jpg", alt="Reflex logo", fallback="RX"),
    rx.ui.avatar(fallback="RX"),
    rx.ui.avatar(fallback="RX", variant="solid", radius="full"),
    gap="3",
)
```

The fallback is in the page the server sends and shows until the image has
loaded, with or without JavaScript. `rx.avatar` renders both once JavaScript
has run.

## Sizes

```python demo
rx.ui.flex(
    *[rx.ui.avatar(fallback="RX", size=str(size)) for size in range(1, 7)],
    gap="3",
    align="center",
)
```
