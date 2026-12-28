---
components:
  - rx.ui.context_menu.root
  - rx.ui.context_menu.trigger
  - rx.ui.context_menu.content
  - rx.ui.context_menu.item
  - rx.ui.context_menu.separator
  - rx.ui.context_menu.sub
  - rx.ui.context_menu.sub_trigger
  - rx.ui.context_menu.sub_content
  - rx.ui.context_menu.group
  - rx.ui.context_menu.label
  - rx.ui.context_menu.checkbox
  - rx.ui.context_menu.radio_group
  - rx.ui.context_menu.radio
---
```python exec
import reflex as rx
```

# Context Menu

`rx.ui.context_menu` takes the props of `rx.context_menu` and renders the parts of a UI SDK menu, which opens at the pointer on a right click, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.context_menu.root(
    rx.ui.context_menu.trigger(
        rx.ui.center(
            rx.ui.text("Right click here"),
            style={
                "height": "120px",
                "border": f"1px dashed {rx.ui.tokens.gray[7]}",
                "border_radius": rx.ui.tokens.radius[3],
            },
        ),
    ),
    rx.ui.context_menu.content(
        rx.ui.context_menu.item("Edit", shortcut="⌘ E"),
        rx.ui.context_menu.item("Duplicate", shortcut="⌘ D"),
        rx.ui.context_menu.separator(),
        rx.ui.context_menu.sub(
            rx.ui.context_menu.sub_trigger("More"),
            rx.ui.context_menu.sub_content(
                rx.ui.context_menu.item("Move to project…"),
                rx.ui.context_menu.item("Move to folder…"),
            ),
        ),
        rx.ui.context_menu.separator(),
        rx.ui.context_menu.item("Delete", shortcut="⌘ ⌫", color_scheme="red"),
    ),
)
```

```python test
def test_ui_context_menu_opens_on_right_click(demo, page):
    demo.get_by_text("Right click here").click(button="right")
    menu = page.get_by_role("menu")
    expect(menu.get_by_role("menuitem")).to_have_text([
        "Edit⌘ E",
        "Duplicate⌘ D",
        "More",
        "Delete⌘ ⌫",
    ])
    expect(menu.get_by_role("separator")).to_have_count(2)
    menu.get_by_role("menuitem", name="More").hover()
    submenu = page.get_by_role("menu").last
    expect(submenu.get_by_role("menuitem")).to_have_text([
        "Move to project…",
        "Move to folder…",
    ])
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(1)
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
```

```python test
def test_ui_context_menu_closes_on_choice(demo, page):
    demo.get_by_text("Right click here").click(button="right")
    page.get_by_role("menuitem", name="Duplicate").click()
    expect(page.get_by_role("menu")).to_have_count(0)
```
