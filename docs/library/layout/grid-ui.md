---
components:
  - rx.ui.grid
---
```python exec
import reflex as rx
```

# Grid

`rx.ui.grid` takes the props of `rx.grid` and renders a `div` laid out with CSS grid whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`columns` and `rows` take a number of tracks or a template.

```python demo
rx.ui.grid(
    *[rx.ui.card(f"Card {i}") for i in range(1, 7)],
    columns="3",
    spacing="3",
)
```

```python test
def test_ui_grid_columns(demo):
    cards = demo.locator(":scope > div > div")
    expect(cards).to_have_text([f"Card {i}" for i in range(1, 7)])
    boxes = [el.bounding_box() for el in cards.all()]
    lefts = [box["x"] for box in boxes]
    tops = [box["y"] for box in boxes]
    # Three columns, filled row by row.
    assert lefts[:3] == lefts[3:] and len(set(lefts)) == 3
    assert len(set(tops[:3])) == 1 and len(set(tops[3:])) == 1 and tops[0] < tops[3]
```

## Responsive Columns

```python demo
rx.ui.grid(
    *[rx.ui.card(f"Card {i}") for i in range(1, 9)],
    columns=rx.breakpoints(initial="2", sm="4"),
    spacing="3",
)
```

```python test
def test_ui_grid_columns_per_breakpoint(demo, page):
    cards = demo.locator(":scope > div > div")
    expect(cards).to_have_text([f"Card {i}" for i in range(1, 9)])
    boxes = [el.bounding_box() for el in cards.all()]
    assert len({box["x"] for box in boxes}) == 4
    assert len({box["y"] for box in boxes}) == 2
    page.set_viewport_size({"width": 400, "height": 800})
    boxes = [el.bounding_box() for el in cards.all()]
    assert len({box["x"] for box in boxes}) == 2
    assert len({box["y"] for box in boxes}) == 4
```

## Flow

```python demo
rx.ui.grid(
    *[rx.ui.card(f"Card {i}") for i in range(1, 7)],
    rows="2",
    flow="column",
    spacing="3",
)
```

```python test
def test_ui_grid_column_flow(demo):
    cards = demo.locator(":scope > div > div")
    expect(cards).to_have_text([f"Card {i}" for i in range(1, 7)])
    boxes = [el.bounding_box() for el in cards.all()]
    lefts = [box["x"] for box in boxes]
    tops = [box["y"] for box in boxes]
    # Two rows, filled column by column.
    assert lefts[0::2] == lefts[1::2] and len(set(lefts)) == 3
    assert len(set(tops[0::2])) == 1 and len(set(tops[1::2])) == 1 and tops[0] < tops[1]
```
