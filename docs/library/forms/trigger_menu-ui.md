---
components:
  - rx.ui.trigger_menu.root
  - rx.ui.trigger_menu.input
  - rx.ui.trigger_menu.status
  - rx.ui.trigger_menu.content
  - rx.ui.trigger_menu.list
  - rx.ui.trigger_menu.item
  - rx.ui.trigger_menu.item_icon
  - rx.ui.trigger_menu.group
  - rx.ui.trigger_menu.group_label
  - rx.ui.trigger_menu.separator
  - rx.ui.trigger_menu.empty
  - rx.ui.trigger_menu.hint
---
```python exec
import reflex as rx
```

# Trigger Menu

`rx.ui.trigger_menu` opens suggestions at the caret when a trigger such as `@`, `/` or `#` is typed: people to mention, commands to run, channels to link. It renders the parts of a UI SDK trigger menu, whose styles are compiled at build time: UI SDK matches the trigger, opens the list at the caret, narrows it as the query is typed, moves the highlight with the arrow keys while the focus stays in the field, asks for a command's arguments in turn, and inserts the choice into the text. The list has the look of a [dropdown menu](/library/overlay/dropdown_menu/ui/). [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.trigger_menu.root` | nothing | Holds the triggers and what each lists. |
| `rx.ui.trigger_menu.input` | a `textarea` | The field the menu suggests into. |
| `rx.ui.trigger_menu.status` | a `div` | Says the count and the keys to screen readers; hidden from sight. |
| `rx.ui.trigger_menu.content` | a `div` | The popup of the suggestions, at the caret. |
| `rx.ui.trigger_menu.list` | a `div` | The listbox. Without children UI SDK lists the current trigger's data items in it, groups and separators included. |
| `rx.ui.trigger_menu.item` | a `div` | A suggestion: choosing it inserts it. |
| `rx.ui.trigger_menu.item_icon` | a `span` | An icon of a suggestion, which filtering and the inserted text skip. |
| `rx.ui.trigger_menu.group` | a `div` | A group of suggestions, named by its label. |
| `rx.ui.trigger_menu.group_label` | a `div` | The heading of a group. |
| `rx.ui.trigger_menu.separator` | a `div` | A line between suggestions or groups. |
| `rx.ui.trigger_menu.empty` | a `div` | Shown while nothing matches, which keeps the list open. |
| `rx.ui.trigger_menu.hint` | a `span` | Ghost text at the caret for the arguments still to type. |

## Basic Example

`rx.ui.trigger_menu(...)` builds the field, its status and the list of the triggers' data items in one call. The props of the root, such as `triggers` and `on_select`, are the root's; the others, such as `placeholder` and `name`, are the field's.

```python demo
rx.ui.trigger_menu(
    triggers=[
        {
            "char": "@",
            "items": [
                {"value": "hollis", "label": "Hollis Grant"},
                {"value": "nina", "label": "Nina Moreau"},
                {"value": "kofi", "label": "Kofi Mensah"},
            ],
        }
    ],
    empty="No one found",
    placeholder="Type @ to mention someone…",
    aria_label="Message",
    style={"width": "320px"},
)
```

```python test
def test_ui_trigger_menu_mentions_someone(demo, page):
    field = demo.get_by_role("textbox", name="Message")
    field.press_sequentially("Hi @")
    listbox = page.get_by_role("listbox")
    expect(listbox.get_by_role("option")).to_have_text([
        "Hollis Grant",
        "Nina Moreau",
        "Kofi Mensah",
    ])
    field.press_sequentially("ni")
    expect(listbox.get_by_role("option")).to_have_text(["Nina Moreau"])
    field.press("Enter")
    expect(page.get_by_role("listbox")).to_have_count(0)
    expect(field).to_have_value("Hi @Nina Moreau ")
```

```python test
def test_ui_trigger_menu_empty_and_escape(demo, page):
    field = demo.get_by_role("textbox", name="Message")
    field.press_sequentially("@zz")
    expect(page.locator('[data-slot="trigger-menu-empty"]')).to_have_text(
        "No one found"
    )
    expect(page.get_by_role("option")).to_have_count(0)
    field.press("Escape")
    expect(page.locator('[data-slot="trigger-menu-content"]')).to_have_count(0)
    expect(field).to_have_value("@zz")
```

