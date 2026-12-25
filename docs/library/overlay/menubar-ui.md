---
components:
  - rx.ui.menubar.root
  - rx.ui.menubar.menu
  - rx.ui.menubar.trigger
  - rx.ui.menubar.content
  - rx.ui.menubar.item
  - rx.ui.menubar.checkbox_item
  - rx.ui.menubar.radio_group
  - rx.ui.menubar.radio_item
  - rx.ui.menubar.item_indicator
  - rx.ui.menubar.item_icon
  - rx.ui.menubar.shortcut
  - rx.ui.menubar.group
  - rx.ui.menubar.group_label
  - rx.ui.menubar.separator
  - rx.ui.menubar.sub
  - rx.ui.menubar.sub_trigger
  - rx.ui.menubar.sub_content
---
```python exec
import reflex as rx
```

# Menubar

`rx.ui.menubar` is a row of menus, as in a desktop application, with one tab stop. It renders UI SDK's menubar and the parts of its menu, whose styles are compiled at build time: UI SDK moves between the triggers with the arrow keys, opens a menu with Enter, Space or the arrow towards it, switches the open menu when the pointer moves to another trigger, and moves through the items, opens submenus and checks items as a menu does. The menus have the look of [dropdown menu](/library/overlay/dropdown_menu/ui/). [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.menubar.root` | a `div` | The bar: one tab stop, the arrow keys between its menus. |
| `rx.ui.menubar.menu` | nothing | A menu of the bar: holds whether it is open, and reports its items. |
| `rx.ui.menubar.trigger` | a `button` | The button of the bar that opens its menu. |
| `rx.ui.menubar.content` | a `div` | The popup of the menu, which holds its items. |
| `rx.ui.menubar.item` | a `div` | An action. Choosing it fires the menu's `on_action` with its `value`. |
| `rx.ui.menubar.checkbox_item` | a `div` | An item that checks and unchecks an option, with a check before its text. |
| `rx.ui.menubar.radio_group` | a `div` | Radio items that share one value. |
| `rx.ui.menubar.radio_item` | a `div` | An item of a radio group, with a check before its text while it is the value. |
| `rx.ui.menubar.item_indicator` | a `span` | A check of your own for a checkbox or radio item, in place of the default one. |
| `rx.ui.menubar.item_icon` | a `span` | An icon inside an item, which screen readers and typeahead skip. |
| `rx.ui.menubar.shortcut` | a `span` | Keys an app writes after the text of an item without a `shortcut`. |
| `rx.ui.menubar.group` | a `div` | A group of items, named by its label. |
| `rx.ui.menubar.group_label` | a `div` | The heading of a group. |
| `rx.ui.menubar.separator` | a `div` | A line between items or groups. |
| `rx.ui.menubar.sub` | nothing | A submenu, inside the content of a menu. |
| `rx.ui.menubar.sub_trigger` | a `div` | The item that opens its submenu, with a chevron. |
| `rx.ui.menubar.sub_content` | a `div` | The popup of a submenu, in the look of its menu. |

## Basic Example

```python demo
rx.ui.menubar.root(
    rx.ui.menubar.menu(
        rx.ui.menubar.trigger("File"),
        rx.ui.menubar.content(
            rx.ui.menubar.item("New Document", value="new", shortcut="mod+n"),
            rx.ui.menubar.item("Open…", value="open", shortcut="mod+o"),
            rx.ui.menubar.separator(),
            rx.ui.menubar.sub(
                rx.ui.menubar.sub_trigger("Export"),
                rx.ui.menubar.sub_content(
                    rx.ui.menubar.item("PDF", value="pdf"),
                    rx.ui.menubar.item("Markdown", value="markdown"),
                ),
            ),
        ),
    ),
    rx.ui.menubar.menu(
        rx.ui.menubar.trigger("Edit"),
        rx.ui.menubar.content(
            rx.ui.menubar.item("Undo", value="undo", shortcut="mod+z", disabled=True),
            rx.ui.menubar.item("Redo", value="redo", shortcut="mod+shift+z"),
        ),
    ),
    aria_label="Application",
)
```

