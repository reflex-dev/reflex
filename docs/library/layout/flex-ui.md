---
components:
  - rx.ui.flex
---
```python exec
import reflex as rx
```

# Flex

`rx.ui.flex` takes the props of `rx.flex` and renders a `div` laid out with flexbox whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    spacing="2",
)
```

```python test
def test_ui_flex_row(demo):
    cards = demo.locator(":scope > div > div")
    expect(cards).to_have_text(["Card 1", "Card 2", "Card 3"])
    boxes = [el.bounding_box() for el in cards.all()]
    assert len({box["y"] for box in boxes}) == 1
    # spacing="2" puts 8px between the cards.
    assert [round(b["x"] - a["x"] - a["width"]) for a, b in zip(boxes, boxes[1:])] == [
        8,
        8,
    ]
```

## Direction, Alignment and Wrapping

`direction`, `align`, `justify`, `wrap` and `spacing` take the values of
Radix Themes, and each takes `rx.breakpoints(...)` for a value per breakpoint.
`spacing="3"` is a step of the space scale; a `gap` style needs a unit, such as
`gap="12px"` or `gap=rx.ui.tokens.space[3]`.

```python demo
rx.ui.flex(
    rx.ui.card("Card 1"),
    rx.ui.card("Card 2"),
    rx.ui.card("Card 3"),
    direction=rx.breakpoints(initial="column", sm="row"),
    justify="between",
    spacing="3",
)
```

```python test
def test_ui_flex_direction_per_breakpoint(demo, page):
    cards = demo.locator(":scope > div > div")
    expect(cards).to_have_text(["Card 1", "Card 2", "Card 3"])
    boxes = [el.bounding_box() for el in cards.all()]
    # A row from the sm breakpoint, spread to both ends.
    assert len({box["y"] for box in boxes}) == 1
    outer = demo.locator(":scope > div").bounding_box()
    assert boxes[0]["x"] == outer["x"]
    assert round(boxes[2]["x"] + boxes[2]["width"]) == round(
        outer["x"] + outer["width"]
    )
    page.set_viewport_size({"width": 400, "height": 800})
    # A column below it.
    boxes = [el.bounding_box() for el in cards.all()]
    assert len({box["x"] for box in boxes}) == 1
    assert boxes[0]["y"] < boxes[1]["y"] < boxes[2]["y"]
```

```python demo
rx.ui.flex(
    *[rx.ui.badge(f"Item {i}") for i in range(1, 13)],
    wrap="wrap",
    spacing="2",
    style={"max_width": "320px"},
)
```

```python test
def test_ui_flex_wrap(demo):
    badges = demo.locator(":scope > div > span")
    expect(badges).to_have_text([f"Item {i}" for i in range(1, 13)])
    outer = demo.locator(":scope > div")
    expect(outer).to_have_css("max-width", "320px")
    right = outer.bounding_box()["x"] + outer.bounding_box()["width"]
    boxes = [el.bounding_box() for el in badges.all()]
    # The badges wrap onto more than one line, inside the 320px.
    assert len({box["y"] for box in boxes}) > 1
    assert all(box["x"] + box["width"] <= right for box in boxes)
```