Type @, narrow the list with a name, and press Enter to insert the highlighted person.

## Triggers as Data

Each trigger is a dict with a `char` and its `items`: strings, groups (`{"type": "group", "label": "Teams", "items": [...]}`), separators (`{"type": "separator"}`), or dicts with `value`, `label`, and optionally `keywords`, `disabled`, `after` (`"compose"`, `"continue"` or `"submit"`) and `arguments`. A trigger may also say where a match may start with `boundary` (`"start"`, `"line"`, `"word"` or `"anywhere"`), whether its query may hold `spaces`, and its `max_length`. A list given no children leaves the data items to UI SDK, which renders each group under its label with a line between groups, in the look of a menu. An item's `arguments` are asked for in turn, each a dict with a `name`, a `hint`, whether it is `required`, its own `items` and `allow_custom_value`; `rx.ui.trigger_menu.hint` shows those still to type.

```python demo exec
class UITriggerMenuState(rx.State):
    last: str = ""

    @rx.event
    def run(self, value: str, arguments: dict[str, str]):
        self.last = " ".join([f"/{value}", *arguments.values()])


def ui_trigger_menu_commands():
    tm = rx.ui.trigger_menu
    return rx.ui.flex(
        tm.root(
            tm.input(placeholder="Type / for commands…", aria_label="Command"),
            tm.hint(),
            tm.status(),
            tm.content(tm.list()),
            triggers=[
                {
                    "char": "/",
                    "boundary": "start",
                    "items": [
                        {
                            "value": "status",
                            "label": "status",
                            "arguments": [
                                {
                                    "name": "status",
                                    "hint": "<status>",
                                    "required": True,
                                    "items": ["available", "busy", "away"],
                                }
                            ],
                        },
                        {"value": "clear", "label": "clear"},
                    ],
                },
                {
                    "char": "#",
                    "items": [
                        {
                            "type": "group",
                            "label": "Teams",
                            "items": ["design", "engineering"],
                        },
                        {"type": "separator"},
                        {"type": "group", "label": "Rooms", "items": ["general"]},
                    ],
                },
            ],
            on_select=UITriggerMenuState.run,
        ),
        rx.ui.text("Last command: ", rx.ui.code(UITriggerMenuState.last)),
        direction="column",
        spacing="3",
        style={"width": "320px"},
    )
```

```python test
def test_ui_trigger_menu_command_arguments(demo, page):
    field = demo.get_by_role("textbox", name="Command")
    last = demo.get_by_role("paragraph")
    expect(last).to_have_text("Last command:")
    field.press_sequentially("/")
    expect(page.get_by_role("option")).to_have_text(["status", "clear"])
    field.press_sequentially("st")
    expect(page.get_by_role("option")).to_have_text(["status"])
    field.press("Enter")
    expect(demo.locator('[data-slot="trigger-menu-hint"]')).to_have_text("<status>")
    expect(page.get_by_role("option")).to_have_text(["available", "busy", "away"])
    page.get_by_role("option", name="busy").click()
    expect(last).to_have_text("Last command: /status busy")
```

```python test
def test_ui_trigger_menu_groups_and_separators(demo, page):
    field = demo.get_by_role("textbox", name="Command")
    field.press_sequentially("#")
    listbox = page.get_by_role("listbox")
    expect(
        listbox.get_by_role("group", name="Teams").get_by_role("option")
    ).to_have_text([
        "design",
        "engineering",
    ])
    expect(
        listbox.get_by_role("group", name="Rooms").get_by_role("option")
    ).to_have_text([
        "general",
    ])
    expect(listbox.locator('[data-slot="trigger-menu-separator"]')).to_have_count(1)
    page.get_by_role("option", name="general").click()
    expect(field).to_have_value("#general ")
    # The slash trigger only matches at the start of the field.
    field.press_sequentially("/")
    expect(page.get_by_role("listbox")).to_have_count(0)
```

## Composed Items

Items written in the list are shown in place of data items, and filtered as the query is typed. They take an icon, a group and a separator.

