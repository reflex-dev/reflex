---
components:
  - rx.ui.skeleton
---
```python exec
import reflex as rx
```

# Skeleton

`rx.ui.skeleton` takes the props of `rx.skeleton` and renders a placeholder that hides its children while content loads whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.skeleton(rx.ui.button("Loading"), loading=True),
    rx.ui.skeleton(rx.ui.button("Loaded"), loading=False),
    rx.ui.skeleton(style={"width": "120px", "height": "24px"}),
    spacing="3",
    align="center",
)
```

```python test
def test_ui_skeleton_hides_loading_content(demo):
    # The loading button is hidden from screen readers and inert.
    expect(demo.get_by_role("button")).to_have_count(1)
    expect(demo.get_by_role("button")).to_have_accessible_name("Loaded")
    loading = demo.locator("[data-rx-skeleton]")
    expect(loading).to_have_count(2)
    expect(loading.first).to_have_text("Loading")
    expect(loading.first).to_have_attribute("inert", "")
    expect(loading.first).to_have_css("color", "rgba(0, 0, 0, 0)")
    box = loading.nth(1).bounding_box()
    assert (box["width"], box["height"]) == (120, 24)
```
