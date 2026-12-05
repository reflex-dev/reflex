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

Tab and Shift+Tab move between the headers, and Tab passes the header of a
disabled item; the arrow keys do not move between them.
