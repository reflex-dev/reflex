---
components:
  - rx.ui.number_input.root
  - rx.ui.number_input.group
  - rx.ui.number_input.decrement
  - rx.ui.number_input.control
  - rx.ui.number_input.increment
  - rx.ui.number_input.scrub_area
  - rx.ui.number_input.scrub_area_cursor
---
```python exec
import reflex as rx
```

# Number Input

`rx.ui.number_input` is a field for a number, drawn as a text field with a step button on either side. Its behaviour comes from UI SDK's number input: it reads and formats the number in the page's locale, steps it with the arrow keys, Page Up and Page Down, the buttons (which repeat while held), the mouse wheel and a drag, and clamps and snaps a typed number to the range and the step when it is committed. [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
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

`on_value_change` receives the number as soon as what is typed is a valid number, and on every step; it receives `None` while the field is empty. `on_value_commit` receives the number once an interaction ends: Enter or leaving the field, releasing a key or a button, or the end of a drag. Save there.

A field bound to state shows what is typed at once: no key is lost while the state catches up.

## Range and Steps

`min` and `max` bound the number: a typed number past them is brought back when it is committed, and the step button toward a bound is disabled at it. `step` is how far one step moves, and committed numbers snap to steps from `min` (or from 0). `large_step` is the step of Page Up, Page Down and Shift; `small_step` the step of Alt (Option), for fine changes. `wheel=True` lets the mouse wheel step a focused field.

```python demo
rx.ui.number_input(
    default_value=50,
    min=0,
    max=100,
    step=5,
    large_step=25,
    small_step=1,
    wheel=True,
    aria_label="Volume",
)
```

## Format and Locale

`format` takes the options of `Intl.NumberFormat`. The field shows and reads that format while its value stays a number; a percent is a fraction, so 50% is `0.5`. `locale` sets the language of the format, which is the page's `lang` without it. A form submits the plain number, like `1234.5`.

```python demo
rx.ui.flex(
    rx.ui.number_input(
        default_value=19.99,
        step=0.01,
        format={"style": "currency", "currency": "USD"},
        aria_label="Price",
    ),
    rx.ui.number_input(
        default_value=0.15,
        step=0.01,
        format={"style": "percent"},
        aria_label="Discount",
    ),
    rx.ui.number_input(
        default_value=2.5,
        step=0.1,
        format={"style": "unit", "unit": "kilogram"},
        locale="de",
        aria_label="Weight",
    ),
    direction="column",
    spacing="3",
    style={"max_width": "240px"},
)
```

## Sizes and Variants

`size` (`"1"` to `"3"`), `variant` (`"surface"`, `"classic"` or `"soft"`), `color_scheme` and `radius` are those of `rx.ui.text_field`.

```python demo
rx.ui.flex(
    rx.ui.number_input(default_value=1, size="1", aria_label="Small"),
    rx.ui.number_input(default_value=2, variant="classic", aria_label="Classic"),
    rx.ui.number_input(
        default_value=3,
        size="3",
        variant="soft",
        color_scheme="green",
        radius="full",
        aria_label="Soft",
    ),
    direction="column",
    spacing="3",
    style={"max_width": "240px"},
)
```

## Disabled, Read-Only and Forms

`disabled` stops every change and leaves the field out of the form. `read_only` keeps it focusable and submitted, but stops changes. `required` blocks the form while the field is empty. `name` is what the number submits under, and `form` the id of a form the field belongs to when it is not inside it.

```python demo
rx.ui.flex(
    rx.ui.number_input(default_value=4, disabled=True, aria_label="Disabled"),
    rx.ui.number_input(default_value=4, read_only=True, aria_label="Read-only"),
    direction="column",
    spacing="3",
    style={"max_width": "240px"},
)
```

## Parts

The high-level `rx.ui.number_input(...)` builds this anatomy; its `id`, `placeholder`, `aria_*` and the handlers of the keys and the focus go to the input, its look, value and form options to the root. Compose the parts yourself for another layout:

- `rx.ui.number_input.root` holds the number, its range, its format and the look (`size`, `variant`, `color_scheme`, `radius`), which it hands every part below it.
- `rx.ui.number_input.group` is the box around the input and the buttons.
- `rx.ui.number_input.control` is the text input. It takes `placeholder`, `auto_focus`, `spell_check` and `aria_*`.
- `rx.ui.number_input.decrement` and `rx.ui.number_input.increment` step the number and repeat while held. Each takes `disabled` to turn off that button alone.
- `rx.ui.number_input.scrub_area` changes the number as it is dragged: a label, or a letter inside the box as in a design tool. `orientation` (`"horizontal"` or `"vertical"`) is which way to drag, and `pixels_per_step` how far the pointer moves for one step. Shift and Alt use the large and small steps.
- `rx.ui.number_input.scrub_area_cursor` is drawn in place of the pointer while a drag has locked it.

```python demo
rx.ui.number_input.root(
    rx.ui.number_input.group(
        rx.ui.number_input.scrub_area(
            "W",
            rx.ui.number_input.scrub_area_cursor("↔"),
            pixels_per_step=1,
        ),
        rx.ui.number_input.control(aria_label="Width"),
    ),
    default_value=320,
    min=0,
    style={"max_width": "160px"},
)
```

## Styling

Every part keeps UI SDK's `data-slot` (`number-input`, `number-input-group`, `number-input-control`, `number-input-decrement`, `number-input-increment`, `number-input-scrub-area`, `number-input-scrub-area-cursor`) and its state attributes: `data-disabled`, `data-readonly`, `data-required` and `data-scrubbing` on every part, `data-at-bound` on a step button at its bound, and `data-orientation` on a scrub area.

UI SDK's controller and debug option are not exposed: change the number through its state.
