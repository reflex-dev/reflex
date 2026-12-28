---
components:
  - rx.ui.visually_hidden
---
```python exec
import reflex as rx
```

# Visually Hidden

`rx.ui.visually_hidden` renders a `span` whose content a screen reader reads and the page does not show. It takes no room, and it hides under every look of the app: Radix's, UI SDK's and none. [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

A button that shows an icon alone is named by text a screen reader reads:

```python demo
rx.ui.icon_button(
    rx.icon("trash-2"),
    rx.ui.visually_hidden("Delete the file"),
    color_scheme="red",
    variant="soft",
)
```

```python test
def test_ui_visually_hidden_names_an_icon_button(demo):
    button = demo.get_by_role("button", name="Delete the file")
    expect(button).to_be_visible()
    label = button.locator("span")
    expect(label).to_have_text("Delete the file")
    expect(label).to_have_css("position", "absolute")
    expect(label).to_have_css("width", "1px")
    expect(label).to_have_css("height", "1px")
```

## A Title No One Sees

A dialog or a drawer is named by its title. Where the design shows none, keep
the title for screen readers:

```python demo
rx.ui.drawer.root(
    rx.ui.drawer.trigger(rx.ui.button("Open filters")),
    rx.ui.drawer.portal(
        rx.ui.drawer.overlay(),
        rx.ui.drawer.content(
            rx.ui.visually_hidden(rx.ui.drawer.title("Filters")),
            rx.ui.drawer.close(rx.ui.button("Apply")),
        ),
    ),
    direction="right",
)
```

```python test
def test_ui_visually_hidden_drawer_title(demo, page):
    demo.get_by_role("button", name="Open filters").click()
    drawer = page.get_by_role("dialog", name="Filters")
    expect(drawer).to_be_visible()
    title = drawer.get_by_role("heading", name="Filters")
    expect(title).to_have_count(1)
    # The title is inside a span the page does not show.
    hidden = title.locator("..")
    expect(hidden).to_have_css("position", "absolute")
    expect(hidden).to_have_css("width", "1px")
    expect(hidden).to_have_css("height", "1px")
    drawer.get_by_role("button", name="Apply").click()
    expect(drawer).to_be_hidden()
```

The drawer is still announced as "Filters", and its title takes no room in the panel.
