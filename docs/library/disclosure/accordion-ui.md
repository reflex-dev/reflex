---
components:
  - rx.ui.accordion.root
  - rx.ui.accordion.item

AccordionRoot: |
  lambda **props: rx.ui.accordion.root(
      rx.ui.accordion.item(header="First Item", content="The first accordion item's content", value="item_1"),
      rx.ui.accordion.item(header="Second Item", content="The second accordion item's content", value="item_2"),
      collapsible=True,
      style={"width": "300px"},
      **props,
  )
---
```python exec
import reflex as rx
```

# Accordion

`rx.ui.accordion` takes the props of `rx.accordion` and renders native `details` elements, one per item, whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

Each item is a native `details` element, so it opens and closes with or
without JavaScript.

```python demo
rx.ui.accordion.root(
    rx.ui.accordion.item(header="First Item", content="The first accordion item's content", value="item_1"),
    rx.ui.accordion.item(header="Second Item", content="The second accordion item's content", value="item_2"),
    rx.ui.accordion.item(header="Third Item", content="The third accordion item's content", value="item_3"),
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
        gap="3",
    )
```

Tab and Shift+Tab move between the headers, as between any `details`
elements; the arrow keys do not.
