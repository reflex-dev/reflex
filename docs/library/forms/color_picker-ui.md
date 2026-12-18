---
components:
  - rx.ui.color_picker
  - rx.ui.color_picker.root
  - rx.ui.color_picker.area
  - rx.ui.color_picker.area_canvas
  - rx.ui.color_picker.area_thumb
  - rx.ui.color_picker.slider
  - rx.ui.color_picker.slider_thumb
  - rx.ui.color_picker.swatch
  - rx.ui.color_picker.input
  - rx.ui.color_picker.channel_input
  - rx.ui.color_picker.eye_dropper
  - rx.ui.color_picker.swatches
  - rx.ui.color_picker.swatch_item
---
```python exec
import reflex as rx
```

# Color Picker

`rx.ui.color_picker` chooses a color by dragging across an area and along sliders, typing any CSS color, picking a preset or picking a color from the screen. It renders the parts of a UI SDK color picker, whose styles are compiled at build time, and its value is a CSS color as text, like `"#0ea5e9"`. [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`on_value_change` fires on every step of a drag or a key; `on_value_commit` fires once the drag, the key press or the typed color ends, so save there.

```python demo exec
class UIColorPickerState(rx.State):
    color: str = "#0ea5e9"
    saved: str = "#0ea5e9"

    @rx.event
    def set_color(self, color: str):
        self.color = color

    @rx.event
    def save(self, color: str):
        self.saved = color


def ui_color_picker_example():
    return rx.ui.flex(
        rx.ui.color_picker(
            value=UIColorPickerState.color,
            on_value_change=UIColorPickerState.set_color,
            on_value_commit=UIColorPickerState.save,
            presets=[
                "#ef4444",
                "#f97316",
                "#eab308",
                "#22c55e",
                "#0ea5e9",
                "#6366f1",
                "#a855f7",
                "#ec4899",
            ],
            aria_label="Brand color",
        ),
        rx.ui.text("Saved: ", UIColorPickerState.saved),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_color_picker_changes_and_saves(demo):
    picker = demo.get_by_role("group", name="Brand color")
    field = picker.get_by_role("textbox", name="Color")
    saved = demo.locator("p")
    presets = picker.get_by_role("listbox", name="Presets")
    expect(field).to_have_value("#0ea5e9")
    expect(saved).to_have_text("Saved: #0ea5e9")
    expect(presets.get_by_role("option")).to_have_count(8)
    expect(presets.locator('[aria-selected="true"]')).to_have_accessible_name("blue")
    expect(picker.get_by_role("img")).to_have_accessible_name("blue")
    expect(
        picker.get_by_role("button", name="Pick a color from the screen")
    ).to_be_visible()
    presets.get_by_role("option", name="vivid red").click()
    expect(field).to_have_value("#ef4444")
    expect(saved).to_have_text("Saved: #ef4444")
    expect(picker.get_by_role("img")).to_have_accessible_name("vivid red")
    # A typed color is read on Enter.
    field.fill("#22c55e")
    field.press("Enter")
    expect(saved).to_have_text("Saved: #22c55e")
    expect(presets.locator('[aria-selected="true"]')).to_have_accessible_name("green")
    hue = picker.get_by_role("slider", name="Hue")
    expect(hue).to_have_attribute("aria-valuetext", "142 degrees")
    hue.press("ArrowRight")
    expect(hue).to_have_attribute("aria-valuetext", "143 degrees")
    expect(field).not_to_have_value("#22c55e")
    expect(saved).to_have_text("Saved: " + field.input_value())
    expect(presets.locator('[aria-selected="true"]')).to_have_count(0)
```

The high-level `rx.ui.color_picker` holds an area for saturation and brightness, a swatch beside a hue slider, a text input that reads any CSS color on Enter, and an eye dropper, which browsers that can't pick from the screen hide. `presets` adds a list of preset colors, and `alpha=True` a slider for the alpha. Name the picker with `aria_label`.

## Composing the Parts

Every part is optional: use the ones the picker needs.

```python demo
rx.ui.color_picker.root(
    rx.ui.color_picker.area(rx.ui.color_picker.area_thumb()),
    rx.ui.color_picker.slider(rx.ui.color_picker.slider_thumb(), channel="hue"),
    rx.ui.color_picker.slider(rx.ui.color_picker.slider_thumb(), channel="alpha"),
    rx.ui.flex(
        rx.ui.color_picker.swatch(),
        rx.ui.color_picker.channel_input(channel="red", aria_label="Red"),
        rx.ui.color_picker.channel_input(channel="green", aria_label="Green"),
        rx.ui.color_picker.channel_input(channel="blue", aria_label="Blue"),
        rx.ui.color_picker.channel_input(channel="alpha", aria_label="Alpha"),
        spacing="2",
        align="center",
    ),
    space="srgb",
    default_value="rgb(14 165 233 / 80%)",
    aria_label="Overlay color",
)
```

```python test
def test_ui_color_picker_composed_parts(demo):
    picker = demo.get_by_role("group", name="Overlay color")
    hidden = picker.locator('input[type="hidden"]')
    expect(hidden).to_have_value("rgb(14 165 233 / 80%)")
    expect(picker.get_by_role("slider", name="Red and green")).to_have_attribute(
        "aria-valuetext", "Red 14, Green 165"
    )
    # In the srgb space the hue slider edits the third channel, blue.
    expect(picker.get_by_role("slider")).to_have_count(3)
    expect(picker.get_by_role("slider", name="Blue")).to_have_attribute(
        "aria-valuenow", "233"
    )
    for name, value in [
        ("Red", "14"),
        ("Green", "165"),
        ("Blue", "233"),
        ("Alpha", "80"),
    ]:
        expect(picker.get_by_role("spinbutton", name=name)).to_have_value(value)
    expect(picker.get_by_role("img")).to_have_accessible_name("blue, 80% opaque")
    red = picker.get_by_role("spinbutton", name="Red")
    red.fill("255")
    red.press("Enter")
    # The picker writes the alpha of a value it changed as a number.
    expect(hidden).to_have_value("rgb(255 165 233 / 0.8)")
    expect(picker.get_by_role("slider", name="Red and green")).to_have_attribute(
        "aria-valuetext", "Red 255, Green 165"
    )
    picker.get_by_role("slider", name="Alpha").press("ArrowLeft")
    expect(hidden).to_have_value("rgb(255 165 233 / 0.79)")
    expect(picker.get_by_role("spinbutton", name="Alpha")).to_have_value("79")
```

- `root` holds the value and is a group around the parts.
- `area` edits two channels: `x` across and `y` up, saturation and brightness in the default space. A press moves its thumb there and starts a drag.
- `area_canvas` paints the area pixel by pixel, for channels no gradient can draw, like OKLCH's chroma and lightness. Put it before the thumb.
- `area_thumb` shows where the color sits in the area. Screen readers hear it as a slider for both channels.
- `slider` edits one `channel`, like `"hue"` or `"alpha"`, along its `orientation`. `slider_thumb` shows where the channel sits.
- `swatch` shows the color, named for screen readers, like "vivid blue".
- `input` reads any CSS color when Enter is pressed or it is left. Text that isn't a color goes back to the value.
- `channel_input` edits one `channel` as a number, in the units people read it in, like 0 to 255 for red.
- `eye_dropper` picks a color from anywhere on the screen. It shows an eye dropper unless it is given children, and it is hidden where the browser can't pick one (`data-unsupported`).
- `swatches` is a list of presets, one tab stop the arrow keys move through, and `swatch_item` one preset `value`, selected while the picker's color looks the same however either is written.

The size and the variant of the root reach its parts.

## Spaces and Formats

`space` decides which channels the parts edit, and how the value is written:

| `space` | Area, across and up | Value written as |
| --- | --- | --- |
| `"hsv"` (default) | saturation, brightness | hex, like `#0ea5e9` |
| `"hsl"` | saturation, lightness | `hsl(198.63 88.66% 48.43%)` |
| `"srgb"` | red, green | `rgb(14 165 233)` |
| `"oklch"` | chroma, lightness | `oklch(0.6847 0.1479 237.32)` |

`format` writes the value another way, like `format="hex"` in any space. `gamut` sets the colors the value can hold: `"srgb"` by default, `"p3"` for wide-gamut screens, or `False` for any color. While a drag holds a color outside it, the parts carry `data-out-of-gamut` and the thumbs draw a dashed ring.

OKLCH spaces its colors evenly for the eye; no gradient can draw its edge, so its area takes a canvas:

```python demo
rx.ui.color_picker.root(
    rx.ui.flex(
        rx.ui.color_picker.area(
            rx.ui.color_picker.area_canvas(),
            rx.ui.color_picker.area_thumb(),
        ),
        rx.ui.color_picker.slider(
            rx.ui.color_picker.slider_thumb(), channel="hue", orientation="vertical"
        ),
        spacing="3",
    ),
    rx.ui.color_picker.input(aria_label="Color"),
    space="oklch",
    default_value="oklch(0.7 0.15 250)",
    aria_label="Accent",
)
```

```python test
def test_ui_color_picker_oklch(demo):
    picker = demo.get_by_role("group", name="Accent")
    field = picker.get_by_role("textbox", name="Color")
    expect(picker.locator("canvas")).to_have_count(1)
    expect(field).to_have_value("oklch(0.7 0.15 250)")
    expect(picker.get_by_role("slider", name="Chroma and lightness")).to_have_attribute(
        "aria-valuetext", "Chroma 0.15, Lightness 70%"
    )
    hue = picker.get_by_role("slider", name="Hue")
    expect(hue).to_have_attribute("aria-orientation", "vertical")
    hue.press("ArrowUp")
    expect(hue).to_have_attribute("aria-valuetext", "251 degrees")
    expect(field).to_have_value("oklch(0.7 0.15 251)")
    field.fill("oklch(0.5 0.1 120)")
    field.press("Enter")
    expect(hue).to_have_attribute("aria-valuetext", "120 degrees")
    expect(picker.get_by_role("slider", name="Chroma and lightness")).to_have_attribute(
        "aria-valuetext", "Chroma 0.1, Lightness 50%"
    )
```

## Sizes and Variants

`size` (`"1"` to `"3"`) sizes the thumbs, the sliders, the area, the swatch and the inputs. `variant` (`"classic"`, `"surface"` or `"soft"`) draws the text inputs as a text field of that variant, `color_scheme` sets the accent of soft inputs and of the focus rings, and `radius` rounds every part.

```python demo
rx.ui.flex(
    rx.ui.color_picker(default_value="#22c55e", size="1", aria_label="Small"),
    rx.ui.color_picker(
        default_value="#a855f7",
        size="3",
        variant="soft",
        color_scheme="purple",
        radius="full",
        aria_label="Large",
    ),
    spacing="5",
    wrap="wrap",
)
```

```python test
def test_ui_color_picker_sizes_and_variants(demo):
    small = demo.get_by_role("group", name="Small")
    large = demo.get_by_role("group", name="Large")
    expect(small.get_by_role("textbox", name="Color")).to_have_value("#22c55e")
    expect(large.get_by_role("textbox", name="Color")).to_have_value("#a855f7")
    expect(small.get_by_role("img")).to_have_accessible_name("green")
    expect(large.get_by_role("img")).to_have_accessible_name("vivid purple")
    small_area = small.locator('[data-slot="color-picker-area"]').bounding_box()
    large_area = large.locator('[data-slot="color-picker-area"]').bounding_box()
    assert small_area["height"] < large_area["height"]
    small_thumb = small.get_by_role("slider", name="Hue").bounding_box()
    large_thumb = large.get_by_role("slider", name="Hue").bounding_box()
    assert small_thumb["height"] < large_thumb["height"]
```

## Disabled and Read-Only

`disabled` disables every part: they can't be focused or changed, and the value isn't submitted. `read_only` keeps the parts focusable and the value submitted, but stops changes.

```python demo
rx.ui.flex(
    rx.ui.color_picker(default_value="#0ea5e9", disabled=True, aria_label="Disabled"),
    rx.ui.color_picker.root(
        rx.ui.color_picker.swatch(),
        rx.ui.color_picker.input(aria_label="Color"),
        default_value="#0ea5e9",
        read_only=True,
        aria_label="Read-only",
    ),
    spacing="5",
    wrap="wrap",
)
```

```python test
def test_ui_color_picker_disabled_and_read_only(demo):
    disabled = demo.get_by_role("group", name="Disabled")
    read_only = demo.get_by_role("group", name="Read-only")
    expect(disabled.get_by_role("textbox", name="Color")).to_be_disabled()
    expect(
        disabled.get_by_role("button", name="Pick a color from the screen")
    ).to_be_disabled()
    for slider in disabled.get_by_role("slider").all():
        expect(slider).to_have_attribute("aria-disabled", "true")
        expect(slider).to_have_attribute("tabindex", "-1")
    field = read_only.get_by_role("textbox", name="Color")
    expect(field).to_be_enabled()
    expect(field).to_be_editable(editable=False)
    expect(read_only.locator('input[type="hidden"]')).to_have_value("#0ea5e9")
    field.focus()
    expect(field).to_be_focused()
    field.press("Backspace")
    expect(field).to_have_value("#0ea5e9")
```

## Forms

The picker renders a hidden input that a form submits under `name`, like `#f97316`. A form reset returns it to `default_value`, and `form` joins a form by its id. `required` marks the picker with `data-required`; a picker always has a value, so it never blocks a form.

```python demo exec
class UIColorPickerFormState(rx.State):
    data: dict = {}

    @rx.event
    def submit(self, data: dict):
        self.data = data


def ui_color_picker_form_example():
    return rx.ui.form.root(
        rx.ui.flex(
            rx.ui.color_picker(
                name="brand", default_value="#f97316", aria_label="Brand color"
            ),
            rx.ui.button("Submit", type="submit"),
            rx.ui.text(UIColorPickerFormState.data.to_string()),
            direction="column",
            spacing="3",
        ),
        on_submit=UIColorPickerFormState.submit,
    )
```

```python test
def test_ui_color_picker_in_form(demo):
    picker = demo.get_by_role("group", name="Brand color")
    data = demo.locator("p")
    expect(data).to_have_text("{}")
    demo.get_by_role("button", name="Submit").click()
    expect(data).to_have_text('{"brand":"#f97316"}')
    field = picker.get_by_role("textbox", name="Color")
    field.fill("#6366f1")
    field.press("Enter")
    expect(picker.locator('input[type="hidden"]')).to_have_value("#6366f1")
    demo.get_by_role("button", name="Submit").click()
    expect(data).to_have_text('{"brand":"#6366f1"}')
```

## Colors as Data

`rx.ui.color` computes with colors in the browser, with the color helpers of UI SDK. Each function takes CSS colors, as text or bound to state, and returns a Var that follows them; text that isn't a color gives null.

- `rx.ui.color.format(color, to=None, precision=None)` writes a color in a format: `"hex"`, or a space in its CSS syntax, like `"oklch"`. `precision` is the significant digits of each channel, 5 by default.
- `rx.ui.color.convert(color, space, precision=None)` writes it in another space, such as `"hsl"`, `"lab"` or `"display-p3"`.
- `rx.ui.color.to_gamut(color, gamut="srgb", to=None, precision=None)` gives the closest color a screen can show, keeping its lightness and hue, and `rx.ui.color.is_in_gamut(color, gamut="srgb")` says whether it already fits.
- `rx.ui.color.mix(first, second, amount=0.5, space=None, hue=None, to=None, precision=None)` mixes two colors as CSS `color-mix()` does, in Oklab unless `space` says otherwise; `hue` is `"shorter"`, `"longer"`, `"increasing"` or `"decreasing"`.
- `rx.ui.color.contrast_ratio(first, second)` gives the WCAG 2 contrast ratio, from 1 to 21: text needs 4.5 against its background. Round a ratio or a distance before showing it, as with `round(ratio, 2)`: the server that renders the page first and the browser can differ in its last digit, which React reports as text that does not match.
- `rx.ui.color.distance(first, second)` says how different two colors look, as their distance in Oklab; about 0.02 is the smallest difference most people notice.
- `rx.ui.color.is_color(text)` says whether a text is a CSS color.

```python demo exec
class UIColorDataState(rx.State):
    color: str = "#6366f1"

    @rx.event
    def set_color(self, color: str):
        self.color = color


def ui_color_data_example():
    return rx.ui.flex(
        rx.ui.color_picker(
            value=UIColorDataState.color,
            on_value_change=UIColorDataState.set_color,
            aria_label="Color",
        ),
        rx.ui.data_list.root(
            rx.ui.data_list.item(
                rx.ui.data_list.label("OKLCH"),
                rx.ui.data_list.value(
                    rx.ui.color.format(UIColorDataState.color, "oklch", precision=3)
                ),
            ),
            rx.ui.data_list.item(
                rx.ui.data_list.label("Contrast on white"),
                rx.ui.data_list.value(
                    round(
                        rx.ui.color.contrast_ratio(UIColorDataState.color, "white"), 2
                    ).to_string()
                ),
            ),
            rx.ui.data_list.item(
                rx.ui.data_list.label("Tint"),
                rx.ui.data_list.value(
                    rx.ui.color.mix(UIColorDataState.color, "white", 0.5, to="hex")
                ),
            ),
        ),
        spacing="5",
        wrap="wrap",
    )
```

```python test
def test_ui_color_picker_colors_as_data(demo):
    picker = demo.get_by_role("group", name="Color")
    values = demo.locator("dd")
    expect(demo.locator("dt")).to_have_text(["OKLCH", "Contrast on white", "Tint"])
    expect(values).to_have_text(["oklch(0.59 0.2 277)", "4.47", "#abb6fd"])
    field = picker.get_by_role("textbox", name="Color")
    field.fill("#000000")
    field.press("Enter")
    # Mixed in Oklab, half black and half white is #636363.
    expect(values).to_have_text(["oklch(0 0 0)", "21", "#636363"])
```

## Styling

Each part keeps the `data-slot` of UI SDK, such as `color-picker-area`, and its state attributes: `data-disabled`, `data-readonly`, `data-required` and `data-out-of-gamut` on every part, `data-orientation` and `data-channel` on a slider and its thumb, `data-selected` on a preset, and `data-unsupported` on an eye dropper the browser can't use. UI SDK writes the color as `--color-picker-color` on every part (a preset's own color on a preset), the gradients of the area as `--color-area-background` and of a slider as `--color-slider-background`, and where a slider's thumb is as `--color-slider-thumb-position`.

