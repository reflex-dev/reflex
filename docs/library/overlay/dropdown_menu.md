---
components:
  - rx.dropdown_menu.root
  - rx.dropdown_menu.content
  - rx.dropdown_menu.trigger
  - rx.dropdown_menu.item
  - rx.dropdown_menu.separator
  - rx.dropdown_menu.sub_content

only_low_level:
  - True

DropdownMenuRoot: |
  lambda **props: rx.menu.root(
      rx.menu.trigger(
          rx.button(
              "Click to open Dropdown Menu",
              color_scheme=props.get("color_scheme"),
              variant=props.get("variant"),
          ),
      ),
      rx.menu.content(
          rx.menu.item("Edit", shortcut="⌘ E"),
          rx.menu.item("Share"),
          rx.menu.item("Delete", shortcut="⌘ ⌫", color="red"),
          rx.menu.sub(
              rx.menu.sub_trigger("More"),
              rx.menu.sub_content(
                  rx.menu.item("Eradicate"),
                  rx.menu.item("Duplicate"),
                  rx.menu.item("Archive"),
              ),
          ),
      ),
      **props,
  )

DropdownMenuContent: |
  lambda **props: rx.menu.root(
      rx.menu.trigger(
          rx.button(
              "Click to open Dropdown Menu",
              color_scheme=props.get("color_scheme"),
              variant=props.get("variant"),
          ),
      ),
      rx.menu.content(
          rx.menu.item("Edit", shortcut="⌘ E"),
          rx.menu.item("Share"),
          rx.menu.item("Delete", shortcut="⌘ ⌫", color="red"),
          rx.menu.sub(
              rx.menu.sub_trigger("More"),
              rx.menu.sub_content(
                  rx.menu.item("Eradicate"),
                  rx.menu.item("Duplicate"),
                  rx.menu.item("Archive"),
              ),
          ),
          **props,
      ),
  )

DropdownMenuItem: |
  lambda **props: rx.menu.root(
      rx.menu.trigger(
          rx.button(
              "Click to open Dropdown Menu",
              color_scheme=props.get("color_scheme"),
              variant=props.get("variant"),
          ),
      ),
      rx.menu.content(
          rx.menu.item("Edit", shortcut="⌘ E", **props),
          rx.menu.item("Share", **props),
          rx.menu.item("Delete", shortcut="⌘ ⌫", color="red", **props),
          rx.menu.sub(
              rx.menu.sub_trigger("More"),
              rx.menu.sub_content(
                  rx.menu.item("Eradicate", **props),
                  rx.menu.item("Duplicate", **props),
                  rx.menu.item("Archive", **props),
              ),
          ),
      ),
  )

DropdownMenuSub: |
  lambda **props: rx.menu.root(
      rx.menu.trigger(
          rx.button(
              "Dropdown Menu",
              color_scheme=props.get("color_scheme"),
              variant=props.get("variant"),
          ),
      ),
      rx.menu.content(
          rx.menu.item("Edit", shortcut="⌘ E"),
          rx.menu.item("Share"),
          rx.menu.item("Delete", shortcut="⌘ ⌫", color="red"),
          rx.menu.sub(
              rx.menu.sub_trigger("More"),
              rx.menu.sub_content(
                  rx.menu.item("Eradicate"),
                  rx.menu.item("Duplicate"),
                  rx.menu.item("Archive"),
              ),
              **props,
          ),
      ),
  )

DropdownMenuSubTrigger: |
  lambda **props: rx.menu.root(
      rx.menu.trigger(
          rx.button(
              "Dropdown Menu",
              color_scheme=props.get("color_scheme"),
              variant=props.get("variant"),
          ),
      ),
      rx.menu.content(
          rx.menu.item("Edit", shortcut="⌘ E"),
          rx.menu.item("Share"),
          rx.menu.item("Delete", shortcut="⌘ ⌫", color="red"),
          rx.menu.sub(
              rx.menu.sub_trigger("More", **props),
              rx.menu.sub_content(
                  rx.menu.item("Eradicate"),
                  rx.menu.item("Duplicate"),
                  rx.menu.item("Archive"),
              ),
          ),
      ),
  )

DropdownMenuSubContent: |
  lambda **props: rx.menu.root(
      rx.menu.trigger(
          rx.button(
              "Click to open Dropdown Menu",
              color_scheme=props.get("color_scheme"),
              variant=props.get("variant"),
          ),
      ),
      rx.menu.content(
          rx.menu.item("Edit", shortcut="⌘ E"),
          rx.menu.item("Share"),
          rx.menu.item("Delete", shortcut="⌘ ⌫", color="red"),
          rx.menu.sub(
              rx.menu.sub_trigger("More"),
              rx.menu.sub_content(
                  rx.menu.item("Eradicate"),
                  rx.menu.item("Duplicate"),
                  rx.menu.item("Archive"),
                  **props,
              ),
          ),
      ),
  )
---

```python exec
import reflex as rx
```

# Dropdown Menu

A Dropdown Menu is a menu that offers a list of options that a user can select from. They are typically positioned near a button that will control their appearance and disappearance.

