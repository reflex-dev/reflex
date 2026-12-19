---
components:
  - rx.ui.segmented_control.root
  - rx.ui.segmented_control.item
---
```python exec
import reflex as rx
```

# Segmented Control

`rx.ui.segmented_control` takes the props of `rx.segmented_control` and renders a group of native radio inputs drawn as one control whose styles are compiled at build time, so an item can be chosen before JavaScript loads. Tab stops on the control once, and the arrow keys move through its items and choose, as in any group of radio buttons; given a `name`, the control submits the value of the chosen item with its form, and without one it is no value of the form. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
class UISegmentedState(rx.State):
    control: str = "home"

    @rx.event
    def set_control(self, value: str):
        self.control = value


def ui_segmented_control():
    return rx.ui.flex(
        rx.ui.segmented_control.root(
            rx.ui.segmented_control.item("Home", value="home"),
            rx.ui.segmented_control.item("About", value="about"),
            rx.ui.segmented_control.item("Test", value="test"),
            on_change=UISegmentedState.set_control,
            value=UISegmentedState.control,
        ),
        rx.ui.text("Selected: ", rx.ui.code(UISegmentedState.control)),
        direction="column",
        spacing="3",
        align="start",
    )
```

```python test
def test_ui_segmented_control_sets_state(demo):
    selected = demo.locator("p code")
    expect(demo.get_by_role("radio")).to_have_count(3)
    expect(demo.get_by_role("radio", name="Home")).to_be_checked()
    expect(selected).to_have_text("home")
    demo.get_by_role("radio", name="About").click()
    expect(selected).to_have_text("about")
    expect(demo.get_by_role("radio", name="About")).to_be_checked()
    expect(demo.get_by_role("radio", name="Home")).not_to_be_checked()
    # The arrow keys move through the items and choose.
    demo.get_by_role("radio", name="About").press("ArrowRight")
    expect(selected).to_have_text("test")
    expect(demo.get_by_role("radio", name="Test")).to_be_checked()
    expect(demo.get_by_text("Test", exact=True)).to_have_count(1)
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("Day", value="day"),
        rx.ui.segmented_control.item("Week", value="week"),
        default_value="day",
        variant="surface",
        size="1",
    ),
    rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("Day", value="day"),
        rx.ui.segmented_control.item("Week", value="week"),
        default_value="week",
        variant="classic",
        size="3",
    ),
    direction="column",
    spacing="3",
    align="start",
)
```

```python test
def test_ui_segmented_control_variants_and_sizes(demo):
    groups = demo.get_by_role("radiogroup")
    expect(groups).to_have_count(2)
    expect(groups.first.get_by_role("radio", name="Day")).to_be_checked()
    expect(groups.first.get_by_role("radio", name="Week")).not_to_be_checked()
    expect(groups.nth(1).get_by_role("radio", name="Week")).to_be_checked()
    expect(groups.nth(1).get_by_role("radio", name="Day")).not_to_be_checked()
    groups.first.get_by_role("radio", name="Week").click()
    expect(groups.first.get_by_role("radio", name="Week")).to_be_checked()
    # The second control keeps its own value.
    expect(groups.nth(1).get_by_role("radio", name="Week")).to_be_checked()
```

## Narrow Containers

The control is never wider than its container: its items share its width, and
an item too narrow for its text ends it with an ellipsis. Give it
`width="100%"` to fill the container.

```python demo
rx.ui.box(
    rx.ui.segmented_control.root(
        rx.ui.segmented_control.item("Today", value="1"),
        rx.ui.segmented_control.item("7 days", value="7"),
        rx.ui.segmented_control.item("30 days", value="30"),
        rx.ui.segmented_control.item("90 days", value="90"),
        rx.ui.segmented_control.item("All time", value="all"),
        default_value="7",
        size="1",
        width="100%",
    ),
    width="240px",
)
```

```python test
def test_ui_segmented_control_fits_narrow_container(demo):
    control = demo.get_by_role("radiogroup")
    radios = control.get_by_role("radio")
    expect(radios).to_have_count(5)
    expect(demo.get_by_role("radio", name="7 days")).to_be_checked()
    box = demo.locator(":scope > div").bounding_box()
    assert box["width"] == 240
    assert control.bounding_box()["width"] <= 240
    demo.get_by_role("radio", name="All time").click()
    expect(demo.get_by_role("radio", name="All time")).to_be_checked()
    expect(demo.get_by_role("radio", name="7 days")).not_to_be_checked()
```

## Testing and Assistive Technology

The radio button of each item covers the item, unseen, so a press anywhere on
the item is a press on the radio button: in a Playwright test,
`page.get_by_role("radio", name="7 days").click()` chooses it. A control bound
to state checks the radio button once the state has the new value, so a test
waits for that with `expect(...).to_be_checked()` rather than with `.check()`,
which looks right after its click. An item that
shows text writes it once, so a screen reader reads it once and
`page.get_by_text("7 days")` finds one element: a copy that is neither seen nor
read out, from the item's `data-text`, keeps the item as wide chosen as not. An
item that shows more than text, such as an icon, holds what it shows twice, as
in Radix Themes, the second copy hidden from assistive technology.
