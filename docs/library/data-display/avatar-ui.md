---
components:
  - rx.ui.avatar
---
```python exec
import reflex as rx
```

# Avatar

`rx.ui.avatar` takes the props of `rx.avatar` and renders an image with a fallback whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
    ),
    rx.ui.avatar(fallback="RX"),
    rx.ui.avatar(fallback="RX", variant="solid", radius="full"),
    spacing="3",
)
```

The fallback is in the page the server sends and shows until the image has
loaded. `rx.avatar` renders both once JavaScript has run.

## Sizes

```python demo
rx.ui.flex(
    *[rx.ui.avatar(fallback="RX", size=str(size)) for size in range(1, 7)],
    spacing="3",
    align="center",
)
```
