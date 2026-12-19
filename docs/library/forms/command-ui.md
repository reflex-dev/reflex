---
components:
  - rx.ui.command
  - rx.ui.command.root
  - rx.ui.command.input
  - rx.ui.command.status
  - rx.ui.command.empty
  - rx.ui.command.list
  - rx.ui.command.page
  - rx.ui.command.group
  - rx.ui.command.group_label
  - rx.ui.command.item
  - rx.ui.command.item_icon
  - rx.ui.command.item_text
  - rx.ui.command.shortcut
  - rx.ui.command.separator
---
```python exec
import reflex as rx
```

# Command

`rx.ui.command` is a search field over a list of commands that stays open. UI SDK ranks the commands as the user types. The arrow keys move the highlight while the focus stays in the field. Enter, a press or a command's keyboard shortcut runs it, and a command can open a page of more commands. Put it in a dialog for a command palette. Radix Themes has none, so there is no **rx** tab.

## Basic Example

```python demo exec
class UICommandState(rx.State):
    ran: str = ""

    @rx.event
    def run(self, value: str):
        self.ran = value


def ui_command_example():
    return rx.ui.flex(
        rx.ui.command(
            [
                {
                    "type": "group",
                    "label": "Suggestions",
                    "items": [
                        "Calendar",
                        "Search emoji",
                        {
                            "value": "calculator",
                            "label": "Calculator",
                            "disabled": True,
                        },
                    ],
                },
                {"type": "separator"},
                {
                    "type": "group",
                    "label": "Settings",
                    "items": [
                        {
                            "value": "profile",
                            "label": "Profile",
                            "shortcut": "mod+shift+p",
                        },
                        {
                            "value": "billing",
                            "label": "Billing",
                            "keywords": ["invoice"],
                        },
                    ],
                },
            ],
            on_action=UICommandState.run,
        ),
        rx.ui.text("Ran: ", UICommandState.ran),
        direction="column",
        spacing="3",
        max_width="360px",
    )
```

```python test
def test_ui_command_runs_commands(demo, page):
    field = demo.get_by_role("combobox", name="Search commands")
    ran = demo.locator("p")
    expect(
        demo.get_by_role("group", name="Suggestions").get_by_role("option")
    ).to_have_text(["Calendar", "Search emoji", "Calculator"])
    expect(demo.get_by_role("option", name="Calculator")).to_have_attribute(
        "aria-disabled", "true"
    )
    field.fill("bil")
    expect(demo.get_by_role("option")).to_have_text(["Billing"])
    field.press("Enter")
    expect(ran).to_have_text("Ran: billing")
    field.press("Escape")
    expect(field).to_have_value("")
    # The keyword finds Billing too.
    field.fill("invoice")
    expect(demo.get_by_role("option")).to_have_text(["Billing"])
    field.fill("")
    page.keyboard.press("ControlOrMeta+Shift+P")
    expect(ran).to_have_text("Ran: profile")
    demo.get_by_role("option", name="Calendar").click()
    expect(ran).to_have_text("Ran: Calendar")
```

Type "bil" to find Billing, and press Enter to run it. `on_action` gets the command's value. Escape clears the search. A command's `shortcut`, such as `"mod+shift+p"` (⌘ on Apple platforms, Ctrl elsewhere), runs it while the list is in the page, and `rx.ui.command.shortcut` shows it.

## Command Palette

Put the command list in a [dialog](/library/overlay/dialog/ui/) with `variant="ghost"`, so the dialog draws the panel, and close the dialog when a command runs:

```python demo exec
class UIPaletteState(rx.State):
    open: bool = False
    ran: str = ""

    @rx.event
    def set_open(self, value: bool):
        self.open = value

    @rx.event
    def run(self, value: str):
        self.ran = value
        self.open = False


def ui_palette_example():
    return rx.ui.flex(
        rx.ui.dialog.root(
            rx.ui.dialog.trigger(rx.ui.button("Search…", variant="soft")),
            rx.ui.dialog.content(
                rx.ui.dialog.title("Command palette"),
                rx.ui.command(
                    ["New file", "Open recent", "Toggle theme", "Sign out"],
                    variant="ghost",
                    on_action=UIPaletteState.run,
                ),
            ),
            open=UIPaletteState.open,
            on_open_change=UIPaletteState.set_open,
        ),
        rx.ui.text("Ran: ", UIPaletteState.ran),
        spacing="3",
        align="center",
    )
```

