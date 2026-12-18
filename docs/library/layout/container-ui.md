---
components:
  - rx.ui.container
---
```python exec
import reflex as rx
```

# Container

`rx.ui.container` takes the props of `rx.container` and renders a `div` that centers content at a maximum width whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.box(
    rx.ui.container(
        rx.ui.card("This content is constrained to a max width of 448px."),
        size="1",
    ),
    style={"background_color": rx.ui.tokens.gray[3], "width": "100%"},
)
```

```python test
def test_ui_container_max_width(demo):
    text = demo.get_by_text(
        "This content is constrained to a max width of 448px.", exact=True
    )
    expect(text).to_be_visible()
    outer = demo.locator(":scope > div").bounding_box()
    container = demo.locator(":scope > div > div > div").bounding_box()
    assert container["width"] == 448
    # Centered in the box around it.
    assert round(container["x"] - outer["x"]) == round(
        outer["x"] + outer["width"] - container["x"] - container["width"]
    )
```

`size` sets the maximum width: 448px, 688px, 880px and 1136px for `"1"` to
`"4"`.

## `stack_children_full_width`

`rx.container(stack_children_full_width=True)` makes the stacks inside it full
width through a nested selector, which `rx.ui` styles do not compile. On
`rx.ui.container` it raises:

```text
StyleError: rx.ui.container: stack_children_full_width styles the stacks inside the container through nested selectors, which rx.ui styles do not support. Give those stacks width="100%", or keep rx.container for this element.
```
