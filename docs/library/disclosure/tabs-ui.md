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
