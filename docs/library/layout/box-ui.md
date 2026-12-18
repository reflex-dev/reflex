---
components:
  - rx.ui.box
---
```python exec
import reflex as rx
```

# Box

`rx.ui.box` takes the props of `rx.box` and renders a plain `div` whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

A box has no styles of its own beyond `display: block`. Give it styles with
keyword arguments or `style`; tokens keep it on the theme's scales.

```python demo
rx.ui.box(
    "A box with a border and padding.",
    style={
        "padding": rx.ui.tokens.space[4],
        "border": f"1px solid {rx.ui.tokens.gray[6]}",
        "border_radius": rx.ui.tokens.radius[3],
        "background_color": rx.ui.tokens.accent[2],
    },
)
```

```python test
def test_ui_box_styles(demo):
    box = demo.locator(":scope > div")
    expect(box).to_have_text("A box with a border and padding.")
    expect(box).to_have_css("display", "block")
    expect(box).to_have_css("padding", "16px")
    expect(box).to_have_css("border-top-width", "1px")
    expect(box).to_have_css("border-top-style", "solid")
```

## Responsive Styles

```python demo
rx.ui.box(
    "Wider screens give this box more padding.",
    style={
        "padding": rx.breakpoints(initial="8px", md="32px"),
        "background_color": rx.ui.tokens.gray[3],
        "border_radius": rx.ui.tokens.radius[2],
    },
)
```

```python test
def test_ui_box_responsive_padding(demo, page):
    box = demo.locator(":scope > div")
    expect(box).to_have_text("Wider screens give this box more padding.")
    expect(box).to_have_css("padding", "32px")
    page.set_viewport_size({"width": 400, "height": 800})
    expect(box).to_have_css("padding", "8px")
```

The spacing shorthands of Radix Themes, such as `p="4"`, are not CSS
properties: `rx.box` passes them on and the browser ignores them, and
`rx.ui.box` raises a `StyleError` that names the style to use instead. See
[What Is Not Supported](/rx-ui/styling/#what-is-not-supported).
