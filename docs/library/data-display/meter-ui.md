---
components:
  - rx.ui.meter.root
  - rx.ui.meter.label
  - rx.ui.meter.value
  - rx.ui.meter.track
  - rx.ui.meter.indicator
---
```python exec
import reflex as rx
```

# Meter

`rx.ui.meter` shows a measurement within a known range, such as the storage used of a quota or a battery level. It renders the parts of UI SDK's meter, which has the `meter` role, formats the value for screen readers and for its text, and fills its track as far as the value. It looks like a progress bar; use `rx.ui.progress` for a task under way instead. Its styles are compiled at build time; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.meter(value=68, label="Storage used", width="100%")
```

```python test
def test_ui_meter_basic(demo):
    meter = demo.get_by_role("meter", name="Storage used")
    expect(meter).to_have_attribute("aria-valuenow", "68")
    expect(meter).to_have_attribute("aria-valuemin", "0")
    expect(meter).to_have_attribute("aria-valuemax", "100")
    expect(meter).to_have_attribute("aria-valuetext", "68%")
    expect(meter.locator('[data-slot="meter-label"]')).to_have_text("Storage used")
    expect(meter.locator('[data-slot="meter-value"]')).to_have_text("68%")
    fill = meter.evaluate(
        """el => Math.round(
            el.querySelector('[data-slot=meter-indicator]').getBoundingClientRect().width
            / el.querySelector('[data-slot=meter-track]').getBoundingClientRect().width * 100
        )"""
    )
    assert fill == 68
```

`label` names the meter, at the start of the line above the track, and its value is at the end. Without a label, give it an `aria_label`.

## Bound to State

```python demo exec
class UIMeterState(rx.State):
    used: int = 40

    @rx.event
    def use_more(self):
        self.used = min(self.used + 15, 100)


def ui_meter_state_example():
    return rx.ui.flex(
        rx.ui.meter(value=UIMeterState.used, label="Quota", width="100%"),
        rx.ui.button("Use more", on_click=UIMeterState.use_more),
        direction="column",
        spacing="3",
        width="100%",
    )
```

```python test
def test_ui_meter_bound_to_state(demo):
    meter = demo.get_by_role("meter", name="Quota")
    value = meter.locator('[data-slot="meter-value"]')
    expect(meter).to_have_attribute("aria-valuenow", "40")
    expect(value).to_have_text("40%")
    button = demo.get_by_role("button", name="Use more")
    button.click()
    expect(meter).to_have_attribute("aria-valuenow", "55")
    expect(meter).to_have_attribute("aria-valuetext", "55%")
    expect(value).to_have_text("55%")
    for expected in ["70", "85", "100", "100"]:
        button.click()
        expect(meter).to_have_attribute("aria-valuenow", expected)
    expect(value).to_have_text("100%")
```

## Range and Format

`min` and `max` bound the value, 0 and 100 by default; outside them the fill is clamped. `format` takes the options of `Intl.NumberFormat`: a percent style, the default, says where the value sits in the range, and any other style says the value itself. `locale` formats it in another language than the page's. `value_label` is what screen readers say when the formatted value says too little: `{value}`, `{formatted}`, `{percent}`, `{min}` and `{max}` are replaced.

```python demo
rx.ui.flex(
    rx.ui.meter(
        value=3.2,
        max=8,
        format={"style": "unit", "unit": "gigabyte", "maximumFractionDigits": 1},
        label="Memory",
    ),
    rx.ui.meter(
        value=3,
        max=12,
        format={"style": "decimal"},
        value_label="{value} of {max} files",
        label="Files",
    ),
    direction="column",
    spacing="4",
    width="100%",
)
```

```python test
def test_ui_meter_range_and_format(demo):
    memory = demo.get_by_role("meter", name="Memory")
    expect(memory).to_have_attribute("aria-valuemax", "8")
    expect(memory).to_have_attribute("aria-valuenow", "3.2")
    expect(memory).to_have_attribute("aria-valuetext", "3.2 GB")
    expect(memory.locator('[data-slot="meter-value"]')).to_have_text("3.2 GB")
    files = demo.get_by_role("meter", name="Files")
    expect(files).to_have_attribute("aria-valuemax", "12")
    expect(files).to_have_attribute("aria-valuenow", "3")
    expect(files).to_have_attribute("aria-valuetext", "3 of 12 files")
    expect(files.locator('[data-slot="meter-value"]')).to_have_text("3")
    fills = demo.get_by_role("meter").evaluate_all(
        """els => els.map(el => Math.round(
            el.querySelector('[data-slot=meter-indicator]').getBoundingClientRect().width
            / el.querySelector('[data-slot=meter-track]').getBoundingClientRect().width * 100
        ))"""
    )
    assert fills == [40, 25]
