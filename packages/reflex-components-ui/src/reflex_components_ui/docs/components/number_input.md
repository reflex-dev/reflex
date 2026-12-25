# rx.ui.number_input

Holds a number, which its parts show, type and step.

Human docs, with live demos: https://reflex.dev/docs/library/forms/number_input/ui/

## Example

```python
class UINumberInputState(rx.State):
    quantity: float | None = 1

    @rx.event
    def set_quantity(self, value: float | None):
        self.quantity = value


def ui_number_input_example():
    return rx.ui.flex(
        rx.ui.text("Quantity: ", rx.ui.code(UINumberInputState.quantity.to_string())),
        rx.ui.number_input(
            value=UINumberInputState.quantity,
            on_value_change=UINumberInputState.set_quantity,
            min=0,
            max=99,
            aria_label="Quantity",
        ),
        direction="column",
        spacing="3",
        style={"max_width": "240px"},
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.number_input` | UI SDK's `NumberInput` `[data-slot="number-input"]` |   |
| `rx.ui.number_input.root` | UI SDK's `NumberInput` `[data-slot="number-input"]` |   |
| `rx.ui.number_input.group` | UI SDK's `NumberInputGroup` `[data-slot="number-input-group"]` |   |
| `rx.ui.number_input.control` | UI SDK's `NumberInputControl` `[data-slot="number-input-control"]` |   |
| `rx.ui.number_input.decrement` | UI SDK's `NumberInputDecrement` `[data-slot="number-input-decrement"]` |   |
| `rx.ui.number_input.increment` | UI SDK's `NumberInputIncrement` `[data-slot="number-input-increment"]` |   |
| `rx.ui.number_input.scrub_area` | UI SDK's `NumberInputScrubArea` `[data-slot="number-input-scrub-area"]` |   |
| `rx.ui.number_input.scrub_area_cursor` | UI SDK's `NumberInputScrubAreaCursor` `[data-slot="number-input-scrub-area-cursor"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.number_input`, `rx.ui.number_input.root` | `float`, `ChangeDetails` | Fired as the number changes: as a typed number becomes valid, and on every step. Receives the number, or None when empty. |
| `on_value_commit` | `rx.ui.number_input`, `rx.ui.number_input.root` | `float`, `ChangeDetails` | Fired once an interaction that changed the number ends: typing is committed, a key or a button is released, or a scrub ends. |

## API Reference

### rx.ui.number_input

A number input with step buttons on either side.

