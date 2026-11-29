---
components:
  - rx.ui.dropdown_menu.root
  - rx.ui.dropdown_menu.trigger
  - rx.ui.dropdown_menu.content
  - rx.ui.dropdown_menu.item
  - rx.ui.dropdown_menu.separator
  - rx.ui.dropdown_menu.sub
  - rx.ui.dropdown_menu.sub_trigger
  - rx.ui.dropdown_menu.sub_content

DropdownMenuRoot: |
  lambda **props: rx.ui.dropdown_menu.root(
      rx.ui.dropdown_menu.trigger(rx.ui.button("Options", variant="soft")),
      rx.ui.dropdown_menu.content(
          rx.ui.dropdown_menu.item("Edit"),
          rx.ui.dropdown_menu.item("Duplicate"),
      ),
      **props,
  )
---
```python exec
import reflex as rx
```

# Dropdown Menu

`rx.ui.dropdown_menu` takes the props of `rx.dropdown_menu` and renders a menu in a native popover whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package. `rx.ui.menu` is the same namespace.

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
        gap="3",
        align="center",
    )
```