```python demo
rx.ui.color_picker.root(
    rx.ui.color_picker.swatches(
        *[
            rx.ui.color_picker.swatch_item(value=color, border_radius="9999px")
            for color in ["#ef4444", "#22c55e", "#0ea5e9", "#a855f7"]
        ],
        grid_template_columns="repeat(4, 32px)",
        aria_label="Presets",
    ),
    default_value="#22c55e",
    aria_label="Label color",
)
```

```python test
def test_ui_color_picker_preset_swatches(demo, page):
    picker = demo.get_by_role("group", name="Label color")
    presets = picker.get_by_role("listbox", name="Presets")
    hidden = picker.locator('input[type="hidden"]')
    options = presets.get_by_role("option")
    expect(options).to_have_count(4)
    for option, name in zip(
        options.all(), ["vivid red", "green", "blue", "vivid purple"]
    ):
        expect(option).to_have_accessible_name(name)
        expect(option).to_have_css("border-radius", "9999px")
    expect(presets.locator('[aria-selected="true"]')).to_have_accessible_name("green")
    presets.get_by_role("option", name="blue").click()
    expect(hidden).to_have_value("#0ea5e9")
    expect(presets.locator('[aria-selected="true"]')).to_have_accessible_name("blue")
    # One tab stop the arrow keys move through.
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    expect(hidden).to_have_value("#a855f7")
    expect(presets.locator('[aria-selected="true"]')).to_have_accessible_name(
        "vivid purple"
    )
```

## Not Available From Python

UI SDK's `controller`, which sets the color from anywhere in JavaScript, its `debug` logging and the render functions of the parts are not exposed. Set the value through state with `value` and `on_value_change` instead.
