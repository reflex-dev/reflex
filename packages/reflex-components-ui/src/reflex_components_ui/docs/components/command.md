# rx.ui.command

A search field over an always-open list of commands, in a panel.

Human docs, with live demos: https://reflex.dev/docs/library/forms/command/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.command` | UI SDK's `Command` `[data-slot="command"]` |   |
| `rx.ui.command.root` | UI SDK's `Command` `[data-slot="command"]` |   |
| `rx.ui.command.input` | UI SDK's `CommandInput` |   |
| `rx.ui.command.status` | UI SDK's `CommandStatus` `[data-slot="command-status"]` |   |
| `rx.ui.command.empty` | UI SDK's `CommandEmpty` `[data-slot="command-empty"]` |   |
| `rx.ui.command.list` | UI SDK's `CommandList` `[data-slot="command-list"]` |   |
| `rx.ui.command.page` | UI SDK's `CommandPage` |   |
| `rx.ui.command.group` | UI SDK's `CommandGroup` |   |
| `rx.ui.command.group_label` | UI SDK's `CommandGroupLabel` |   |
| `rx.ui.command.item` | UI SDK's `CommandItem` `[data-slot="command-item"]` |   |
| `rx.ui.command.item_icon` | UI SDK's `CommandItemIcon` `[data-slot="command-item-icon"]` |   |
| `rx.ui.command.item_text` | UI SDK's `CommandItemText` `[data-slot="command-item-text"]` |   |
| `rx.ui.command.shortcut` | UI SDK's `CommandShortcut` |   |
| `rx.ui.command.separator` | UI SDK's `CommandSeparator` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_action` | `rx.ui.command`, `rx.ui.command.root` | `str` | Fired with the value of the command that runs: on Enter, a press or its shortcut. Perform the action here, and close the dialog of a palette. |
| `on_value_change` | `rx.ui.command`, `rx.ui.command.root` | `str`, `ChangeDetails` | Fired when the highlight moves: the value of the highlighted command, or `None`, then why, such as `"list-navigation"` or `"item-hover"`. |
| `on_query_change` | `rx.ui.command`, `rx.ui.command.root` | `str`, `ChangeDetails` | Fired when the search text changes: the new text, then why. |
| `on_pages_change` | `rx.ui.command`, `rx.ui.command.root` | `list[str]`, `ChangeDetails` | Fired when a page opens or the user goes back: the new stack, then why, such as `"item-press"` or `"back"`. |
| `on_load_more` | `rx.ui.command`, `rx.ui.command.root` | nothing | Fired when the highlight or the scroll reaches the last command, so the next page can load. |
| `on_select` | `rx.ui.command.item` | nothing | Fired when the command runs, before the root's `on_action`. |

## API Reference

### rx.ui.command

A command list of the commands given, in one call.