```

## Sizes, Variants and Colors

`size` is `"1"`, `"2"` or `"3"`, `variant` is `"surface"` (the default), `"classic"` or `"soft"`, as a progress bar's. `color_scheme` and `high_contrast` color the fill, and `radius` rounds the track.

```python demo
rx.ui.flex(
    rx.ui.meter(value=25, size="1", label="Small"),
    rx.ui.meter(value=50, variant="soft", color_scheme="green", label="Soft"),
    rx.ui.meter(value=75, size="3", variant="classic", radius="none", label="Classic"),
    rx.ui.meter(value=90, high_contrast=True, label="High contrast"),
    direction="column",
    spacing="4",
    width="100%",
)
```

```python test
def test_ui_meter_sizes_variants_and_colors(demo):
    meters = demo.get_by_role("meter")
    expect(meters.locator('[data-slot="meter-label"]')).to_have_text([
        "Small",
        "Soft",
        "Classic",
        "High contrast",
    ])
    expect(meters.locator('[data-slot="meter-value"]')).to_have_text([
        "25%",
        "50%",
        "75%",
        "90%",
    ])
    heights = meters.locator('[data-slot="meter-track"]').evaluate_all(
        "els => els.map(el => el.getBoundingClientRect().height)"
    )
    # Sizes 1, 2 (the default), 3 and 2.
    assert heights[0] < heights[1] < heights[2]
    assert heights[3] == heights[1]
```

## Parts

`rx.ui.meter(...)` is `rx.ui.meter.root` around `rx.ui.meter.label`, `rx.ui.meter.value` and `rx.ui.meter.track` with its `rx.ui.meter.indicator`. Every part is optional: compose them to place the text elsewhere. The value part shows the formatted value and is hidden from screen readers, which read the meter's own; the meter hands every part its size and variant, wherever it sits below it.

```python demo
rx.ui.meter.root(
    rx.ui.meter.track(rx.ui.meter.indicator()),
    rx.ui.meter.label("Battery"),
    rx.ui.meter.value(),
    value=82,
    color_scheme="grass",
    width="100%",
)
```

```python test
def test_ui_meter_composed_parts(demo):
    meter = demo.get_by_role("meter", name="Battery")
    expect(meter).to_have_attribute("aria-valuenow", "82")
    expect(meter.locator('[data-slot="meter-value"]')).to_have_text("82%")
    # The track comes first, above the label.
    track = meter.locator('[data-slot="meter-track"]').bounding_box()
    label = meter.locator('[data-slot="meter-label"]').bounding_box()
    assert track["y"] + track["height"] <= label["y"]
```

## Styling

Each part has UI SDK's `data-slot`: `meter`, `meter-label`, `meter-value`, `meter-track` and `meter-indicator`. The root sets `--meter-value`, where the value sits in the range as a percentage, and the indicator's width is the same. A `class_name` or a `style` lands on the part it is given to.

## Props

`rx.ui.meter.root`, which `rx.ui.meter` creates:

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `float` | The reading, between `min` and `max`. |
| `min` | `float` | The lowest value. 0 by default. |
| `max` | `float` | The highest value. 100 by default. |
| `format` | `dict` | The options of `Intl.NumberFormat` the value reads in. |
| `locale` | `str` | The locale the value is formatted in. |
| `value_label` | `str` | What screen readers say, with `{value}`, `{formatted}`, `{percent}`, `{min}` and `{max}`. |
| `size` | `"1" \| "2" \| "3"` | The size of the track and its text. |
| `variant` | `"classic" \| "surface" \| "soft"` | The look of the track. |
| `color_scheme` | accent color | The color of the fill. |
| `high_contrast` | `bool` | The fill in the darkest step of its color. |
| `radius` | `"none" \| "small" \| "medium" \| "large" \| "full"` | The corners of the track. |

`rx.ui.meter` also takes `label` (`str`), the text of its label part. The parts take no props of their own.
