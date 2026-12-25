---
components:
  - rx.ui.tabs.root
  - rx.ui.tabs.list
  - rx.ui.tabs.trigger
  - rx.ui.tabs.content
---
```python exec
import reflex as rx
```

# Tabs

`rx.ui.tabs` takes the props of `rx.tabs` and renders a tab list and its panels whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.tabs.root(
    rx.ui.tabs.list(
        rx.ui.tabs.trigger("Account", value="account"),
        rx.ui.tabs.trigger("Documents", value="documents"),
        rx.ui.tabs.trigger("Settings", value="settings"),
    ),
    rx.ui.tabs.content(
        rx.ui.text("Make changes to your account."),
        value="account",
        style={"padding_top": "12px"},
    ),
    rx.ui.tabs.content(
        rx.ui.text("Access and update your documents."),
        value="documents",
        style={"padding_top": "12px"},
    ),
    rx.ui.tabs.content(
        rx.ui.text("Edit your profile or update contact information."),
        value="settings",
        style={"padding_top": "12px"},
    ),
    default_value="account",
)
```

```python test
def test_ui_tabs_switch_panels(demo):
    expect(demo.get_by_role("tab")).to_have_count(3)
    expect(demo.get_by_role("tab", name="Account")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(demo.get_by_role("tabpanel")).to_have_text("Make changes to your account.")
    demo.get_by_role("tab", name="Documents").click()
    expect(demo.get_by_role("tab", name="Documents")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(demo.get_by_role("tabpanel")).to_have_text(
        "Access and update your documents."
    )
    # Horizontal tabs move with Left and Right.
    demo.get_by_role("tab", name="Documents").press("ArrowRight")
    expect(demo.get_by_role("tab", name="Settings")).to_be_focused()
    demo.get_by_role("tab", name="Settings").press("Enter")
    expect(demo.get_by_role("tabpanel")).to_have_text(
        "Edit your profile or update contact information."
    )
```

## Controlled Tabs

```python demo exec
class UITabsState(rx.State):
    value: str = "tab1"

    @rx.event
    def set_value(self, value: str):
        self.value = value


def ui_controlled_tabs():
    return rx.ui.flex(
        rx.ui.text("Selected: ", rx.ui.code(UITabsState.value)),
        rx.ui.tabs.root(
            rx.ui.tabs.list(
                rx.ui.tabs.trigger("Tab 1", value="tab1"),
                rx.ui.tabs.trigger("Tab 2", value="tab2"),
            ),
            rx.ui.tabs.content(rx.ui.text("items on tab 1"), value="tab1"),
            rx.ui.tabs.content(rx.ui.text("items on tab 2"), value="tab2"),
            value=UITabsState.value,
            on_change=UITabsState.set_value,
        ),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_tabs_controlled(demo):
    selected = demo.locator("p code")
    expect(selected).to_have_text("tab1")
    expect(demo.get_by_role("tabpanel")).to_have_text("items on tab 1")
    demo.get_by_role("tab", name="Tab 2").click()
    expect(selected).to_have_text("tab2")
    expect(demo.get_by_role("tab", name="Tab 2")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(demo.get_by_role("tabpanel")).to_have_text("items on tab 2")
    demo.get_by_role("tab", name="Tab 1").click()
    expect(selected).to_have_text("tab1")
    expect(demo.get_by_role("tabpanel")).to_have_text("items on tab 1")
```

## Vertical Orientation

```python demo
rx.ui.tabs.root(
    rx.ui.tabs.list(
        rx.ui.tabs.trigger("Tab 1", value="tab1"),
        rx.ui.tabs.trigger("Tab 2", value="tab2"),
    ),
    rx.ui.tabs.content(
        rx.ui.text("items on tab 1"), value="tab1", style={"padding_left": "16px"}
    ),
    rx.ui.tabs.content(
        rx.ui.text("items on tab 2"), value="tab2", style={"padding_left": "16px"}
    ),
    default_value="tab1",
    orientation="vertical",
)
```

```python test
def test_ui_tabs_vertical_orientation(demo):
    expect(demo.get_by_role("tablist")).to_have_attribute(
        "aria-orientation", "vertical"
    )
    expect(demo.get_by_role("tabpanel")).to_have_text("items on tab 1")
    demo.get_by_role("tab", name="Tab 1").focus()
    # Vertical tabs move with Up and Down.
    demo.get_by_role("tab", name="Tab 1").press("ArrowDown")
    expect(demo.get_by_role("tab", name="Tab 2")).to_be_focused()
    demo.get_by_role("tab", name="Tab 2").press("Enter")
    expect(demo.get_by_role("tab", name="Tab 2")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(demo.get_by_role("tabpanel")).to_have_text("items on tab 2")
```