A Dropdown Menu is composed of a `menu.root`, a `menu.trigger` and a `menu.content`. The `menu.trigger` is the element that the user interacts with to open the menu. It wraps the element that will open the dropdown menu. The `menu.content` is the component that pops out when the dropdown menu is open.

The `menu.item` contains the actual dropdown menu items and sits under the `menu.content`. The `shortcut` prop is an optional shortcut command displayed next to the item text.

The `menu.sub` contains all the parts of a submenu. There is a `menu.sub_trigger`, which is an item that opens a submenu. It must be rendered inside a `menu.sub` component. The `menu.sub_component` is the component that pops out when a submenu is open. It must also be rendered inside a `menu.sub` component.

The `menu.separator` is used to visually separate items in a dropdown menu.

```python demo
rx.menu.root(
    rx.menu.trigger(
        rx.button("Options", variant="soft"),
    ),
    rx.menu.content(
        rx.menu.item("Edit", shortcut="⌘ E"),
        rx.menu.item("Duplicate", shortcut="⌘ D"),
        rx.menu.separator(),
        rx.menu.item("Archive", shortcut="⌘ N"),
        rx.menu.sub(
            rx.menu.sub_trigger("More"),
            rx.menu.sub_content(
                rx.menu.item("Move to project…"),
                rx.menu.item("Move to folder…"),
                rx.menu.separator(),
                rx.menu.item("Advanced options…"),
            ),
        ),
        rx.menu.separator(),
        rx.menu.item("Share"),
        rx.menu.item("Add to favorites"),
        rx.menu.separator(),
        rx.menu.item("Delete", shortcut="⌘ ⌫", color="red"),
    ),
)
```

```python test
def test_dropdown_menu_items_and_submenu(demo, page):
    demo.get_by_role("button", name="Options").click()
    menu = page.get_by_role("menu")
    expect(menu.get_by_role("menuitem")).to_have_text([
        "Edit⌘ E",
        "Duplicate⌘ D",
        "Archive⌘ N",
        "More",
        "Share",
        "Add to favorites",
        "Delete⌘ ⌫",
    ])
    menu.get_by_role("menuitem", name="More").hover()
    expect(page.get_by_role("menuitem", name="Move to folder…")).to_be_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
```

## Events when the Dropdown Menu opens or closes

The `on_open_change` event, from the `menu.root`, is called when the `open` state of the dropdown menu changes. It is used in conjunction with the `open` prop, which is passed to the event handler.

```python demo exec
class DropdownMenuState(rx.State):
    num_opens: int = 0
    opened: bool = False

    @rx.event
    def count_opens(self, value: bool):
        self.opened = value
        self.num_opens += 1


def dropdown_menu_example():
    return rx.flex(
        rx.heading(
            f"Number of times Dropdown Menu opened or closed: {DropdownMenuState.num_opens}",
            as_="h2",
        ),
        rx.heading(f"Dropdown Menu open: {DropdownMenuState.opened}", as_="h2"),
        rx.menu.root(
            rx.menu.trigger(
                rx.button("Options", variant="soft", size="2"),
            ),
            rx.menu.content(
                rx.menu.item("Edit", shortcut="⌘ E"),
                rx.menu.item("Duplicate", shortcut="⌘ D"),
                rx.menu.separator(),
                rx.menu.item("Archive", shortcut="⌘ N"),
                rx.menu.separator(),
                rx.menu.item("Delete", shortcut="⌘ ⌫", color="red"),
            ),
            on_open_change=DropdownMenuState.count_opens,
        ),
        direction="column",
        spacing="3",
    )
```

```python test
def test_dropdown_menu_on_open_change_counts(demo, page):
    # The open modal menu hides the page from the accessibility tree.
    headings = demo.get_by_role("heading", include_hidden=True)
    expect(headings).to_have_text([
        "Number of times Dropdown Menu opened or closed: 0",
        "Dropdown Menu open: false",
    ])
    demo.get_by_role("button", name="Options").click()
    expect(headings).to_have_text([
        "Number of times Dropdown Menu opened or closed: 1",
        "Dropdown Menu open: true",
    ])
    page.get_by_role("menuitem", name="Archive").click()
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(headings).to_have_text([
        "Number of times Dropdown Menu opened or closed: 2",
        "Dropdown Menu open: false",
    ])
```

```md alert warning
# An `on_click` on the trigger's child does not run while the menu is modal.

The menu is modal by default: it opens on pointer down and blocks pointer events outside it, so the click that follows never reaches the element inside `menu.trigger`. Use `on_open_change` on `menu.root` to react to the menu opening, or `on_select` on a `menu.item` to react to a choice. If the trigger's child must handle the click itself, pass `modal=False` to `menu.root`.
```

## Wrapping an Item in a Tooltip or a Dialog Trigger

`rx.tooltip` and the triggers of the alert dialog, dialog, drawer, hover card and popover render as the component they wrap, so they can wrap a `menu.item`. The arrow keys still reach the item, and `Enter` opens the dialog as a click does.

Selecting an item closes the menu and everything inside it. Pass `on_select=rx.prevent_default` to the item to keep the menu, and the dialog inside it, open.

