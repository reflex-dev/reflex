---
components:
  - rx.ui.progress
---
```python exec
import reflex as rx
```

# Progress

`rx.ui.progress` takes the props of `rx.progress` and renders a `div` with the progressbar role whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.progress(value=50)
```

```python test
def test_ui_progress_value(demo):
    bar = demo.get_by_role("progressbar")
    expect(bar).to_have_attribute("aria-valuenow", "50")
    expect(bar).to_have_attribute("aria-valuetext", "50%")
    fill = bar.evaluate(
        """el => {
            const track = el.getBoundingClientRect();
            const indicator = el.firstElementChild.getBoundingClientRect();
            return Math.round((indicator.right - track.left) / track.width * 100);
        }"""
    )
    assert fill == 50
```

## Size, Variant and Color

```python demo
rx.ui.flex(
    rx.ui.progress(value=25, size="1"),
    rx.ui.progress(value=50, size="2", variant="soft"),
    rx.ui.progress(value=75, size="3", color_scheme="orange"),
    direction="column",
    spacing="4",
    style={"width": "100%"},
)
```

```python test
def test_ui_progress_sizes_variants_and_colors(demo):
    bars = demo.get_by_role("progressbar")
    values = bars.evaluate_all("els => els.map(el => el.getAttribute('aria-valuenow'))")
    assert values == ["25", "50", "75"]
    heights = bars.evaluate_all(
        "els => els.map(el => el.getBoundingClientRect().height)"
    )
    assert heights[0] < heights[1] < heights[2]
    fills = bars.evaluate_all(
        """els => els.map(el => {
            const track = el.getBoundingClientRect();
            const indicator = el.firstElementChild.getBoundingClientRect();
            return Math.round((indicator.right - track.left) / track.width * 100);
        })"""
    )
    assert fills == [25, 50, 75]
```

## Indeterminate

Without a `value` the bar shows indeterminate progress.

```python demo
rx.ui.progress()
```

```python test
def test_ui_progress_indeterminate(demo):
    bar = demo.get_by_role("progressbar")
    expect(bar).to_have_attribute("data-state", "indeterminate")
    expect(bar).not_to_have_attribute("aria-valuenow", re.compile(".*"))
```
