---
components:
  - rx.ui.stack
  - rx.ui.hstack
  - rx.ui.vstack
---
```python exec
import reflex as rx
```

# Stack

`rx.ui.stack` and `rx.ui.hstack` and `rx.ui.vstack` take the props of `rx.stack` and `rx.hstack` and `rx.vstack` and render a flex `div` with a default gap whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`rx.ui.vstack` stacks its children in a column and `rx.ui.hstack` in a row;
`rx.ui.stack` takes a `direction`.

```python demo
rx.ui.flex(
    rx.ui.vstack(rx.ui.badge("One"), rx.ui.badge("Two"), rx.ui.badge("Three")),
    rx.ui.hstack(rx.ui.badge("One"), rx.ui.badge("Two"), rx.ui.badge("Three")),
    rx.ui.stack(rx.ui.badge("One"), rx.ui.badge("Two"), direction="row-reverse"),
    spacing="6",
    align="start",
)
```

```python test
def test_ui_stack_directions(demo):
    stacks = demo.locator(":scope > div > div")
    expect(stacks).to_have_count(3)
    vstack, hstack, stack = (stacks.nth(i).locator("span") for i in range(3))
    expect(vstack).to_have_text(["One", "Two", "Three"])
    expect(hstack).to_have_text(["One", "Two", "Three"])
    expect(stack).to_have_text(["One", "Two"])
    boxes = [el.bounding_box() for el in vstack.all()]
    assert len({box["x"] for box in boxes}) == 1
    assert boxes[0]["y"] < boxes[1]["y"] < boxes[2]["y"]
    boxes = [el.bounding_box() for el in hstack.all()]
    assert len({box["y"] for box in boxes}) == 1
    assert boxes[0]["x"] < boxes[1]["x"] < boxes[2]["x"]
    boxes = [el.bounding_box() for el in stack.all()]
    # row-reverse: the first badge is on the right.
    assert boxes[0]["x"] > boxes[1]["x"]
```

## Spacing

`spacing` sets the gap on the space scale, `"0"` to `"9"`.

```python demo
rx.ui.hstack(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    spacing="6",
)
```

```python test
def test_ui_stack_spacing(demo):
    cards = demo.locator(":scope > div > div")
    expect(cards).to_have_text(["Card 1", "Card 2", "Card 3"])
    boxes = [el.bounding_box() for el in cards.all()]
    # spacing="6" is 32px.
    assert [round(b["x"] - a["x"] - a["width"]) for a, b in zip(boxes, boxes[1:])] == [
        32,
        32,
    ]
```