```python test
def test_ui_menubar_opens_menus_and_submenu(demo, page):
    bar = demo.get_by_role("menubar", name="Application")
    expect(bar.get_by_role("menuitem")).to_have_text(["File", "Edit"])
    file = bar.get_by_role("menuitem", name="File")
    file.click()
    expect(file).to_have_attribute("aria-expanded", "true")
    menu = page.get_by_role("menu")
    # UI SDK writes "mod" as Ctrl, or as ⌘ on Apple systems, between isolates.
    apple = page.evaluate("/Mac|iPhone|iPad/.test(navigator.platform)")

    def keys(other, glyphs):
        return f"\u2066{glyphs if apple else other}\u2069"

    expect(menu.get_by_role("menuitem")).to_have_text([
        "New Document" + keys("Ctrl+N", "⌘N"),
        "Open…" + keys("Ctrl+O", "⌘O"),
        "Export",
    ])
    expect(menu.get_by_role("menuitem", name="New Document")).to_have_attribute(
        "aria-keyshortcuts", "Meta+N" if apple else "Control+N"
    )
    menu.get_by_role("menuitem", name="Export").hover()
    expect(page.get_by_role("menu").last.get_by_role("menuitem")).to_have_text([
        "PDF",
        "Markdown",
    ])
    # Pointing at another trigger switches the open menu.
    bar.get_by_role("menuitem", name="Edit").hover()
    expect(page.get_by_role("menu")).to_have_count(1)
    expect(page.get_by_role("menu").get_by_role("menuitem")).to_have_text([
        "Undo" + keys("Ctrl+Z", "⌘Z"),
        "Redo" + keys("Ctrl+Shift+Z", "⌘⇧Z"),
    ])
    expect(page.get_by_role("menuitem", name="Undo")).to_be_disabled()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
```

```python test
def test_ui_menubar_keyboard(demo, page):
    bar = demo.get_by_role("menubar", name="Application")
    file = bar.get_by_role("menuitem", name="File")
    edit = bar.get_by_role("menuitem", name="Edit")
    expect(file).to_have_attribute("tabindex", "0")
    expect(edit).to_have_attribute("tabindex", "-1")
    file.focus()
    file.press("ArrowRight")
    expect(edit).to_be_focused()
    edit.press("ArrowDown")
    expect(page.get_by_role("menu")).to_be_visible()
    # A disabled item stays focusable, with aria-disabled.
    expect(page.get_by_role("menuitem", name="Undo")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("menuitem", name="Redo")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(edit).to_be_focused()
```

Tab into the bar, then use Left and Right to choose a menu and Down to open it. Once a menu is open, pointing at another trigger opens its menu instead.

## Actions, Checkboxes and Radio Groups

A menu fires `on_action` with the `value` of any plain item chosen in it or its submenus. A checkbox item and a radio group take `checked` or `value` from state, and report a change with `on_checked_change` and `on_value_change`.