```python demo
rx.menu.root(
    rx.menu.trigger(
        rx.button("Options", variant="soft"),
    ),
    rx.menu.content(
        rx.tooltip(
            rx.menu.item("Duplicate"),
            content="Creates a copy next to the original",
        ),
        rx.alert_dialog.root(
            rx.alert_dialog.trigger(
                rx.menu.item("Delete", color="red", on_select=rx.prevent_default),
            ),
            rx.alert_dialog.content(
                rx.alert_dialog.title("Delete the item?"),
                rx.alert_dialog.description("This cannot be undone."),
                rx.alert_dialog.cancel(rx.button("Cancel", margin_top="1em")),
            ),
        ),
    ),
)
```

```python test
def test_dropdown_menu_item_in_tooltip_and_dialog_trigger(demo, page):
    demo.get_by_role("button", name="Options").press("Enter")
    expect(page.get_by_role("menuitem", name="Duplicate")).to_be_focused()
    expect(page.get_by_role("tooltip")).to_have_text(
        "Creates a copy next to the original"
    )
    page.keyboard.press("ArrowDown")
    item = page.get_by_role("menuitem", name="Delete")
    expect(item).to_be_focused()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("alertdialog")
    expect(dialog.get_by_role("heading")).to_have_text("Delete the item?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_have_count(0)
    expect(item).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
```

## Opening a Dialog from Menu using State

Accessing an overlay component from within another overlay component is a common use case but does not always work exactly as expected.

The code below will not work as expected as because the dialog is within the menu and the dialog will only be open when the menu is open, rendering the dialog unusable.

```python
rx.menu.root(
    rx.menu.trigger(rx.icon("ellipsis-vertical")),
    rx.menu.content(
        rx.menu.item(
            rx.dialog.root(
            rx.dialog.trigger(rx.text("Edit")),
            rx.dialog.content(....),
            .....
            ),
        ),
    ),
)
```

In this example, we will show how to open a dialog box from a dropdown menu, where the menu will close and the dialog will open and be functional.

```python demo exec
class DropdownMenuState2(rx.State):
    which_dialog_open: str = ""

    @rx.event
    def set_which_dialog_open(self, value: str):
        self.which_dialog_open = value

    @rx.event
    def delete(self):
        yield rx.toast("Deleted item")

    @rx.event
    def save_settings(self):
        yield rx.toast("Saved settings")


def delete_dialog():
    return rx.alert_dialog.root(
        rx.alert_dialog.content(
            rx.alert_dialog.title("Are you Sure?"),
            rx.alert_dialog.description(
                rx.text(
                    "This action cannot be undone. Are you sure you want to delete this item?",
                ),
                margin_bottom="20px",
            ),
            rx.hstack(
                rx.alert_dialog.action(
                    rx.button(
                        "Delete",
                        color_scheme="red",
                        on_click=DropdownMenuState2.delete,
                    ),
                ),
                rx.spacer(),
                rx.alert_dialog.cancel(rx.button("Cancel")),
            ),
        ),
        open=DropdownMenuState2.which_dialog_open == "delete",
        on_open_change=DropdownMenuState2.set_which_dialog_open(""),
    )


def settings_dialog():
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title("Settings"),
            rx.dialog.description(
                rx.text("Set your settings in this settings dialog."),
                margin_bottom="20px",
            ),
            rx.dialog.close(
                rx.button("Close", on_click=DropdownMenuState2.save_settings),
            ),
        ),
        open=DropdownMenuState2.which_dialog_open == "settings",
        on_open_change=DropdownMenuState2.set_which_dialog_open(""),
    )


def menu_call_dialog() -> rx.Component:
    return rx.vstack(
        rx.menu.root(
            rx.menu.trigger(rx.icon("menu")),
            rx.menu.content(
                rx.menu.item(
                    "Delete",
                    on_click=DropdownMenuState2.set_which_dialog_open("delete"),
                ),
                rx.menu.item(
                    "Settings",
                    on_click=DropdownMenuState2.set_which_dialog_open("settings"),
                ),
            ),
        ),
        rx.cond(
            DropdownMenuState2.which_dialog_open,
            rx.heading(
                f"{DropdownMenuState2.which_dialog_open} dialog is open", as_="h2"
            ),
        ),
        delete_dialog(),
        settings_dialog(),
        align="center",
    )
```

```python test
def test_dropdown_menu_opens_dialogs(demo, page):
    trigger = demo.locator("svg.lucide-menu")
    trigger.click()
    page.get_by_role("menuitem", name="Delete").click()
    expect(demo.get_by_role("heading", include_hidden=True)).to_have_text(
        "delete dialog is open"
    )
    dialog = page.get_by_role("alertdialog")
    expect(dialog.get_by_role("heading")).to_have_text("Are you Sure?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    expect(demo.get_by_role("heading")).to_have_count(0)

    trigger.click()
    page.get_by_role("menuitem", name="Settings").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading")).to_have_text("Settings")
    dialog.get_by_role("button", name="Close").click()
    expect(page.get_by_text("Saved settings")).to_be_visible()
    expect(dialog).to_be_hidden()
```
