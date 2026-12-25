---
components:
  - rx.ui.drawer.root
  - rx.ui.drawer.trigger
  - rx.ui.drawer.overlay
  - rx.ui.drawer.portal
  - rx.ui.drawer.content
  - rx.ui.drawer.title
  - rx.ui.drawer.description
  - rx.ui.drawer.handle
  - rx.ui.drawer.close
---
```python exec
import reflex as rx
```

# Drawer

`rx.ui.drawer` takes the props of `rx.drawer` and renders the parts of a UI SDK drawer, which slides in from an edge, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.drawer.root(
    rx.ui.drawer.trigger(rx.ui.button("Open Drawer")),
    rx.ui.drawer.overlay(),
    rx.ui.drawer.portal(
        rx.ui.drawer.content(
            rx.ui.flex(
                rx.ui.drawer.title("Settings"),
                rx.ui.drawer.description("A drawer from the right edge."),
                rx.ui.drawer.close(rx.ui.button("Close", variant="soft")),
                direction="column",
                spacing="3",
                align="start",
            ),
        ),
    ),
    direction="right",
)
```

```python test
def test_ui_drawer_slides_in_and_closes(demo, page):
    trigger = demo.get_by_role("button", name="Open Drawer")
    trigger.click()
    drawer = page.get_by_role("dialog")
    expect(drawer).to_have_accessible_name("Settings")
    expect(drawer).to_have_accessible_description("A drawer from the right edge.")
    drawer.evaluate("el => Promise.all(el.getAnimations().map(a => a.finished))")
    box = drawer.bounding_box()
    viewport = page.viewport_size
    assert box["x"] + box["width"] == viewport["width"]
    assert box["width"] == 400
    drawer.get_by_role("button", name="Close").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    trigger.click()
    expect(drawer).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
```

`direction` is the edge it slides in from: `"left"`, `"right"`, `"top"` or
`"bottom"`.

The content is a panel of the theme, as a dialog's is: a solid surface with a
shadow and room inside. From the top or the bottom it is as wide as the page
and as tall as what it holds, up to nearly the whole page; from a side it is
as tall as the page and `min(400px, 90vw)` wide. The corners away from its
edge are rounded by the theme's radius. Any of it is a style of the content:

```python
rx.ui.drawer.content(..., width="30em", padding="2em", box_shadow="none")
```

`rx.drawer` draws no panel: its content is styled by the app.
