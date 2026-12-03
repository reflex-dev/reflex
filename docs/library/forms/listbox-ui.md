---
components:
  - rx.ui.listbox
  - rx.ui.listbox.root
  - rx.ui.listbox.item
  - rx.ui.listbox.item_indicator
  - rx.ui.listbox.item_icon
  - rx.ui.listbox.group
  - rx.ui.listbox.group_label
  - rx.ui.listbox.separator
---
```python exec
import reflex as rx
```

# Listbox

`rx.ui.listbox` is a list that stays visible, to choose one option or several. It works like a native select with several visible rows. The list is one tab stop and the arrow keys move between the options. Typing finds an option, and with `multiple` Shift selects a range and Ctrl or ⌘ with A selects all. Its parts are the ones of UI SDK's listbox, boxed like a text field. Radix Themes has none, so there is no **rx** tab.

## Basic Example

```python demo exec
class UIListboxState(rx.State):
    topics: list[str] = ["mentions"]

    @rx.event
    def set_topics(self, value: list[str]):
        self.topics = value


def ui_listbox_example():
    return rx.ui.flex(
        rx.ui.listbox(
            [
                {"value": "comments", "label": "Comments"},
                {"value": "mentions", "label": "Mentions"},
                {"value": "reactions", "label": "Reactions"},
                {"value": "sign-ins", "label": "New sign-ins"},
            ],
            multiple=True,
            aria_label="Email me about",
            value=UIListboxState.topics,
            on_value_change=UIListboxState.set_topics,
        ),
        rx.ui.text("Selected: ", UIListboxState.topics.join(", ")),
        direction="column",
        spacing="3",
        max_width="260px",
    )
```

Press an option, or Space, to toggle it. Hold Shift and press another one to select the range between them. With `activation="automatic"` the selection follows the focus, as in a native select.

## Composing the Parts

```python demo
rx.ui.listbox.root(
    rx.ui.listbox.group(
        rx.ui.listbox.group_label("Fruit"),
        rx.ui.listbox.item(
            rx.ui.listbox.item_icon(rx.icon("apple")), "Apple", value="apple"
        ),
        rx.ui.listbox.item("Banana", value="banana"),
    ),
    rx.ui.listbox.separator(),
    rx.ui.listbox.item("Bread", value="bread", disabled=True),
    aria_label="Groceries",
    default_value="banana",
    variant="soft",
    max_width="260px",
)
```

```text
rx.ui.listbox.root        the list itself; name it with aria_label
├── group ─ group_label
├── item ─ item_indicator, item_icon
└── separator
```

An item holds the check of a selected option unless you give it its own `item_indicator`. `orientation="horizontal"` lays the options in a row and moves between them with Left and Right.

## Events

| Event | Passes |
| --- | --- |
| `on_value_change` | the value (`str`, `list[str]` with `multiple`, or `None`), then the details, whose `reason` is one of `"item-press"`, `"list-navigation"`, `"reset"` |
| `on_highlight` | the focused option, then its row |

## Styling

`size`, `variant` (`"surface"`, `"classic"`, `"soft"` or `"ghost"`), `color_scheme`, `radius` and `high_contrast` style the list. Every part keeps UI SDK's `data-slot`, such as `listbox-item`, and its state attributes: `data-selected`, `data-highlighted` and `data-disabled` on an item, and `data-orientation` on the list.