- Renders: UI SDK's `NumberInput` `[data-slot="number-input"]`.
- Attributes: `aria_label`, `id`, `custom_attrs` → UI SDK's `NumberInputControl` `[data-slot="number-input-control"]`. `class_name`, `style`, `on_click` → UI SDK's `NumberInput` `[data-slot="number-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The accent color of the field: its focus ring, and the fill of soft. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the field: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `float \| int` | The number, or None for an empty field. Pass it with on_value_change to control the field. |
| `default_value` | `float \| int` | The number at first, when uncontrolled. A form reset returns to it. |
| `min` | `float \| int` | The lowest number. A typed number below it is raised to it when committed. |
| `max` | `float \| int` | The highest number. A typed number above it is lowered to it when committed. |
| `step` | `float \| int` | How far one step moves. Committed numbers snap to steps from min, or from 0 without one. |
| `large_step` | `float \| int` | How far Page Up, Page Down, and Shift with an arrow key, a button, the wheel or a scrub move. |
| `small_step` | `float \| int` | How far Alt (Option) with an arrow key, the wheel or a scrub moves, for fine changes. |
| `format` | `dict[str, Any]` | How the number shows: Intl.NumberFormat options, like {"style": "currency", "currency": "USD"}. Percents are fractions: 50% is 0.5. |
| `locale` | `str` | The locale the number is shown and read in. Defaults to the page's lang. |
| `wheel` | `bool` | Whether the mouse wheel steps the number while the input has focus. |
| `disabled` | `bool` | Disables the field: it can't be focused or changed, and isn't submitted. |
| `read_only` | `bool` | Keeps the field focusable and submitted, but stops changes. |
| `required` | `bool` | Blocks form submission while the field is empty. |
| `name` | `str` | The name the number submits under, never formatted, like 1234.5. |
| `form` | `str` | The id of a form the field belongs to, when it isn't inside it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `float`, `ChangeDetails` | Fired as the number changes: as a typed number becomes valid, and on every step. Receives the number, or None when empty. |
| `on_value_commit` | `float`, `ChangeDetails` | Fired once an interaction that changed the number ends: typing is committed, a key or a button is released, or a scrub ends. |

Styling hooks:

- Selector: `[data-slot="number-input"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-scrubbing`: Present while a drag on the scrub area changes the value.

### rx.ui.number_input.root

Holds a number, which its parts show, type and step.

- Renders: UI SDK's `NumberInput` `[data-slot="number-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NumberInput` `[data-slot="number-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The accent color of the field: its focus ring, and the fill of soft. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the field: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `float \| int` | The number, or None for an empty field. Pass it with on_value_change to control the field. |
| `default_value` | `float \| int` | The number at first, when uncontrolled. A form reset returns to it. |
| `min` | `float \| int` | The lowest number. A typed number below it is raised to it when committed. |
| `max` | `float \| int` | The highest number. A typed number above it is lowered to it when committed. |
| `step` | `float \| int` | How far one step moves. Committed numbers snap to steps from min, or from 0 without one. |
| `large_step` | `float \| int` | How far Page Up, Page Down, and Shift with an arrow key, a button, the wheel or a scrub move. |
| `small_step` | `float \| int` | How far Alt (Option) with an arrow key, the wheel or a scrub moves, for fine changes. |
| `format` | `dict[str, Any]` | How the number shows: Intl.NumberFormat options, like {"style": "currency", "currency": "USD"}. Percents are fractions: 50% is 0.5. |
| `locale` | `str` | The locale the number is shown and read in. Defaults to the page's lang. |
| `wheel` | `bool` | Whether the mouse wheel steps the number while the input has focus. |
| `disabled` | `bool` | Disables the field: it can't be focused or changed, and isn't submitted. |
| `read_only` | `bool` | Keeps the field focusable and submitted, but stops changes. |
| `required` | `bool` | Blocks form submission while the field is empty. |
| `name` | `str` | The name the number submits under, never formatted, like 1234.5. |
| `form` | `str` | The id of a form the field belongs to, when it isn't inside it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `float`, `ChangeDetails` | Fired as the number changes: as a typed number becomes valid, and on every step. Receives the number, or None when empty. |
| `on_value_commit` | `float`, `ChangeDetails` | Fired once an interaction that changed the number ends: typing is committed, a key or a button is released, or a scrub ends. |

Styling hooks:

- Selector: `[data-slot="number-input"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-scrubbing`: Present while a drag on the scrub area changes the value.

### rx.ui.number_input.group

The box around the input and its step buttons.

- Renders: UI SDK's `NumberInputGroup` `[data-slot="number-input-group"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NumberInputGroup` `[data-slot="number-input-group"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="number-input-group"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-scrubbing`: Present while a drag on the scrub area changes the value.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.number_input.control

The text input the number is typed in.

- Renders: UI SDK's `NumberInputControl` `[data-slot="number-input-control"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NumberInputControl` `[data-slot="number-input-control"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `placeholder` | `str` | What the input shows while it is empty. |
| `auto_focus` | `bool` | Whether the input takes the focus on load. |

Styling hooks:

- Selector: `[data-slot="number-input-control"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-scrubbing`: Present while a drag on the scrub area changes the value.
- rx.ui's own styles select it by `:disabled`, `:read-only`, `:placeholder-shown`, `:autofill`.

### rx.ui.number_input.decrement

The button that steps the number down.

- Renders: UI SDK's `NumberInputDecrement` `[data-slot="number-input-decrement"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NumberInputDecrement` `[data-slot="number-input-decrement"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | Turns off this button alone. |

Styling hooks:

- Selector: `[data-slot="number-input-decrement"]`
- `data-disabled`: Present when the button can't step: it or the field is disabled, the field is read-only, or the value is at `min`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-at-bound`
- `data-scrubbing`: Present while a drag on the scrub area changes the value.
- rx.ui's own styles select it by `:hover`, `:active`, `[data-disabled]`, `:focus-visible`.

### rx.ui.number_input.increment

The button that steps the number up.

- Renders: UI SDK's `NumberInputIncrement` `[data-slot="number-input-increment"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NumberInputIncrement` `[data-slot="number-input-increment"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | Turns off this button alone. |

Styling hooks:

- Selector: `[data-slot="number-input-increment"]`
- `data-disabled`: Present when the button can't step: it or the field is disabled, the field is read-only, or the value is at `max`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-scrubbing`: Present while a drag on the scrub area changes the value.
- rx.ui's own styles select it by `:hover`, `:active`, `[data-disabled]`, `:focus-visible`.

### rx.ui.number_input.scrub_area

What changes the number as it is dragged, such as a label or a letter.

- Renders: UI SDK's `NumberInputScrubArea` `[data-slot="number-input-scrub-area"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NumberInputScrubArea` `[data-slot="number-input-scrub-area"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `orientation` | `"horizontal" \| "vertical"` | Which way to drag: right and up increase. |
| `pixels_per_step` | `float \| int` | How far the pointer moves for one step, in CSS pixels. |

Styling hooks:

- Selector: `[data-slot="number-input-scrub-area"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-orientation` (`horizontal`, `vertical`): Which way to drag.
- `data-scrubbing`: Present while a drag on the scrub area changes the value.
- rx.ui's own styles select it by `[data-slot='number-input-group']`, `[data-disabled]`, `[data-orientation='vertical']`, `[data-readonly]`.

### rx.ui.number_input.scrub_area_cursor

The cursor drawn while a scrub has locked the pointer.

- Renders: UI SDK's `NumberInputScrubAreaCursor` `[data-slot="number-input-scrub-area-cursor"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NumberInputScrubAreaCursor` `[data-slot="number-input-scrub-area-cursor"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="number-input-scrub-area-cursor"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when read-only.
- `data-required`: Present when required.
- `data-scrubbing`: Present while a drag on the scrub area changes the value.