```python demo exec
class UIMenubarState(rx.State):
    last: str = ""
    ruler: bool = True
    appearance: str = "system"

    @rx.event
    def run(self, value: str):
        self.last = value

    @rx.event
    def set_ruler(self, ruler: bool):
        self.ruler = ruler

    @rx.event
    def set_appearance(self, appearance: str):
        self.appearance = appearance


def ui_menubar_state():
    return rx.ui.flex(
        rx.ui.menubar.root(
            rx.ui.menubar.menu(
                rx.ui.menubar.trigger("File"),
                rx.ui.menubar.content(
                    rx.ui.menubar.item("Save", value="save", shortcut="mod+s"),
                    rx.ui.menubar.item("Print", value="print", shortcut="mod+p"),
                ),
                on_action=UIMenubarState.run,
            ),
            rx.ui.menubar.menu(
                rx.ui.menubar.trigger("View"),
                rx.ui.menubar.content(
                    rx.ui.menubar.checkbox_item(
                        "Show Ruler",
                        value="ruler",
                        checked=UIMenubarState.ruler,
                        on_checked_change=UIMenubarState.set_ruler,
                    ),
                    rx.ui.menubar.separator(),
                    rx.ui.menubar.radio_group(
                        rx.ui.menubar.group_label("Appearance"),
                        rx.ui.menubar.radio_item("Light", value="light"),
                        rx.ui.menubar.radio_item("Dark", value="dark"),
                        rx.ui.menubar.radio_item("System", value="system"),
                        value=UIMenubarState.appearance,
                        on_value_change=UIMenubarState.set_appearance,
                    ),
                ),
            ),
        ),
        rx.ui.text("Last action: ", rx.ui.code(UIMenubarState.last)),
        rx.ui.text("Appearance: ", rx.ui.code(UIMenubarState.appearance)),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_menubar_actions_checkboxes_and_radios(demo, page):
    bar = demo.get_by_role("menubar")
    paragraphs = demo.get_by_role("paragraph")
    expect(paragraphs).to_have_text(["Last action:", "Appearance: system"])
    bar.get_by_role("menuitem", name="File").click()
    page.get_by_role("menuitem", name="Print").click()
    expect(page.get_by_role("menu")).to_have_count(0)
    expect(paragraphs).to_have_text(["Last action: print", "Appearance: system"])
    bar.get_by_role("menuitem", name="View").click()
    ruler = page.get_by_role("menuitemcheckbox", name="Show Ruler")
    expect(ruler).to_be_checked()
    expect(page.get_by_role("menuitemradio")).to_have_text(["Light", "Dark", "System"])
    expect(page.get_by_role("menuitemradio", name="System")).to_be_checked()
    ruler.click()
    expect(ruler).not_to_be_checked()
    page.get_by_role("menuitemradio", name="Dark").click()
    expect(paragraphs).to_have_text(["Last action: print", "Appearance: dark"])
```

A menu's own `on_checked_change` and `on_value_change` fire for every checkbox item and radio group in it: a handler that takes two arguments also receives the item's `value`, or the group's `name`.

## Sizes, Variants and Orientation

The bar's `size` (`"1"` to `"3"`) sizes its triggers, and its `variant` is `"surface"` (the default), `"soft"` or `"ghost"`. The content of a menu has the `size`, `variant` and `high_contrast` of a dropdown menu's. A vertical bar moves between its menus with Up and Down, and opens them to the side.

```python demo
rx.ui.flex(
    rx.ui.menubar.root(
        *[
            rx.ui.menubar.menu(
                rx.ui.menubar.trigger(label),
                rx.ui.menubar.content(
                    rx.ui.menubar.item(f"Open {label}"),
                    rx.ui.menubar.item("Mark all as read"),
                    variant="soft",
                    size="1",
                ),
            )
            for label in ["Inbox", "Drafts", "Archive"]
        ],
        orientation="vertical",
        variant="soft",
        size="1",
    ),
    rx.ui.menubar.root(
        rx.ui.menubar.menu(
            rx.ui.menubar.trigger("Share"),
            rx.ui.menubar.content(rx.ui.menubar.item("Copy link")),
        ),
        variant="ghost",
        size="3",
        color_scheme="crimson",
    ),
    spacing="4",
    align="start",
)
```

