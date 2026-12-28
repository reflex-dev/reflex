---
components:
  - rx.ui.tooltip
---
```python exec
import reflex as rx
```

# Tooltip

`rx.ui.tooltip` takes the props of `rx.tooltip` and renders the parts of a UI SDK tooltip, which describes its trigger and shows while it is hovered or focused, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.tooltip(
    rx.ui.button("Hover over me"),
    content="This is the tooltip content.",
)
```

```python test
def test_ui_tooltip_shows_on_hover_and_focus(demo, page):
    button = demo.get_by_role("button", name="Hover over me")
    tooltip = page.get_by_role("tooltip")
    expect(tooltip).to_be_hidden()
    button.hover()
    expect(tooltip).to_have_text("This is the tooltip content.")
    expect(tooltip).to_be_visible()
    expect(button).to_have_accessible_description("This is the tooltip content.")
    page.mouse.move(0, 0, steps=10)
    expect(tooltip).to_be_hidden()
    # Focus from the keyboard shows it too.
    button.focus()
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Tab")
    expect(button).to_be_focused()
    expect(tooltip).to_be_visible()
    page.keyboard.press("Escape")
    expect(tooltip).to_be_hidden()
```

## Placement

```python demo
rx.ui.flex(
    *[
        rx.ui.tooltip(
            rx.ui.button(side, variant="outline"), content=f"On the {side}", side=side
        )
        for side in ["top", "right", "bottom", "left"]
    ],
    spacing="3",
)
```

```python test
def test_ui_tooltip_placement(demo, page):
    for side in ["top", "right", "bottom", "left"]:
        demo.get_by_role("button", name=side, exact=True).hover()
        tooltip = page.get_by_role("tooltip").filter(visible=True)
        expect(tooltip).to_have_text(f"On the {side}")
        expect(tooltip).to_have_attribute("data-side", side)
        page.mouse.move(0, 0, steps=10)
        expect(page.get_by_role("tooltip").filter(visible=True)).to_have_count(0)
```
