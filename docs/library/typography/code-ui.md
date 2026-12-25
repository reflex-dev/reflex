---
components:
  - rx.ui.code
---
```python exec
import reflex as rx
```

# Code

`rx.ui.code` takes the props of `rx.code` and renders a `code` element whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.text("Install it with ", rx.ui.code("pip install 'reflex[ui]'"), ".")
```

```python test
def test_ui_code_inside_text(demo):
    text = demo.get_by_role("paragraph")
    expect(text).to_have_text("Install it with pip install 'reflex[ui]'.")
    expect(text.get_by_role("code")).to_have_text("pip install 'reflex[ui]'")
    expect(text.get_by_role("code")).to_have_attribute("data-variant", "soft")
```

## Variants

```python demo
rx.ui.flex(
    rx.ui.code("solid", variant="solid"),
    rx.ui.code("soft", variant="soft"),
    rx.ui.code("outline", variant="outline"),
    rx.ui.code("ghost", variant="ghost"),
    spacing="3",
)
```

```python test
def test_ui_code_variants(demo):
    codes = demo.get_by_role("code")
    expect(codes).to_have_text(["solid", "soft", "outline", "ghost"])
    for index, variant in enumerate(["solid", "soft", "outline", "ghost"]):
        expect(codes.nth(index)).to_have_attribute("data-variant", variant)
    expect(codes.last).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    expect(codes.first).to_have_css("color", "rgb(255, 255, 255)")
```
