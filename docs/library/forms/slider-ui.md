---
components:
  - rx.ui.slider
---
```python exec
import reflex as rx
```

# Slider

`rx.ui.slider` takes the props of `rx.slider` and renders the parts of a UI SDK slider, a thumb per value, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`on_value_commit` fires when a thumb is released; `on_change` fires as it
moves.

```python demo exec
class UISliderState(rx.State):
    value: int = 50

    @rx.event
    def set_end(self, value: list[int | float]):
        self.value = value[0]


def ui_slider_example():
    return rx.ui.flex(
        rx.ui.heading(UISliderState.value, as_="h3", size="4"),
        rx.ui.slider(default_value=50, on_change=UISliderState.set_end.throttle(100)),
        direction="column",
        spacing="3",
        style={"width": "100%"},
    )
```

```python test
def test_ui_slider_updates_heading(demo, page, event_count):
    slider = demo.get_by_role("slider")
    heading = demo.get_by_role("heading", level=3)
    expect(heading).to_have_text("50")
    expect(slider).to_have_value("50")
    slider.focus()
    slider.press("ArrowRight")
    expect(slider).to_have_value("51")
    expect(heading).to_have_text("51")
    # Let the 100 ms throttle pass before the next change.
    page.clock.run_for(200)
    slider.press("End")
    expect(slider).to_have_value("100")
    expect(heading).to_have_text("100")
```

## Range

```python demo
rx.ui.slider(default_value=[25, 75], style={"width": "100%"})
```

```python test
def test_ui_slider_range_thumbs_stop_at_neighbours(demo):
    low = demo.get_by_role("slider", name="Minimum")
    high = demo.get_by_role("slider", name="Maximum")
    expect(low).to_have_value("25")
    expect(high).to_have_value("75")
    low.focus()
    low.press("End")
    expect(low).to_have_value("75")
    high.focus()
    high.press("Shift+ArrowRight")
    expect(high).to_have_value("85")
    expect(demo.locator('[data-slot="slider-input"]')).to_have_value("75/85")
```

The thumbs of a range stop at their neighbours, and Shift with an arrow key
moves a thumb by ten steps.

## Sizes and Variants

```python demo
rx.ui.flex(
    rx.ui.slider(default_value=25, size="1"),
    rx.ui.slider(default_value=50, size="2", variant="soft"),
    rx.ui.slider(default_value=75, size="3", color_scheme="orange"),
    direction="column",
    spacing="4",
    style={"width": "100%"},
)
```

```python test
def test_ui_slider_sizes_and_variants(demo):
    sliders = demo.get_by_role("slider")
    expect(sliders).to_have_count(3)
    tracks = demo.locator('[data-slot="slider-track"]')
    for index, (value, height) in enumerate([
        ("25", "6px"),
        ("50", "8px"),
        ("75", "10px"),
    ]):
        expect(sliders.nth(index)).to_have_value(value)
        expect(tracks.nth(index)).to_have_css("height", height)
```
