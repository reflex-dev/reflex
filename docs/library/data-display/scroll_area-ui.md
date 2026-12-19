---
components:
  - rx.ui.scroll_area
---
```python exec
import reflex as rx
```

# Scroll Area

`rx.ui.scroll_area` takes the props of `rx.scroll_area` and renders a `div` that scrolls natively whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.scroll_area(
    rx.ui.flex(
        *[
            rx.ui.text(
                "Three fundamental aspects of typography are legibility, readability, and aesthetics. "
                "Legibility describes how easily individual characters can be distinguished from one another."
            )
            for _ in range(4)
        ],
        direction="column",
        spacing="4",
    ),
    scrollbars="vertical",
    style={"height": "180px", "max_width": "420px"},
)
```

```python test
def test_ui_scroll_area_scrolls_from_the_keyboard(demo, page):
    area = demo.locator('[tabindex="0"]')
    expect(area.locator("p")).to_have_count(4)
    expect(area).to_have_css("height", "180px")
    bottom = area.evaluate("el => el.scrollHeight - el.clientHeight")
    assert bottom > 0
    expect(area).to_have_js_property("scrollTop", 0)
    area.focus()
    page.keyboard.press("End")
    expect(area).to_have_js_property("scrollTop", bottom)
```

The browser draws the scrollbars, so `type` and `scroll_hide_delay` have no
effect, and the area is a stop of the Tab key, from which the arrow keys
scroll it.