```python test
def test_ui_command_palette_in_dialog(demo, page):
    ran = demo.locator("p")
    demo.get_by_role("button", name="Search…").click()
    dialog = page.get_by_role("dialog", name="Command palette")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("option")).to_have_text([
        "New file",
        "Open recent",
        "Toggle theme",
        "Sign out",
    ])
    field = dialog.get_by_role("combobox", name="Search commands")
    field.fill("theme")
    expect(dialog.get_by_role("option")).to_have_text(["Toggle theme"])
    field.press("Enter")
    expect(dialog).to_have_count(0)
    expect(ran).to_have_text("Ran: Toggle theme")
```

## Composing the Parts

```python demo
rx.ui.command.root(
    rx.ui.command.input(aria_label="Search commands", placeholder="What do you need?"),
    rx.ui.command.empty("No results found."),
    rx.ui.command.list(
        rx.ui.command.page(
            rx.ui.command.group(
                rx.ui.command.group_label("Workspace"),
                rx.ui.command.item(
                    rx.ui.command.item_icon(rx.icon("moon")),
                    rx.ui.command.item_text(),
                    value="theme",
                    label="Change theme…",
                    page="theme",
                ),
                rx.ui.command.item(
                    rx.ui.command.item_icon(rx.icon("user")),
                    rx.ui.command.item_text(),
                    rx.ui.command.shortcut(),
                    value="profile",
                    label="Profile",
                    shortcut="mod+shift+u",
                ),
            ),
        ),
        rx.ui.command.page(
            rx.ui.command.item("Light", value="light"),
            rx.ui.command.item("Dark", value="dark"),
            value="theme",
        ),
    ),
    max_width="360px",
)
```

```python test
def test_ui_command_pages(demo):
    field = demo.get_by_role("combobox", name="Search commands")
    expect(field).to_have_attribute("placeholder", "What do you need?")
    expect(
        demo.get_by_role("group", name="Workspace").get_by_role("option")
    ).to_have_count(2)
    expect(demo.get_by_role("option", name="Change theme…")).to_be_visible()
    demo.get_by_role("option", name="Change theme…").click()
    expect(demo.get_by_role("option")).to_have_text(["Light", "Dark"])
    field.press("Backspace")
    expect(demo.get_by_role("option", name="Change theme…")).to_be_visible()
    field.fill("zzz")
    expect(demo.get_by_text("No results found.", exact=True)).to_be_visible()
```

Choose "Change theme…" to open its page. Backspace in the empty field goes back. `pages`, with `on_pages_change`, controls the stack of open pages from state.

```text
rx.ui.command.root        the panel
├── input                 name it with aria_label
├── status, empty         outside the list
└── list
    ├── page              no element: the commands shown while it is on top
    ├── group ─ group_label
    ├── item ─ item_icon, item_text, shortcut
    └── separator
```

`status`, `empty`, `list` and `item_text` can take a function of their state as their only child, as in the [combobox](/library/forms/combobox/). Pass [`rx.ui.async_options`](/library/forms/async-options/) in place of the commands to load them as the user types.

## Events

| Event | Passes |
| --- | --- |
| `on_action` | the value of the command that ran |
| `on_value_change` | the highlighted command or `None`, then the details, whose `reason` is one of `"list-navigation"`, `"item-hover"`, `"input-change"` |
| `on_query_change` | the search text, then the details |
| `on_pages_change` | the stack of open pages, then the details, whose `reason` is one of `"item-press"`, `"back"`, `"escape-key"` |
| `on_load_more` | nothing: the last command was reached |
| `item`'s `on_select` | nothing, before `on_action` |

## Styling

`size`, `variant` (`"surface"`, `"solid"` or `"ghost"`), `color_scheme` and `radius` on the root style the panel and its commands. Every part keeps UI SDK's `data-slot`, such as `command-item`, and its state attributes: `data-highlighted`, `data-disabled` and `data-pending` on an item, and `data-matched` on its text.
