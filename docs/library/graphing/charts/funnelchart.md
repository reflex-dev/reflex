---
components:
  - rx.recharts.FunnelChart
  - rx.recharts.Funnel
title: Funnel Chart
meta_description: "Create funnel charts in Python with Reflex. Build interactive Recharts funnel charts to visualize conversion stages and user flow with custom colors, labels, and tooltips."
---

```python exec
import reflex as rx
import random

rx.toast.provider()
```

# Funnel Chart

Funnel charts in Reflex are built on [Recharts](https://recharts.org/), a React charting library, and created in pure Python. A funnel chart is a graphical representation used to visualize how data moves through a process. In a funnel chart, the dependent variable’s value diminishes in the subsequent stages of the process. It can be used to demonstrate the flow of users through a business or sales process.

## Simple Example

```python demo graphing
data = [
    {"value": 100, "name": "Sent", "fill": "#8884d8"},
    {"value": 80, "name": "Viewed", "fill": "#83a6ed"},
    {"value": 50, "name": "Clicked", "fill": "#8dd1e1"},
    {"value": 40, "name": "Add to Cart", "fill": "#82ca9d"},
    {"value": 26, "name": "Purchased", "fill": "#a4de6c"},
]


def funnel_simple():
    return rx.recharts.funnel_chart(
        rx.recharts.funnel(
            rx.recharts.label_list(
                position="right",
                data_key="name",
                fill="#000",
                stroke="none",
            ),
            data_key="value",
            data=data,
        ),
        width="100%",
        height=250,
    )
```

```python test
def test_funnel_labels_each_stage(demo):
    expect(demo.locator(".recharts-funnel-trapezoid")).to_have_count(5)
    expect(demo.locator(".recharts-label-list text")).to_have_text([
        "Sent",
        "Viewed",
        "Clicked",
        "Add to Cart",
        "Purchased",
    ])
```

## Event Triggers

Funnel chart supports `on_click`, `on_mouse_enter`, `on_mouse_leave` and `on_mouse_move` event triggers, allows you to interact with the funnel chart and perform specific actions based on user interactions.

```python demo graphing
data = [
    {"value": 100, "name": "Sent", "fill": "#8884d8"},
    {"value": 80, "name": "Viewed", "fill": "#83a6ed"},
    {"value": 50, "name": "Clicked", "fill": "#8dd1e1"},
    {"value": 40, "name": "Add to Cart", "fill": "#82ca9d"},
    {"value": 26, "name": "Purchased", "fill": "#a4de6c"},
]


def funnel_events():
    return rx.recharts.funnel_chart(
        rx.recharts.funnel(
            rx.recharts.label_list(
                position="right",
                data_key="name",
                fill="#000",
                stroke="none",
            ),
            data_key="value",
            data=data,
        ),
        on_click=rx.toast("Clicked on funnel chart"),
        on_mouse_enter=rx.toast("Mouse entered"),
        on_mouse_leave=rx.toast("Mouse left"),
        width="100%",
        height=250,
    )
```

```python test
def test_funnel_mouse_events_show_toasts(demo, page):
    demo.locator(".recharts-funnel-trapezoid").first.hover()
    expect(page.get_by_text("Mouse entered", exact=True).first).to_be_visible()
    demo.locator(".recharts-funnel-trapezoid").first.click()
    expect(page.get_by_text("Clicked on funnel chart")).to_be_visible()
    page.mouse.move(0, 0)
    expect(page.get_by_text("Mouse left", exact=True).first).to_be_visible()
```

## Dynamic Data

Here is an example of a funnel chart with a `State`. Here we have defined a function `randomize_data`, which randomly changes the data when the graph is clicked on using `on_click=FunnelState.randomize_data`.

```python exec
data = [
    {"value": 100, "name": "Sent", "fill": "#8884d8"},
    {"value": 80, "name": "Viewed", "fill": "#83a6ed"},
    {"value": 50, "name": "Clicked", "fill": "#8dd1e1"},
    {"value": 40, "name": "Add to Cart", "fill": "#82ca9d"},
    {"value": 26, "name": "Purchased", "fill": "#a4de6c"},
]
```

```python demo exec
class FunnelState(rx.State):
    data = data

    @rx.event
    def randomize_data(self):
        self.data[0]["value"] = 100
        for i in range(len(self.data) - 1):
            self.data[i + 1]["value"] = self.data[i]["value"] - random.randint(0, 20)


def funnel_state():
    return rx.recharts.funnel_chart(
        rx.recharts.funnel(
            rx.recharts.label_list(
                position="right",
                data_key="name",
                fill="#000",
                stroke="none",
            ),
            data_key="value",
            data=FunnelState.data,
            on_click=FunnelState.randomize_data,
        ),
        rx.recharts.graphing_tooltip(),
        width="100%",
        height=250,
    )
```

```python test
def test_clicking_funnel_randomizes_stages(demo, page):
    stages = demo.locator(".recharts-funnel-trapezoid path")
    expect(stages).to_have_count(5)
    expect(demo.locator(".recharts-label-list text")).to_have_text([
        "Sent",
        "Viewed",
        "Clicked",
        "Add to Cart",
        "Purchased",
    ])
    # Two drops of at most 20 leave Clicked at 60–100, never its initial 50.
    # The last stage, in contrast, can randomly return to its starting value.
    clicked = stages.nth(2)
    total = float(stages.first.get_attribute("width"))
    original = clicked.get_attribute("width")
    assert float(original) == pytest.approx(total * 0.5)
    stages.first.click()
    expect(clicked).not_to_have_attribute("width", original)
    # The width attribute holds the target while the SVG path is still animating.
    page.wait_for_function(
        "path => Math.abs(path.getBBox().width - Number(path.getAttribute('width'))) < 0.01",
        arg=clicked.element_handle(),
    )
    assert total * 0.6 <= float(clicked.get_attribute("width")) <= total
```

## Changing the Chart Animation

The `is_animation_active` prop can be used to turn off the animation, but defaults to `True`. `animation_begin` sets the delay before animation starts, `animation_duration` determines how long the animation lasts, and `animation_easing` defines the speed curve of the animation for smooth transitions.

```python demo graphing
data = [
    {"name": "Visits", "value": 5000, "fill": "#8884d8"},
    {"name": "Cart", "value": 3000, "fill": "#83a6ed"},
    {"name": "Checkout", "value": 2500, "fill": "#8dd1e1"},
    {"name": "Purchase", "value": 1000, "fill": "#82ca9d"},
]


def funnel_animation():
    return rx.recharts.funnel_chart(
        rx.recharts.funnel(
            data_key="value",
            data=data,
            animation_begin=300,
            animation_duration=9000,
            animation_easing="ease-in-out",
        ),
        rx.recharts.graphing_tooltip(),
        rx.recharts.legend(),
        width="100%",
        height=300,
    )
```

```python test
def test_animated_funnel_draws_stages(demo):
    expect(demo.locator(".recharts-funnel-trapezoid path")).to_have_count(4)
    expect(demo.locator(".recharts-funnel-trapezoid path").first).to_have_attribute(
        "name", "Visits"
    )


def test_animated_funnel_legend_lists_stages(demo):
    # Recharts sorts legend labels alphabetically.
    expect(demo.locator(".recharts-legend-item-text")).to_have_text([
        "Cart",
        "Checkout",
        "Purchase",
        "Visits",
    ])
```

## Related Charts

Explore more chart types you can build with Reflex and Recharts in pure Python:

- [Pie Chart](/docs/library/graphing/charts/piechart/)
- [Bar Chart](/docs/library/graphing/charts/barchart/)
- [Composed Chart](/docs/library/graphing/charts/composedchart/)