```python test
def test_ui_menubar_vertical_and_variants(demo, page):
    bars = demo.get_by_role("menubar")
    expect(bars).to_have_count(2)
    vertical = bars.first
    expect(vertical).to_have_attribute("aria-orientation", "vertical")
    expect(vertical.get_by_role("menuitem")).to_have_text([
        "Inbox",
        "Drafts",
        "Archive",
    ])
    inbox = vertical.get_by_role("menuitem", name="Inbox")
    inbox.focus()
    inbox.press("ArrowDown")
    expect(vertical.get_by_role("menuitem", name="Drafts")).to_be_focused()
    vertical.get_by_role("menuitem", name="Drafts").press("ArrowRight")
    expect(page.get_by_role("menu").get_by_role("menuitem")).to_have_text([
        "Open Drafts",
        "Mark all as read",
    ])
    expect(page.get_by_role("menu")).to_have_attribute("data-side", "right")
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
    bars.last.get_by_role("menuitem", name="Share").click()
    expect(page.get_by_role("menu").get_by_role("menuitem")).to_have_text(["Copy link"])
    page.get_by_role("menuitem", name="Copy link").click()
    expect(page.get_by_role("menu")).to_have_count(0)
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `orientation` | root | `"horizontal"`, `"vertical"` | Which arrow keys move between the menus. |
| `loop` | root, menu, sub | `bool` | Whether the arrow keys wrap at the ends. |
| `disabled` | root, trigger, items | `bool` | Stops opening or running; it stays focusable with `aria-disabled`. |
| `modal` | root, menu | `bool`, `"pointer"` | `"pointer"`: an outside press only closes the menu; `True` also makes the page inert. |
| `size` | root | `"1"` - `"3"` | The size of the bar and its triggers. |
| `variant` | root | `"surface"`, `"soft"`, `"ghost"` | The look of the bar. |
| `color_scheme` | root, content, items | an accent color | The tint of an open trigger, of a highlighted item, or of an item. |
| `open`, `default_open` | menu, sub | `bool` | Whether the menu is open. |
| `delay` | menu, sub | `int` | Milliseconds before a submenu opens under the pointer. |
| `dismissible` | menu | `bool` | Whether Escape and an outside press can close it. |
| `pending_announcement` | menu | `str` | What screen readers hear while an item is pending. |
| `shortcut` | trigger | `str` | A key, like `"mod+j"`, that opens the menu from anywhere. |
| `focusable_when_disabled` | trigger | `bool` | Keeps a disabled trigger in the tab order. |
| `size`, `variant`, `high_contrast` | content | `"1"`/`"2"`, `"solid"`/`"soft"`, `bool` | The look of the menu and its highlighted item. |
| `side`, `align`, `side_offset`, `align_offset`, `collision_padding`, `arrow_padding`, `anchor` | content, sub content | | Where the menu is placed. |
| `final_focus` | content, sub content | `str` | Where the focus goes when the menu closes. |
| `keep_mounted` | content, sub content, item indicator | `bool` | Keeps the part in the page while closed or unchecked. |
| `value` | item, checkbox item, radio item, radio group | `str` | What the item reports, or the group's selected value. |
| `label` | items | `str` | The text typeahead matches. |
| `shortcut` | item | `str` | Shown after the text, like ⌘N, and said in `aria-keyshortcuts`. |
| `destructive` | item | `bool` | Marks the item with `data-destructive`. |
| `close_on_select` | items | `bool` | Whether choosing the item closes the menu. |
| `checked`, `default_checked` | checkbox item | `bool` | Whether it is checked. |
| `default_value`, `name` | radio group | `str` | The first value, and the name the menu reports. |
| `mirror` | item icon | `bool` | Flips the icon in right-to-left text. |

| Event | On | Receives |
| --- | --- | --- |
| `on_open_change` | menu, sub | whether it is now open |
| `on_open_change_complete` | menu, sub | whether it is open, once its animation has finished |
| `on_action` | menu | the `value` of the item chosen |
| `on_checked_change` | menu | whether an item is checked, and its `value` |
| `on_value_change` | menu | the value of a radio group, and its `name` |
| `on_dismiss_attempt` | menu | the reason of a dismissal `dismissible` refused |
| `on_select` | item | nothing, when it is chosen |
| `on_checked_change` | checkbox item | whether it is checked |
| `on_value_change` | radio group | the selected value |

## Styling

Each part keeps UI SDK's `data-slot` (`menubar`, `menu-trigger`, `menu-content`, `menu-item`, `menu-checkbox-item`, `menu-radio-item` and the rest) and its state attributes: the bar has `data-orientation`, `data-disabled` and `data-open` while a menu is open; a trigger has `data-open` for its own menu; an item has `data-highlighted`, `data-disabled`, `data-checked` and `data-destructive`.

```python demo
rx.ui.menubar.root(
    rx.ui.menubar.menu(
        rx.ui.menubar.trigger(
            "Account",
            style={"text_transform": "uppercase", "letter_spacing": "0.08em"},
        ),
        rx.ui.menubar.content(rx.ui.menubar.item("Sign out", color_scheme="red")),
    ),
)
```

```python test
def test_ui_menubar_trigger_style(demo, page):
    trigger = demo.get_by_role("menuitem", name="Account")
    expect(trigger).to_have_css("text-transform", "uppercase")
    expect(trigger).to_have_css("letter-spacing", "1.12px")
    trigger.click()
    expect(page.get_by_role("menu").get_by_role("menuitem")).to_have_text(["Sign out"])
```
