---
components:
  - rx.ui.aspect_ratio
---
```python exec
import reflex as rx
```

# Aspect Ratio

`rx.ui.aspect_ratio` takes the props of `rx.aspect_ratio` and renders a `div` that keeps its content at a ratio whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.box(
    rx.ui.aspect_ratio(
        rx.ui.center(
            rx.ui.text("16 / 9"),
            style={
                "width": "100%",
                "height": "100%",
                "background_color": rx.ui.tokens.accent[4],
                "border_radius": rx.ui.tokens.radius[3],
            },
        ),
        ratio=16 / 9,
    ),
    style={"width": "320px"},
)
```

```python test
def test_ui_aspect_ratio_keeps_16_by_9(demo):
    expect(demo.get_by_text("16 / 9", exact=True)).to_be_visible()
    box = demo.locator("[data-radix-aspect-ratio-wrapper]").bounding_box()
    assert (box["width"], box["height"]) == (320, 180)
```
