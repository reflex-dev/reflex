---
components:
  - rx.ui.section
---
```python exec
import reflex as rx
```

# Section

`rx.ui.section` takes the props of `rx.section` and renders a `section` element with the vertical padding of a Radix section whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.box(
    rx.ui.section(
        rx.ui.heading("First", size="4", as_="h3"),
        rx.ui.text("A section of size 1."),
        size="1",
    ),
    rx.ui.section(
        rx.ui.heading("Second", size="4", as_="h3"),
        rx.ui.text("A section of size 2, with more space."),
        size="2",
        style={"background_color": rx.ui.tokens.gray[3]},
    ),
)
```

```python test
def test_ui_section_sizes(demo):
    sections = demo.locator("section")
    expect(sections.get_by_role("heading", level=3)).to_have_text(["First", "Second"])
    expect(sections.locator("p")).to_have_text([
        "A section of size 1.",
        "A section of size 2, with more space.",
    ])
    paddings = sections.evaluate_all(
        "els => els.map(el => getComputedStyle(el).paddingTop)"
    )
    assert paddings == ["24px", "40px"]
```
