# rx.ui.color_picker

Choose a color, by dragging across an area and along sliders, typing it or picking a preset.

Human docs, with live demos: https://reflex.dev/docs/library/forms/color_picker/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.color_picker` | UI SDK's `ColorPicker` `[data-slot="color-picker"]` |   |
| `rx.ui.color_picker.root` | UI SDK's `ColorPicker` `[data-slot="color-picker"]` |   |
| `rx.ui.color_picker.area` | UI SDK's `ColorPickerArea` `[data-slot="color-picker-area"]` |   |
| `rx.ui.color_picker.area_canvas` | UI SDK's `ColorPickerAreaCanvas` |   |
| `rx.ui.color_picker.area_thumb` | UI SDK's `ColorPickerAreaThumb` `[data-slot="color-picker-area-thumb"]` |   |
| `rx.ui.color_picker.slider` | UI SDK's `ColorPickerSlider` `[data-slot="color-picker-slider"]` |   |
| `rx.ui.color_picker.slider_thumb` | UI SDK's `ColorPickerSliderThumb` `[data-slot="color-picker-slider-thumb"]` |   |
| `rx.ui.color_picker.swatch` | UI SDK's `ColorPickerSwatch` `[data-slot="color-picker-swatch"]` |   |
| `rx.ui.color_picker.input` | UI SDK's `ColorPickerInput` `[data-slot="color-picker-input"]` |   |
| `rx.ui.color_picker.channel_input` | UI SDK's `ColorPickerChannelInput` `[data-slot="color-picker-channel-input"]` |   |
| `rx.ui.color_picker.eye_dropper` | UI SDK's `ColorPickerEyeDropper` `[data-slot="color-picker-eye-dropper"]` |   |
| `rx.ui.color_picker.swatches` | UI SDK's `ColorPickerSwatches` `[data-slot="color-picker-swatches"]` |   |
| `rx.ui.color_picker.swatch_item` | UI SDK's `ColorPickerSwatchItem` `[data-slot="color-picker-swatch-item"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.color_picker`, `rx.ui.color_picker.root` | `str`, `ChangeDetails` | Fired while the value changes, on every step of a drag or a key, with the color as CSS. |
| `on_value_commit` | `rx.ui.color_picker`, `rx.ui.color_picker.root` | `str`, `ChangeDetails` | Fired once an interaction that changed the value ends: the pointer lifts, a key is pressed, a color is typed or a preset is picked. For saving. |
| `on_focus` | `rx.ui.color_picker.input`, `rx.ui.color_picker.channel_input` | `str` | Fired when the input gains focus |
| `on_blur` | `rx.ui.color_picker.input`, `rx.ui.color_picker.channel_input` | `str` | Fired when the input loses focus |
| `on_key_down` | `rx.ui.color_picker.input`, `rx.ui.color_picker.channel_input` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `rx.ui.color_picker.input`, `rx.ui.color_picker.channel_input` | `str`, `KeyInputInfo` | Fired when a key is released |
| `on_change` | `rx.ui.color_picker.input`, `rx.ui.color_picker.channel_input` | `str` | Fired when the input value changes |

## API Reference

### rx.ui.color_picker

A color picker with the usual parts: an area, a hue slider, a swatch and an input.