- Renders: UI SDK's `Command` `[data-slot="command"]`.
- Attributes: `aria_label` → UI SDK's `CommandInput`. `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Command` `[data-slot="command"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field and of the commands: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"ghost" \| "solid" \| "surface"` | The look of the panel: `"surface"` (the default) with a border, `"solid"` with a shadow and the highlight in the accent color, or `"ghost"`, no panel, for a command list in a dialog or a popover. |
| `color_scheme` | `AccentColor` | The accent color of the highlighted command. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the panel. |
| `high_contrast` | `bool` | With `variant="solid"`, whether the highlighted command is marked in the highest contrast. |
| `value` | `str` | The value of the highlighted command. Pass it with `on_value_change` to control the highlight; `None` highlights nothing. |
| `default_value` | `str` | The command highlighted at first, when the highlight is not controlled. |
| `query` | `str` | The search text, which filters the commands. Pass it with `on_query_change` to control it. |
| `default_query` | `str` | The search text at first. |
| `pages` | `Sequence[str]` | The stack of open pages, from the first opened to the current one. Pass it with `on_pages_change` to control it. |
| `default_pages` | `Sequence[str]` | The pages open at first. |
| `items` | `Sequence[Mapping[str, Any] \| str]` | The commands as data: dicts of a `value`, a `label` and maybe `keywords`, `disabled`, `shortcut` and `items`, a page of their own. `rx.ui.command.list` renders them when it has no children. |
| `empty_items` | `Sequence[Mapping[str, Any] \| str]` | Commands shown instead of `items` on the first page while the search is empty, such as recent ones. |
| `filter` | `"contains" \| False \| "fuzzy" \| "startsWith"` | How typing narrows the list: `"fuzzy"` (the default) keeps commands with the letters of the text in order, best first; `"contains"` and `"startsWith"` match the text itself; `False` keeps every command, for results the server filtered. |
| `auto_highlight` | `bool` | Whether the first command is highlighted while nothing else is, and the best match as the user types. Defaults to `True`. |
| `loop` | `bool` | Whether the arrow keys wrap from the last command to the first. |
| `status` | `"error" \| "idle" \| "loading"` | Whether results are `"loading"` or failed (`"error"`), for the status and empty parts. |
| `pending_announcement` | `str` | What screen readers hear once a command has been pending for a second. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_action` | `str` | Fired with the value of the command that runs: on Enter, a press or its shortcut. Perform the action here, and close the dialog of a palette. |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the highlight moves: the value of the highlighted command, or `None`, then why, such as `"list-navigation"` or `"item-hover"`. |
| `on_query_change` | `str`, `ChangeDetails` | Fired when the search text changes: the new text, then why. |
| `on_pages_change` | `list[str]`, `ChangeDetails` | Fired when a page opens or the user goes back: the new stack, then why, such as `"item-press"` or `"back"`. |
| `on_load_more` | nothing | Fired when the highlight or the scroll reaches the last command, so the next page can load. |

Styling hooks:

- Selector: `[data-slot="command"]`
- `data-loading`: Present while results load, with `status="loading"`.

### rx.ui.command.root

A search field over an always-open list of commands, in a panel.

- Renders: UI SDK's `Command` `[data-slot="command"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Command` `[data-slot="command"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field and of the commands: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"ghost" \| "solid" \| "surface"` | The look of the panel: `"surface"` (the default) with a border, `"solid"` with a shadow and the highlight in the accent color, or `"ghost"`, no panel, for a command list in a dialog or a popover. |
| `color_scheme` | `AccentColor` | The accent color of the highlighted command. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the panel. |
| `high_contrast` | `bool` | With `variant="solid"`, whether the highlighted command is marked in the highest contrast. |
| `value` | `str` | The value of the highlighted command. Pass it with `on_value_change` to control the highlight; `None` highlights nothing. |
| `default_value` | `str` | The command highlighted at first, when the highlight is not controlled. |
| `query` | `str` | The search text, which filters the commands. Pass it with `on_query_change` to control it. |
| `default_query` | `str` | The search text at first. |
| `pages` | `Sequence[str]` | The stack of open pages, from the first opened to the current one. Pass it with `on_pages_change` to control it. |
| `default_pages` | `Sequence[str]` | The pages open at first. |
| `items` | `Sequence[Mapping[str, Any] \| str]` | The commands as data: dicts of a `value`, a `label` and maybe `keywords`, `disabled`, `shortcut` and `items`, a page of their own. `rx.ui.command.list` renders them when it has no children. |
| `empty_items` | `Sequence[Mapping[str, Any] \| str]` | Commands shown instead of `items` on the first page while the search is empty, such as recent ones. |
| `filter` | `"contains" \| False \| "fuzzy" \| "startsWith"` | How typing narrows the list: `"fuzzy"` (the default) keeps commands with the letters of the text in order, best first; `"contains"` and `"startsWith"` match the text itself; `False` keeps every command, for results the server filtered. |
| `auto_highlight` | `bool` | Whether the first command is highlighted while nothing else is, and the best match as the user types. Defaults to `True`. |
| `loop` | `bool` | Whether the arrow keys wrap from the last command to the first. |
| `status` | `"error" \| "idle" \| "loading"` | Whether results are `"loading"` or failed (`"error"`), for the status and empty parts. |
| `pending_announcement` | `str` | What screen readers hear once a command has been pending for a second. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_action` | `str` | Fired with the value of the command that runs: on Enter, a press or its shortcut. Perform the action here, and close the dialog of a palette. |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the highlight moves: the value of the highlighted command, or `None`, then why, such as `"list-navigation"` or `"item-hover"`. |
| `on_query_change` | `str`, `ChangeDetails` | Fired when the search text changes: the new text, then why. |
| `on_pages_change` | `list[str]`, `ChangeDetails` | Fired when a page opens or the user goes back: the new stack, then why, such as `"item-press"` or `"back"`. |
| `on_load_more` | nothing | Fired when the highlight or the scroll reaches the last command, so the next page can load. |

Styling hooks:

- Selector: `[data-slot="command"]`
- `data-loading`: Present while results load, with `status="loading"`.

### rx.ui.command.input

The search field, which keeps the focus while the keys move the highlight. Name it with ``aria_label``.

- Renders: UI SDK's `CommandInput`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandInput`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `placeholder` | `str` | What the field shows while it is empty. |
| `auto_focus` | `bool` | Whether the field takes the focus on load. |

### rx.ui.command.status

A polite live region for loading and failures.

- Renders: UI SDK's `CommandStatus` `[data-slot="command-status"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandStatus` `[data-slot="command-status"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="command-status"]`
- `data-loading`: Present while results load, with `status="loading"`.

### rx.ui.command.empty

Shown while no command matches. Place it outside the list.

- Renders: UI SDK's `CommandEmpty` `[data-slot="command-empty"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandEmpty` `[data-slot="command-empty"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="command-empty"]`
- `data-loading`: Present while results load, with `status="loading"`.
- `data-empty`: Present while no command matches.

### rx.ui.command.list

The listbox of the commands, always shown.

- Renders: UI SDK's `CommandList` `[data-slot="command-list"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandList` `[data-slot="command-list"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="command-list"]`
- `data-has-icons`: Present while any command inside holds an icon part, so items without one can line up.

### rx.ui.command.page

The commands shown while this page is on top. It renders no element.

- Renders: UI SDK's `CommandPage`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandPage`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The name of the page, which the `page` of a command opens. Leave it out for the first page. |

### rx.ui.command.group

A group of commands, hidden while none of them matches.

- Renders: UI SDK's `CommandGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.command.group_label

The heading of a group, which names it.

- Renders: UI SDK's `CommandGroupLabel`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandGroupLabel`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.command.item

A command. Pressing it, Enter while it is highlighted or its shortcut runs it.

- Renders: UI SDK's `CommandItem` `[data-slot="command-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandItem` `[data-slot="command-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the item, unique in the list. |
| `label` | `str` | The text of the item when its content is not plain text: what typing and the search match, and what a field shows once the item is chosen. |
| `disabled` | `bool` | Whether the item cannot be chosen: the keys and the pointer pass over it. |
| `index` | `int` | The place of the item among all those that show, for a long list that renders only some. |
| `keywords` | `Sequence[str]` | More words the search matches. |
| `shortcut` | `str` | A keyboard shortcut that runs the command while it is in the page, such as `"mod+p"`: ⌘P on Apple platforms, Ctrl+P elsewhere. A `rx.ui.command.shortcut` inside shows it. |
| `page` | `str` | The page choosing the command opens, by the `value` of a `rx.ui.command.page`. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_select` | nothing | Fired when the command runs, before the root's `on_action`. |

Styling hooks:

- Selector: `[data-slot="command-item"]`
- `data-disabled`: Present when the command can't run. Arrow keys skip it.
- `data-highlighted`: Present on the highlighted command, which Enter runs. Focus stays in the field.
- `data-pending`: Present while the Promise the command's `onSelect` or `onAction` returned is running.
- `data-has-icon`: Present on a command while it holds an icon part.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `[data-highlighted]`.

### rx.ui.command.item_icon

An icon at the start of a command, which filtering skips.

- Renders: UI SDK's `CommandItemIcon` `[data-slot="command-item-icon"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandItemIcon` `[data-slot="command-item-icon"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `mirror` | `bool` | Whether the icon flips in right-to-left text, for an icon that points a way. |

Styling hooks:

- Selector: `[data-slot="command-item-icon"]`
- `data-mirror`: Present on an icon that flips in right-to-left text, with `mirror`.
- rx.ui's own styles select it by `[data-highlighted]`, `[data-mirror]`.

### rx.ui.command.item_text

The text of a command, with what the search matched marked.

- Renders: UI SDK's `CommandItemText` `[data-slot="command-item-text"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandItemText` `[data-slot="command-item-text"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="command-item-text"]`
- `data-matched`: Present on a command's text while the search matched part of it, which is marked.

### rx.ui.command.shortcut

The keys of the command's shortcut, formatted for the platform, at the end of its row.

- Renders: UI SDK's `CommandShortcut`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandShortcut`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `shortcut` | `str` | The keys to show, such as `"mod+p"`. Inside a command, its `shortcut`. |

Styling hooks:

- rx.ui's own styles select it by `[data-highlighted]`.

### rx.ui.command.separator

A line between groups, hidden while the list is filtered.

- Renders: UI SDK's `CommandSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CommandSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
