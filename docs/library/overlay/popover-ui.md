---
components:
  - rx.ui.popover.root
  - rx.ui.popover.trigger
  - rx.ui.popover.content
  - rx.ui.popover.close
---
```python exec
import reflex as rx
```

# Popover

`rx.ui.popover` takes the props of `rx.popover` and renders the parts of a UI SDK popover, placed beside its trigger, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.popover.root(
    rx.ui.popover.trigger(rx.ui.button("Comment", variant="soft")),
    rx.ui.popover.content(
        rx.ui.flex(
            rx.ui.text_area(placeholder="Write your comment..."),
            rx.ui.flex(
                rx.ui.popover.close(rx.ui.button("Comment", size="1")),
                justify="end",
            ),
            direction="column",
            spacing="3",
        ),
        style={"width": "300px"},
    ),
)
```

```python test
def test_ui_popover_comment_closes(demo, page):
    trigger = demo.locator('button[aria-haspopup="dialog"]')
    expect(trigger).to_have_text("Comment")
    trigger.click()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    popover = page.get_by_role("dialog")
    area = popover.get_by_role("textbox", name="Write your comment...")
    area.fill("Looks good")
    expect(area).to_have_value("Looks good")
    popover.get_by_role("button", name="Comment").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(trigger).to_have_attribute("aria-expanded", "false")
    trigger.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
```

## Placement

```python demo
rx.ui.flex(
    *[
        rx.ui.popover.root(
            rx.ui.popover.trigger(rx.ui.button(side, variant="outline")),
            rx.ui.popover.content(rx.ui.text(f"On the {side}"), side=side),
        )
        for side in ["top", "right", "bottom", "left"]
    ],
    spacing="3",
)
```

```python test
def test_ui_popover_placement(demo, page):
    for side in ["top", "right", "bottom", "left"]:
        demo.get_by_role("button", name=side, exact=True).click()
        popover = page.get_by_role("dialog")
        expect(popover).to_have_text(f"On the {side}")
        expect(popover).to_have_attribute("data-side", side)
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
```
