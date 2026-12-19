---
components:
  - rx.ui.accordion.root
  - rx.ui.accordion.item
---
```python exec
import reflex as rx
```

# Accordion

`rx.ui.accordion` takes the props of `rx.accordion` and renders the parts of a UI SDK accordion, one item per value, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

Each header is a heading around a button that opens and closes its item;
the panel of an item is in the page while it is open.

```python demo
rx.ui.accordion.root(
    rx.ui.accordion.item(
        header="First Item",
        content="The first accordion item's content",
        value="item_1",
    ),
    rx.ui.accordion.item(
        header="Second Item",
        content="The second accordion item's content",
        value="item_2",
    ),
    rx.ui.accordion.item(
        header="Third Item",
        content="The third accordion item's content",
        value="item_3",
    ),
    collapsible=True,
    style={"width": "300px"},
)
```

```python test
def test_ui_accordion_opens_one_item_at_a_time(demo):
    first = demo.get_by_role("button", name="First Item")
    second = demo.get_by_role("button", name="Second Item")
    expect(demo.get_by_role("heading")).to_have_text([
        "First Item",
        "Second Item",
        "Third Item",
    ])
    expect(demo.get_by_role("region")).to_have_count(0)
    first.click()
    expect(first).to_have_attribute("aria-expanded", "true")
    expect(demo.get_by_role("region", name="First Item")).to_have_text(
        "The first accordion item's content"
    )
    second.click()
    expect(first).to_have_attribute("aria-expanded", "false")
    expect(second).to_have_attribute("aria-expanded", "true")
    expect(demo.get_by_role("region")).to_have_text([
        "The second accordion item's content"
    ])
    # Collapsible: a second press closes the open item.
    second.click()
    expect(second).to_have_attribute("aria-expanded", "false")
    expect(demo.get_by_role("region")).to_have_count(0)
```

## Multiple Open Items

```python demo
rx.ui.accordion.root(
    rx.ui.accordion.item(header="First Item", content="Opens on its own.", value="a"),
    rx.ui.accordion.item(header="Second Item", content="So does this one.", value="b"),
    type="multiple",
    default_value=["a"],
    variant="outline",
    style={"width": "300px"},
)
```

```python test
def test_ui_accordion_multiple_open_items(demo):
    expect(demo.get_by_role("button", name="First Item")).to_have_attribute(
        "aria-expanded", "true"
    )
    expect(demo.get_by_role("region")).to_have_text(["Opens on its own."])
    demo.get_by_role("button", name="Second Item").click()
    expect(demo.get_by_role("region")).to_have_text([
        "Opens on its own.",
        "So does this one.",
    ])
    demo.get_by_role("button", name="First Item").click()
    expect(demo.get_by_role("region")).to_have_text(["So does this one."])
```

## Tracking the Open Item

```python demo exec
class UIAccordionState(rx.State):
    value: str = "item_1"

    @rx.event
    def set_value(self, value: str | list[str]):
        # A single accordion hands over one value, a multiple one a list.
        self.value = value if isinstance(value, str) else ", ".join(value)


def ui_controlled_accordion():
    return rx.ui.flex(
        rx.ui.text("Open: ", rx.ui.code(UIAccordionState.value)),
        rx.ui.accordion.root(
            rx.ui.accordion.item(header="First Item", content="One", value="item_1"),
            rx.ui.accordion.item(header="Second Item", content="Two", value="item_2"),
            value=UIAccordionState.value,
            on_value_change=UIAccordionState.set_value,
            collapsible=True,
            style={"width": "300px"},
        ),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_accordion_tracks_open_item_in_state(demo):
    open_value = demo.locator("code")
    expect(open_value).to_have_text("item_1")
    expect(demo.get_by_role("region", name="First Item")).to_have_text("One")
    demo.get_by_role("button", name="Second Item").click()
    expect(open_value).to_have_text("item_2")
    expect(demo.get_by_role("region")).to_have_text(["Two"])
    demo.get_by_role("button", name="Second Item").click()
    expect(open_value).to_have_text("")
    expect(demo.get_by_role("region")).to_have_count(0)
```

Tab and Shift+Tab move between the headers, and Tab passes the header of a
disabled item; the arrow keys do not move between them.
