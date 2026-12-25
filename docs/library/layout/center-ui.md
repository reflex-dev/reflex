---
components:
  - rx.ui.center
---
```python exec
import reflex as rx
```

# Center

`rx.ui.center` takes the props of `rx.center` and renders a flex `div` that centers its children on both axes whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.center(
    rx.ui.text("Hello World!"),
    style={
        "height": "120px",
        "border_radius": rx.ui.tokens.radius[3],
        "background_color": rx.ui.tokens.accent[3],
    },
)
```

```python test
def test_ui_center_centers_its_child(demo):
    box = demo.locator(":scope > div")
    text = box.locator("p")
    expect(text).to_have_text("Hello World!")
    outer, inner = box.bounding_box(), text.bounding_box()
    assert outer["height"] == 120
    assert round(outer["x"] + outer["width"] / 2) == round(
        inner["x"] + inner["width"] / 2
    )
    assert round(outer["y"] + outer["height"] / 2) == round(
        inner["y"] + inner["height"] / 2
    )
```
