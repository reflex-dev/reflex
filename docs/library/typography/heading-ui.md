---
components:
  - rx.ui.heading
---
```python exec
import reflex as rx
```

# Heading

`rx.ui.heading` takes the props of `rx.heading` and renders an `h1`, or the level `as_` names, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.heading("The quick brown fox jumps over the lazy dog.", as_="h2")
```

```python test
def test_ui_heading_renders_level(demo):
    heading = demo.get_by_role("heading", level=2)
    expect(heading).to_have_text("The quick brown fox jumps over the lazy dog.")
    expect(heading).to_have_css("font-size", "24px")
```

## Size and Weight

```python demo
rx.ui.flex(
    rx.ui.heading("Size 3", size="3", as_="h3"),
    rx.ui.heading("Size 6", size="6", as_="h3"),
    rx.ui.heading("Size 8, light", size="8", weight="light", as_="h3"),
    direction="column",
    spacing="2",
)
```

```python test
def test_ui_heading_sizes_and_weight(demo):
    headings = demo.get_by_role("heading", level=3)
    expect(headings).to_have_text(["Size 3", "Size 6", "Size 8, light"])
    for index, size in enumerate(["16px", "24px", "35px"]):
        expect(headings.nth(index)).to_have_css("font-size", size)
    expect(headings.first).to_have_css("font-weight", "700")
    expect(headings.last).to_have_css("font-weight", "300")
```
