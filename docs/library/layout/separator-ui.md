---
components:
  - rx.ui.separator
---
```python exec
import reflex as rx
```

# Separator

`rx.ui.separator` takes the props of `rx.separator` and renders a line between content whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.divider` is the same component.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.text("Above"),
    rx.ui.separator(size="4"),
    rx.ui.text("Below"),
    direction="column",
    spacing="3",
)
```

```python test
def test_ui_separator_horizontal(demo):
    flex = demo.locator(":scope > div")
    expect(flex.locator("p")).to_have_text(["Above", "Below"])
    line = flex.locator(":scope > span").bounding_box()
    assert (line["width"], line["height"]) == (flex.bounding_box()["width"], 1)
```

## Orientation

```python demo
rx.ui.flex(
    rx.ui.text("Blog"),
    rx.ui.separator(orientation="vertical"),
    rx.ui.text("Docs"),
    rx.ui.separator(orientation="vertical"),
    rx.ui.text("Source"),
    spacing="3",
    align="center",
)
```

```python test
@pytest.mark.xfail(
    strict=True,
    raises=KnownDemoError,
    reason="The vertical separators default to size 4, 100% of a row of auto height: 0px tall.",
)
def test_ui_separator_vertical(demo):
    flex = demo.locator(":scope > div")
    expect(flex.locator("p")).to_have_text(["Blog", "Docs", "Source"])
    lines = [line.bounding_box() for line in flex.locator(":scope > span").all()]
    words = [word.bounding_box() for word in flex.locator("p").all()]
    assert [line["width"] for line in lines] == [1, 1]
    # Each line sits between two words.
    for line, before, after in zip(lines, words, words[1:]):
        assert before["x"] + before["width"] < line["x"] < after["x"]
    if [line["height"] for line in lines] == [0, 0]:
        raise KnownDemoError("The vertical separators are 0px tall, so they do not show.")
    assert all(line["height"] > 0 for line in lines)
```