- Renders: UI SDK's `ColorPicker` `[data-slot="color-picker"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPicker` `[data-slot="color-picker"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the parts of the picker: "1" \| "2" \| "3". Defaults to "2". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the text inputs of the picker: "classic" \| "surface" \| "soft". Defaults to "surface". |
| `color_scheme` | `AccentColor` | Override the theme's accent color for the picker: the soft inputs and the focus of the thumbs. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | Override the theme radius for the picker: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `str` | The color, as CSS, like "#0ea5e9" or "oklch(0.62 0.19 259)". Pass it with on_value_change to control the picker. |
| `default_value` | `str` | The color at first, when uncontrolled. A form reset returns to it. Without one, the picker starts at black. |
| `space` | `"hsl" \| "hsv" \| "oklch" \| "srgb"` | The space the parts edit in, which decides their channels: "hsv" (hue, saturation, brightness; the default), "hsl" (hue, saturation, lightness), "srgb" (red, green, blue) or "oklch" (lightness, chroma, hue). It also decides how the value is written, unless format says. |
| `format` | `"display-p3" \| "hex" \| "hsl" \| "hwb" \| "lab" \| "lch" \| "oklab" \| "oklch" \| "srgb" \| "srgb-linear" \| "xyz-d50" \| "xyz-d65"` | How the value is written: "hex", or a space in its CSS syntax, like "oklch". |
| `gamut` | `"p3" \| "srgb" \| bool` | The colors the value can hold: "srgb" (the default), "p3" for the colors of wide-gamut screens, or False for any color. A drag can go past the edge; the value is the closest color inside it. |
| `disabled` | `bool` | Disables every part: they can't be focused or changed, and the value isn't submitted. |
| `read_only` | `bool` | Keeps the parts focusable and the value submitted, but stops changes. |
| `required` | `bool` | Marks the picker required, with data-required. A picker always has a value, so it never blocks a form. |
| `name` | `str` | The name the value submits under. Without one, the picker submits nothing. |
| `form` | `str` | The id of a form to belong to, when the picker isn't inside it. |
| `presets` | `Sequence[str]` | Preset colors, shown as swatches below the picker. |
| `alpha` | `bool` | Whether the picker has a slider for the alpha. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired while the value changes, on every step of a drag or a key, with the color as CSS. |
| `on_value_commit` | `str`, `ChangeDetails` | Fired once an interaction that changed the value ends: the pointer lifts, a key is pressed, a color is typed or a preset is picked. For saving. |

Styling hooks:

