---
components:
  - rx.ui.input
  - rx.ui.input.slot
---
```python exec
import reflex as rx
```

# Input

`rx.ui.input` takes the props of `rx.input` and renders an `input` element in a styled field whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.text_field` is the same component.

## Basic Example

```python demo exec
class UIInputState(rx.State):
    text: str = "Hello World!"

    @rx.event
    def set_text(self, value: str):
        self.text = value


def ui_input_example():
    return rx.ui.flex(
        rx.ui.heading(UIInputState.text, as_="h3", size="4"),
        rx.ui.input(value=UIInputState.text, on_change=UIInputState.set_text),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_input_updates_heading(demo):
    heading = demo.get_by_role("heading", level=3)
    field = demo.get_by_role("textbox")
    expect(heading).to_have_text("Hello World!")
    expect(field).to_have_value("Hello World!")
    field.fill("Reflex")
    expect(heading).to_have_text("Reflex")
    field.press("End")
    field.press_sequentially(" UI")
    expect(heading).to_have_text("Reflex UI")
    expect(field).to_have_value("Reflex UI")
```

## Slots

`rx.ui.input.slot` places an icon or a button at either end of the field.

```python demo
rx.ui.input(
    rx.ui.input.slot(rx.icon("search")),
    placeholder="Search the docs",
)
```

```python test
def test_ui_input_slot_before_field(demo):
    group = demo.locator('[data-slot="input-group"]')
    field = demo.get_by_placeholder("Search the docs")
    slot = group.locator('[data-side="left"]')
    expect(slot.locator("svg")).to_have_count(1)
    assert slot.bounding_box()["x"] < field.bounding_box()["x"]
    slot.click()
    field.fill("state")
    expect(field).to_have_value("state")
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.input(placeholder="Surface", variant="surface", size="1"),
    rx.ui.input(placeholder="Classic", variant="classic", size="2"),
    rx.ui.input(placeholder="Soft", variant="soft", size="3"),
    direction="column",
    spacing="3",
)
```

```python test
def test_ui_input_variants_and_sizes(demo):
    fields = demo.get_by_role("textbox")
    expect(fields).to_have_count(3)
    for index, placeholder in enumerate(["Surface", "Classic", "Soft"]):
        expect(fields.nth(index)).to_have_attribute("placeholder", placeholder)
    heights = [field.locator("..").bounding_box()["height"] for field in fields.all()]
    assert heights == sorted(set(heights)), heights
```

## Invalid

`aria_invalid=True` marks the input invalid: its border is red, and so is the
ring while it has the focus, as for a date out of range. Bind it to state to
show an error once the value is checked; a disabled or read-only input keeps
its own look.

```python demo
rx.ui.input(placeholder="Email", default_value="ada@", aria_invalid=True)
```

```python test
def test_ui_input_invalid_ring(demo):
    field = demo.get_by_role("textbox")
    expect(field).to_have_value("ada@")
    expect(field).to_have_attribute("aria-invalid", "true")
    box = field.locator("..")
    red_border = box.evaluate(
        """el => {
            const probe = document.createElement("span");
            probe.style.boxShadow = "inset 0 0 0 1px var(--red-a8)";
            el.appendChild(probe);
            const shadow = getComputedStyle(probe).boxShadow;
            probe.remove();
            return shadow;
        }"""
    )
    expect(box).to_have_css("box-shadow", red_border)
```
