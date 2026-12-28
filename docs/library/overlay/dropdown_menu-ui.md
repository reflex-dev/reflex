---
components:
  - rx.ui.dropdown_menu.root
  - rx.ui.dropdown_menu.trigger
  - rx.ui.dropdown_menu.content
  - rx.ui.dropdown_menu.item
  - rx.ui.dropdown_menu.separator
  - rx.ui.dropdown_menu.label
  - rx.ui.dropdown_menu.group
  - rx.ui.dropdown_menu.sub
  - rx.ui.dropdown_menu.sub_trigger
  - rx.ui.dropdown_menu.sub_content
---
```python exec
import reflex as rx
```

# Dropdown Menu

`rx.ui.dropdown_menu` takes the props of `rx.dropdown_menu` and renders the parts of a UI SDK menu whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.menu` is the same namespace.

## Basic Example

```python demo
rx.ui.dropdown_menu.root(
    rx.ui.dropdown_menu.trigger(rx.ui.button("Options", variant="soft")),
    rx.ui.dropdown_menu.content(
        rx.ui.dropdown_menu.item("Edit", shortcut="⌘ E"),
        rx.ui.dropdown_menu.item("Duplicate", shortcut="⌘ D"),
        rx.ui.dropdown_menu.separator(),
        rx.ui.dropdown_menu.item("Archive", shortcut="⌘ N"),
        rx.ui.dropdown_menu.sub(
            rx.ui.dropdown_menu.sub_trigger("More"),
            rx.ui.dropdown_menu.sub_content(
                rx.ui.dropdown_menu.item("Move to project…"),
                rx.ui.dropdown_menu.item("Move to folder…"),
            ),
        ),
        rx.ui.dropdown_menu.separator(),
        rx.ui.dropdown_menu.item("Delete", shortcut="⌘ ⌫", color_scheme="red"),
    ),
)
```

```python test
def test_ui_dropdown_menu_items_and_submenu(demo, page):
    trigger = demo.get_by_role("button", name="Options")
    trigger.click()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    menu = page.get_by_role("menu")
    expect(menu.get_by_role("menuitem")).to_have_text([
        "Edit⌘ E",
        "Duplicate⌘ D",
        "Archive⌘ N",
        "More",
        "Delete⌘ ⌫",
    ])
    menu.get_by_role("menuitem", name="More").hover()
    expect(page.get_by_role("menu").last.get_by_role("menuitem")).to_have_text([
        "Move to project…",
        "Move to folder…",
    ])
    page.get_by_role("menuitem", name="Move to folder…").click()
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(trigger).to_have_attribute("aria-expanded", "false")
```

```python test
def test_ui_dropdown_menu_keyboard(demo, page):
    trigger = demo.get_by_role("button", name="Options")
    trigger.focus()
    trigger.press("Enter")
    menu = page.get_by_role("menu")
    expect(menu.get_by_role("menuitem", name="Edit")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(menu.get_by_role("menuitem", name="Duplicate")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(trigger).to_be_focused()
```

## Labels and Groups

`rx.ui.dropdown_menu.label` names the items after it and can't be chosen, and `rx.ui.dropdown_menu.group` groups items. `rx.dropdown_menu` has neither. They take the props of `rx.context_menu.label` and `rx.context_menu.group`.

```python demo
rx.ui.dropdown_menu.root(
    rx.ui.dropdown_menu.trigger(rx.ui.button("Account", variant="soft")),
    rx.ui.dropdown_menu.content(
        rx.ui.dropdown_menu.label("Signed in as ada@example.com"),
        rx.ui.dropdown_menu.group(
            rx.ui.dropdown_menu.item("Profile"),
            rx.ui.dropdown_menu.item("Settings"),
        ),
        rx.ui.dropdown_menu.separator(),
        rx.ui.dropdown_menu.item("Sign out"),
    ),
)
```

```python test
def test_ui_dropdown_menu_label_and_group(demo, page):
    demo.get_by_role("button", name="Account").click()
    menu = page.get_by_role("menu")
    expect(menu.get_by_role("group")).to_have_count(1)
    expect(menu.get_by_role("group").get_by_role("menuitem")).to_have_text([
        "Profile",
        "Settings",
    ])
    expect(menu.get_by_role("menuitem")).to_have_text([
        "Profile",
        "Settings",
        "Sign out",
    ])
    expect(menu.get_by_text("Signed in as ada@example.com", exact=True)).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
```

## Events

```python demo exec
class UIMenuState(rx.State):
    last: str = "nothing"

    @rx.event
    def choose(self, item: str):
        self.last = item


def ui_menu_events():
    return rx.ui.flex(
        rx.ui.dropdown_menu.root(
            rx.ui.dropdown_menu.trigger(rx.ui.button("Pick", variant="soft")),
            rx.ui.dropdown_menu.content(
                rx.ui.dropdown_menu.item("Copy", on_click=UIMenuState.choose("Copy")),
                rx.ui.dropdown_menu.item("Paste", on_click=UIMenuState.choose("Paste")),
            ),
        ),
        rx.ui.text("Chose: ", rx.ui.code(UIMenuState.last)),
        spacing="3",
        align="center",
    )
```

```python test
def test_ui_dropdown_menu_item_click_runs_handler(demo, page):
    chose = demo.get_by_role("paragraph")
    expect(chose).to_have_text("Chose: nothing")
    demo.get_by_role("button", name="Pick").click()
    page.get_by_role("menuitem", name="Paste").click()
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(chose).to_have_text("Chose: Paste")
    demo.get_by_role("button", name="Pick").click()
    page.get_by_role("menuitem", name="Copy").click()
    expect(chose).to_have_text("Chose: Copy")
```