- Selector: `[data-slot="color-picker"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.

### rx.ui.color_picker.root

Choose a color, by dragging across an area and along sliders, typing it or picking a preset.

- Renders: UI SDK's `ColorPicker` `[data-slot="color-picker"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPicker` `[data-slot="color-picker"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the parts of the picker: "1" \| "2" \| "3". Defaults to "2". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the text inputs of the picker: "classic" \| "surface" \| "soft". Defaults to "surface". |
| `color_scheme` | `AccentColor` | Override the theme's accent color for the picker: the soft inputs and the focus of the thumbs. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | Override the theme radius for the picker: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `str` | The color, as CSS, like "#0ea5e9" or "oklch(0.62 0.19 259)". Pass it with on_value_change to control the picker. |
| `default_value` | `str` | The color at first, when uncontrolled. A form reset returns to it. Without one, the picker starts at black. |
| `space` | `"hsl" \| "hsv" \| "oklch" \| "srgb"` | The space the parts edit in, which decides their channels: "hsv" (hue, saturation, brightness; the default), "hsl" (hue, saturation, lightness), "srgb" (red, green, blue) or "oklch" (lightness, chroma, hue). It also decides how the value is written, unless format says. |
| `format` | `"display-p3" \| "hex" \| "hsl" \| "hwb" \| "lab" \| "lch" \| "oklab" \| "oklch" \| "srgb" \| "srgb-linear" \| "xyz-d50" \| "xyz-d65"` | How the value is written: "hex", or a space in its CSS syntax, like "oklch". |
| `gamut` | `"p3" \| "srgb" \| bool` | The colors the value can hold: "srgb" (the default), "p3" for the colors of wide-gamut screens, or False for any color. A drag can go past the edge; the value is the closest color inside it. |
| `disabled` | `bool` | Disables every part: they can't be focused or changed, and the value isn't submitted. |
| `read_only` | `bool` | Keeps the parts focusable and the value submitted, but stops changes. |
| `required` | `bool` | Marks the picker required, with data-required. A picker always has a value, so it never blocks a form. |
| `name` | `str` | The name the value submits under. Without one, the picker submits nothing. |
| `form` | `str` | The id of a form to belong to, when the picker isn't inside it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired while the value changes, on every step of a drag or a key, with the color as CSS. |
| `on_value_commit` | `str`, `ChangeDetails` | Fired once an interaction that changed the value ends: the pointer lifts, a key is pressed, a color is typed or a preset is picked. For saving. |

Styling hooks:

- Selector: `[data-slot="color-picker"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.

### rx.ui.color_picker.area

A surface for two channels: saturation across and brightness up, by default.

- Renders: UI SDK's `ColorPickerArea` `[data-slot="color-picker-area"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerArea` `[data-slot="color-picker-area"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `x` | `"alpha" \| "blue" \| "brightness" \| "chroma" \| "green" \| "hue" \| "lightness" \| "red" \| "saturation"` | The channel across, left to right. |
| `y` | `"alpha" \| "blue" \| "brightness" \| "chroma" \| "green" \| "hue" \| "lightness" \| "red" \| "saturation"` | The channel up, bottom to top. |

Styling hooks:

- Selector: `[data-slot="color-picker-area"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.
- rx.ui's own styles select it by `[data-disabled]`.

### rx.ui.color_picker.area_canvas

Paints the area pixel by pixel, for channels no gradient draws, like OKLCH's chroma by lightness.

- Renders: UI SDK's `ColorPickerAreaCanvas`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerAreaCanvas`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.color_picker.area_thumb

The thumb of the area: a slider screen readers hear as both channels.

- Renders: UI SDK's `ColorPickerAreaThumb` `[data-slot="color-picker-area-thumb"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerAreaThumb` `[data-slot="color-picker-area-thumb"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="color-picker-area-thumb"]`
- `data-area-thumb`: Present on the area's thumb, which a press on the area moves and focuses.
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.
- rx.ui's own styles select it by `[data-out-of-gamut]`, `:focus-visible`, `:active`, `[data-disabled]`.

### rx.ui.color_picker.slider

A track for one channel, like the hue or the alpha.

- Renders: UI SDK's `ColorPickerSlider` `[data-slot="color-picker-slider"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerSlider` `[data-slot="color-picker-slider"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `channel` | `"alpha" \| "blue" \| "brightness" \| "chroma" \| "green" \| "hue" \| "lightness" \| "red" \| "saturation"` | The channel the slider edits, like "hue" or "alpha". |
| `orientation` | `"horizontal" \| "vertical"` | The axis of the slider: "horizontal" (the default) or "vertical", which grows upward. |

Styling hooks:

- Selector: `[data-slot="color-picker-slider"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-orientation` (`horizontal`, `vertical`): The slider's axis.
- `data-channel` (`hue`, `saturation`, `brightness`, `lightness`, `chroma`, `red`, `green`, `blue`, `alpha`): The channel the part edits.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.
- rx.ui's own styles select it by `[data-orientation='vertical']`, `[data-channel='alpha']`, `[data-disabled]`.

### rx.ui.color_picker.slider_thumb

The thumb of a slider.

- Renders: UI SDK's `ColorPickerSliderThumb` `[data-slot="color-picker-slider-thumb"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerSliderThumb` `[data-slot="color-picker-slider-thumb"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="color-picker-slider-thumb"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-orientation` (`horizontal`, `vertical`): The slider's axis.
- `data-channel` (`hue`, `saturation`, `brightness`, `lightness`, `chroma`, `red`, `green`, `blue`, `alpha`): The channel the part edits.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.
- rx.ui's own styles select it by `[data-out-of-gamut]`, `:focus-visible`, `:active`, `[data-disabled]`, `[data-orientation='vertical']`.

### rx.ui.color_picker.swatch

The color itself, named for screen readers, like "vivid blue".

- Renders: UI SDK's `ColorPickerSwatch` `[data-slot="color-picker-swatch"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerSwatch` `[data-slot="color-picker-swatch"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="color-picker-swatch"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.

### rx.ui.color_picker.input

A text input that reads any CSS color on Enter or when it is left.

- Renders: UI SDK's `ColorPickerInput` `[data-slot="color-picker-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerInput` `[data-slot="color-picker-input"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `accept` | `str` | Accepted types of files when the input is file type |
| `alt` | `str` | Alternate text for input type="image" |
| `auto_complete` | `str` | Whether the input should have autocomplete enabled |
| `auto_focus` | `bool` | Automatically focuses the input when the page loads |
| `capture` | `"environment" \| "user" \| bool` | Captures media from the user (camera or microphone) |
| `checked` | `bool` | Indicates whether the input is checked (for checkboxes and radio buttons) |
| `default_checked` | `bool` | The initial value (for checkboxes and radio buttons) |
| `default_value` | `float \| int \| str` | The initial value for a text field |
| `disabled` | `bool` | Disables the input |
| `form` | `str` | Associates the input with a form (by id) |
| `form_action` | `str` | URL to send the form data to (for type="submit" buttons) |
| `form_enc_type` | `str` | How the form data should be encoded when submitting to the server (for type="submit" buttons) |
| `form_method` | `str` | HTTP method to use for sending form data (for type="submit" buttons) |
| `form_no_validate` | `bool` | Bypasses form validation when submitting (for type="submit" buttons) |
| `form_target` | `str` | Specifies where to display the response after submitting the form (for type="submit" buttons) |
| `list` | `str` | References a datalist for suggested options |
| `max` | `float \| int \| str` | Specifies the maximum value for the input |
| `max_length` | `float \| int` | Specifies the maximum number of characters allowed in the input |
| `min_length` | `float \| int` | Specifies the minimum number of characters required in the input |
| `min` | `float \| int \| str` | Specifies the minimum value for the input |
| `multiple` | `bool` | Indicates whether multiple values can be entered in an input of the type email or file |
| `name` | `str` | Name of the input, used when sending form data |
| `pattern` | `str` | Regex pattern the input's value must match to be valid |
| `placeholder` | `str` | Placeholder text in the input |
| `read_only` | `bool` | Indicates whether the input is read-only |
| `required` | `bool` | Indicates that the input is required |
| `size` | `float \| int \| str` | Specifies the visible width of a text control |
| `src` | `str` | URL for image inputs |
| `step` | `float \| int \| str` | Specifies the legal number intervals for an input |
| `type` | `"button" \| "checkbox" \| "color" \| "date" \| "datetime-local" \| "email" \| "file" \| "hidden" \| "image" \| "month" \| "number" \| "password" \| "radio" \| "range" \| "reset" \| "search" \| "submit" \| "tel" \| "text" \| "time" \| "url" \| "week"` | Specifies the type of input |
| `value` | `float \| int \| str` | Value of the input |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_focus` | `str` | Fired when the input gains focus |
| `on_blur` | `str` | Fired when the input loses focus |
| `on_key_down` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `str`, `KeyInputInfo` | Fired when a key is released |
| `on_change` | `str` | Fired when the input value changes |

Styling hooks:

- Selector: `[data-slot="color-picker-input"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.
- rx.ui's own styles select it by `:focus-visible`, `:disabled`, `[data-readonly]`.

### rx.ui.color_picker.channel_input

A number input for one channel, in the units people read it in, like 0 to 255 for red.

- Renders: UI SDK's `ColorPickerChannelInput` `[data-slot="color-picker-channel-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerChannelInput` `[data-slot="color-picker-channel-input"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `accept` | `str` | Accepted types of files when the input is file type |
| `alt` | `str` | Alternate text for input type="image" |
| `auto_complete` | `str` | Whether the input should have autocomplete enabled |
| `auto_focus` | `bool` | Automatically focuses the input when the page loads |
| `capture` | `"environment" \| "user" \| bool` | Captures media from the user (camera or microphone) |
| `checked` | `bool` | Indicates whether the input is checked (for checkboxes and radio buttons) |
| `default_checked` | `bool` | The initial value (for checkboxes and radio buttons) |
| `default_value` | `float \| int \| str` | The initial value for a text field |
| `disabled` | `bool` | Disables the input |
| `form` | `str` | Associates the input with a form (by id) |
| `form_action` | `str` | URL to send the form data to (for type="submit" buttons) |
| `form_enc_type` | `str` | How the form data should be encoded when submitting to the server (for type="submit" buttons) |
| `form_method` | `str` | HTTP method to use for sending form data (for type="submit" buttons) |
| `form_no_validate` | `bool` | Bypasses form validation when submitting (for type="submit" buttons) |
| `form_target` | `str` | Specifies where to display the response after submitting the form (for type="submit" buttons) |
| `list` | `str` | References a datalist for suggested options |
| `max` | `float \| int \| str` | Specifies the maximum value for the input |
| `max_length` | `float \| int` | Specifies the maximum number of characters allowed in the input |
| `min_length` | `float \| int` | Specifies the minimum number of characters required in the input |
| `min` | `float \| int \| str` | Specifies the minimum value for the input |
| `multiple` | `bool` | Indicates whether multiple values can be entered in an input of the type email or file |
| `name` | `str` | Name of the input, used when sending form data |
| `pattern` | `str` | Regex pattern the input's value must match to be valid |
| `placeholder` | `str` | Placeholder text in the input |
| `read_only` | `bool` | Indicates whether the input is read-only |
| `required` | `bool` | Indicates that the input is required |
| `size` | `float \| int \| str` | Specifies the visible width of a text control |
| `src` | `str` | URL for image inputs |
| `step` | `float \| int \| str` | Specifies the legal number intervals for an input |
| `type` | `"button" \| "checkbox" \| "color" \| "date" \| "datetime-local" \| "email" \| "file" \| "hidden" \| "image" \| "month" \| "number" \| "password" \| "radio" \| "range" \| "reset" \| "search" \| "submit" \| "tel" \| "text" \| "time" \| "url" \| "week"` | Specifies the type of input |
| `value` | `float \| int \| str` | Value of the input |
| `channel` | `"alpha" \| "blue" \| "brightness" \| "chroma" \| "green" \| "hue" \| "lightness" \| "red" \| "saturation"` | The channel the input edits, like "hue" or "alpha". |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_focus` | `str` | Fired when the input gains focus |
| `on_blur` | `str` | Fired when the input loses focus |
| `on_key_down` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `str`, `KeyInputInfo` | Fired when a key is released |
| `on_change` | `str` | Fired when the input value changes |

Styling hooks:

- Selector: `[data-slot="color-picker-channel-input"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-channel` (`hue`, `saturation`, `brightness`, `lightness`, `chroma`, `red`, `green`, `blue`, `alpha`): The channel the part edits.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.
- rx.ui's own styles select it by `:focus-visible`, `:disabled`, `[data-readonly]`.

### rx.ui.color_picker.eye_dropper

A button that picks a color from the screen, where the browser can: hidden elsewhere.

- Renders: UI SDK's `ColorPickerEyeDropper` `[data-slot="color-picker-eye-dropper"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerEyeDropper` `[data-slot="color-picker-eye-dropper"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="color-picker-eye-dropper"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.
- `data-unsupported`: Present when the browser can't pick a color from the screen.
- rx.ui's own styles select it by `[data-unsupported]`, `:hover`, `:disabled`, `:active`, `:focus-visible`.

### rx.ui.color_picker.swatches

A list of preset colors, one tab stop that the arrow keys move through.

- Renders: UI SDK's `ColorPickerSwatches` `[data-slot="color-picker-swatches"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerSwatches` `[data-slot="color-picker-swatches"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="color-picker-swatches"]`
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- `data-required`: Present when the picker is required.
- `data-out-of-gamut`: Present while a drag or a key holds a color outside the gamut. The value is the closest color inside, and the parts move there once the change commits.

### rx.ui.color_picker.swatch_item

A preset color: pressing it sets the value.

- Renders: UI SDK's `ColorPickerSwatchItem` `[data-slot="color-picker-swatch-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ColorPickerSwatchItem` `[data-slot="color-picker-swatch-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The color it picks, as any CSS color. |

Styling hooks:

- Selector: `[data-slot="color-picker-swatch-item"]`
- `data-selected`: Present on the swatch item whose color is the value.
- `data-disabled`: Present when the picker is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the picker shows its color but can't change it.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `:focus-visible`.