```python demo
rx.ui.trigger_menu.root(
    rx.ui.trigger_menu.input(placeholder="Type @…", aria_label="Note", size="1"),
    rx.ui.trigger_menu.status(),
    rx.ui.trigger_menu.content(
        rx.ui.trigger_menu.empty("Nothing matches"),
        rx.ui.trigger_menu.list(
            rx.ui.trigger_menu.group(
                rx.ui.trigger_menu.group_label("Team"),
                rx.ui.trigger_menu.item(
                    rx.ui.trigger_menu.item_icon("👤"), "Hollis Grant", value="hollis"
                ),
                rx.ui.trigger_menu.item(
                    rx.ui.trigger_menu.item_icon("👤"), "Nina Moreau", value="nina"
                ),
            ),
            rx.ui.trigger_menu.separator(),
            rx.ui.trigger_menu.item("Everyone", value="everyone", keywords=["all"]),
        ),
        variant="soft",
        size="1",
    ),
    triggers=[{"char": "@"}],
)
```

```python test
def test_ui_trigger_menu_composed_items(demo, page):
    field = demo.get_by_role("textbox", name="Note")
    field.press_sequentially("@")
    listbox = page.get_by_role("listbox")
    expect(
        listbox.get_by_role("group", name="Team").get_by_role("option")
    ).to_have_text([
        "👤Hollis Grant",
        "👤Nina Moreau",
    ])
    expect(listbox.get_by_role("option")).to_have_count(3)
    field.press_sequentially("all")
    expect(listbox.get_by_role("option")).to_have_text(["Everyone"])
    field.press("Enter")
    expect(field).to_have_value("@Everyone ")
```

```python test
def test_ui_trigger_menu_composed_empty(demo, page):
    field = demo.get_by_role("textbox", name="Note")
    field.press_sequentially("@zz")
    expect(page.locator('[data-slot="trigger-menu-empty"]')).to_have_text(
        "Nothing matches"
    )
    expect(page.get_by_role("option")).to_have_count(0)
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `triggers` | root | `list[dict]` | The texts that open the menu, and what each lists. |
| `open` | root | `bool` | Whether the menu is open, with `on_open_change`. |
| `status` | root | `"idle"`, `"loading"`, `"error"` | The state of items that come from outside. |
| `auto_highlight` | root | `bool` | Whether the first match is highlighted, so Enter chooses it. |
| `loop` | root | `bool` | Whether the arrow keys wrap at the ends. |
| `shortcut` | root | `str` | Reopens a match dismissed with Escape. |
| `dismissible` | root | `bool` | Whether Escape and an outside press can close it. |
| `pending_announcement` | root | `str` | What screen readers hear while a choice is pending. |
| `size` | input | `"1"` - `"3"` | The size of the field. |
| `variant` | input | `"surface"`, `"soft"` | The look of the field. |
| `size`, `variant`, `color_scheme`, `high_contrast` | content | `"1"`/`"2"`, `"solid"`/`"soft"` | The look of the list and its highlighted item. |
| `side`, `align`, `side_offset`, `align_offset`, `collision_padding`, `arrow_padding`, `anchor` | content | | Where the list is placed. |
| `keep_mounted` | content | `bool` | Keeps the list in the page while closed. |
| `value`, `label`, `keywords`, `disabled` | item | | What the item reports, inserts and is matched by. |
| `mirror` | item icon | `bool` | Flips the icon in right-to-left text. |

The input takes the attributes of a `textarea`, such as `name`, `placeholder`, `rows` and `on_change`.

| Event | On | Receives |
| --- | --- | --- |
| `on_select` | root, item | the `value` of the chosen item, and its arguments by name |
| `on_open_change` | root | whether the menu is open, and the trigger |
| `on_open_change_complete` | root | whether it is open, once its animation has finished |
| `on_query_change` | root | the text after the trigger, the trigger, and the argument being typed |
| `on_dismiss_attempt` | root | the reason of a dismissal `dismissible` refused |

## Styling

Each part keeps UI SDK's `data-slot` (`trigger-menu-input`, `trigger-menu-content`, `trigger-menu-item` and the rest) and its state attributes: the input and the content have `data-open` and `data-trigger`, the item `data-highlighted` and `data-disabled`, the empty part `data-empty` and `data-loading`, and the list `aria-busy` while items load.
