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

```python test
def test_ui_number_input_sets_state(demo):
    quantity = demo.locator("p code")
    field = demo.get_by_role("textbox", name="Quantity")
    expect(quantity).to_have_text("1")
    demo.get_by_role("button", name="Increase").click()
    expect(quantity).to_have_text("2")
    expect(field).to_have_value("2")
    field.press("ArrowDown")
    expect(quantity).to_have_text("1")
    field.fill("")
    expect(quantity).to_have_text("null")
    field.fill("42")
    expect(quantity).to_have_text("42")
    # A typed number past max is brought back once committed.
    field.fill("150")
    field.press("Enter")
    expect(field).to_have_value("99")
    expect(quantity).to_have_text("99")
    expect(demo.get_by_role("button", name="Increase")).to_be_disabled()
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

```python test
def test_ui_number_input_steps(demo, page):
    field = demo.get_by_role("textbox", name="Volume")
    expect(field).to_have_value("50")
    field.press("ArrowUp")
    expect(field).to_have_value("55")
    field.press("PageUp")
    expect(field).to_have_value("80")
    field.press("Alt+ArrowDown")
    expect(field).to_have_value("79")
    field.press("Shift+ArrowUp")
    expect(field).to_have_value("100")
    field.fill("52")
    field.press("Enter")
    expect(field).to_have_value("50")
    # wheel=True: the mouse wheel steps the focused field.
    field.hover()
    page.mouse.wheel(0, -100)
    expect(field).to_have_value("55")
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

```python test
def test_ui_number_input_formats(demo, page):
    def kilograms(value):
        return page.evaluate(
            "value => new Intl.NumberFormat('de', {style: 'unit', unit: 'kilogram'})"
            ".format(value)",
            value,
        )

    price = demo.get_by_role("textbox", name="Price")
    discount = demo.get_by_role("textbox", name="Discount")
    weight = demo.get_by_role("textbox", name="Weight")
    hidden = demo.locator('[data-slot="number-input-hidden-input"]')
    expect(price).to_have_value("$19.99")
    expect(discount).to_have_value("15%")
    expect(weight).to_have_value(kilograms(2.5))
    for index, value in enumerate(["19.99", "0.15", "2.5"]):
        expect(hidden.nth(index)).to_have_value(value)
    price.press("ArrowUp")
    expect(price).to_have_value("$20.00")
    discount.press("ArrowUp")
    expect(discount).to_have_value("16%")
    expect(hidden.nth(1)).to_have_value("0.16")
    weight.press("ArrowDown")
    expect(weight).to_have_value(kilograms(2.4))
    expect(hidden.nth(2)).to_have_value("2.4")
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

```python test
def test_ui_number_input_sizes_and_variants(demo):
    fields = demo.get_by_role("textbox")
    expect(fields).to_have_count(3)
    for name, value in [("Small", "1"), ("Classic", "2"), ("Soft", "3")]:
        expect(demo.get_by_role("textbox", name=name)).to_have_value(value)
    groups = demo.get_by_role("group")
    heights = [group.bounding_box()["height"] for group in groups.all()]
    assert heights == sorted(set(heights)), heights
    demo.get_by_role("group").nth(2).get_by_role("button", name="Increase").click()
    expect(demo.get_by_role("textbox", name="Soft")).to_have_value("4")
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

```python test
def test_ui_number_input_disabled_and_read_only(demo):
    disabled = demo.get_by_role("textbox", name="Disabled")
    read_only = demo.get_by_role("textbox", name="Read-only")
    expect(disabled).to_be_disabled()
    expect(disabled).to_have_value("4")
    for button in demo.get_by_role("group").first.get_by_role("button").all():
        expect(button).to_be_disabled()
    expect(read_only).to_be_editable(editable=False)
    expect(read_only).to_be_enabled()
    read_only.focus()
    expect(read_only).to_be_focused()
    read_only.press("ArrowUp")
    expect(read_only).to_have_value("4")
    for button in demo.get_by_role("group").nth(1).get_by_role("button").all():
        expect(button).to_have_attribute("aria-disabled", "true")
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

```python test
def test_ui_number_input_scrub_area(demo, page):
    field = demo.get_by_role("textbox", name="Width")
    scrub = demo.get_by_text("W", exact=True)
    expect(field).to_have_value("320")
    # A scrub locks the pointer once dragged, then counts its movement, which
    # a synthetic move under the lock reports as 0 in recent Chromium builds:
    # without the lock, the scrub counts the moves of the pointer itself.
    page.evaluate("Element.prototype.requestPointerLock = function () {}")
    box = scrub.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 10, y, steps=10)
    page.mouse.up()
    expect(field).to_have_value("330")
```

## Styling

Every part keeps UI SDK's `data-slot` (`number-input`, `number-input-group`, `number-input-control`, `number-input-decrement`, `number-input-increment`, `number-input-scrub-area`, `number-input-scrub-area-cursor`) and its state attributes: `data-disabled`, `data-readonly`, `data-required` and `data-scrubbing` on every part, `data-at-bound` on a step button at its bound, and `data-orientation` on a scrub area.

UI SDK's controller and debug option are not exposed: change the number through its state.
