# rx.ui.trigger_menu

Opens suggestions at the caret when a trigger such as @, / or # is typed.

Human docs, with live demos: https://reflex.dev/docs/library/forms/trigger_menu/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.trigger_menu.root` | UI SDK's `TriggerMenu` |   |
| `rx.ui.trigger_menu.input` | UI SDK's `TriggerMenuInput` `[data-slot="trigger-menu-input"]` |   |
| `rx.ui.trigger_menu.status` | UI SDK's `TriggerMenuStatus` |   |
| `rx.ui.trigger_menu.content` | UI SDK's `TriggerMenuContent` `[data-slot="trigger-menu-content"]` |   |
| `rx.ui.trigger_menu.list` | UI SDK's `TriggerMenuList` |   |
| `rx.ui.trigger_menu.item` | UI SDK's `TriggerMenuItem` `[data-slot="trigger-menu-item"]` |   |
| `rx.ui.trigger_menu.item_icon` | UI SDK's `TriggerMenuItemIcon` `[data-slot="trigger-menu-item-icon"]` |   |
| `rx.ui.trigger_menu.group` | UI SDK's `TriggerMenuGroup` |   |
| `rx.ui.trigger_menu.group_label` | UI SDK's `TriggerMenuGroupLabel` |   |
| `rx.ui.trigger_menu.separator` | UI SDK's `TriggerMenuSeparator` |   |
| `rx.ui.trigger_menu.empty` | UI SDK's `TriggerMenuEmpty` `[data-slot="trigger-menu-empty"]` |   |
| `rx.ui.trigger_menu.hint` | UI SDK's `TriggerMenuHint` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.trigger_menu.root` | `bool`, `str` | Fired when the menu opens or closes, with whether it is open and, to a handler that takes two, the trigger. |
| `on_open_change_complete` | `rx.ui.trigger_menu.root` | `bool` | Fired once the menu has finished opening or closing, after its animation. |
| `on_query_change` | `rx.ui.trigger_menu.root` | `str`, `str`, `str` | Fired when the text after the trigger changes, with the query and, to a handler that takes more, the trigger and the argument being typed. |
| `on_select` | `rx.ui.trigger_menu.root` | `str`, `dict[str, str]` | Fired when an item is chosen with every required argument, with its value and, to a handler that takes two, the arguments by name. The choice is inserted. |
| `on_dismiss_attempt` | `rx.ui.trigger_menu.root` | `str` | Fired when dismissible refused a dismissal made on purpose, with its reason. |
| `on_focus` | `rx.ui.trigger_menu.input` | `str` | Fired when the input gains focus |
| `on_blur` | `rx.ui.trigger_menu.input` | `str` | Fired when the input loses focus |
| `on_change` | `rx.ui.trigger_menu.input` | `str` | Fired when the input value changes |
| `on_key_down` | `rx.ui.trigger_menu.input` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `rx.ui.trigger_menu.input` | `str`, `KeyInputInfo` | Fired when a key is released |
| `on_select` | `rx.ui.trigger_menu.item` | `str`, `dict[str, str]` | Fired before the menu's on_select, with the value and, to a handler that takes two, the arguments by name. |

## API Reference

### rx.ui.trigger_menu.root

Opens suggestions at the caret when a trigger such as @, / or # is typed.

- Renders: UI SDK's `TriggerMenu`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenu`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `triggers` | `Sequence[dict[str, Any]]` | The texts that open the menu, and what each lists: dicts with "char" (such as "@"), and optionally "items" (strings, or dicts with "value", "label", "keywords", "disabled", "after" and "arguments"), "boundary" ("start", "line", "word" or "anywhere"), "spaces", "max_length" and "type". |
| `open` | `bool` | Whether the menu is open. Pass it with on_open_change to control it; it shows only while there is a match. |
| `status` | `"error" \| "idle" \| "loading"` | Whether items that come from outside are "idle", "loading" or failed ("error"), for the status and the empty part. |
| `auto_highlight` | `bool` | Whether the first match is highlighted, so Enter and Tab choose it. |
| `loop` | `bool` | Whether the arrow keys wrap from the last item to the first. |
| `shortcut` | `str` | Reopens a match dismissed with Escape. Control+Space by default. |
| `dismissible` | `bool` | Whether Escape, an outside press or focus leaving can close the menu. |
| `pending_announcement` | `str` | What screen readers hear once a choice has been pending for a second. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `str` | Fired when the menu opens or closes, with whether it is open and, to a handler that takes two, the trigger. |
| `on_open_change_complete` | `bool` | Fired once the menu has finished opening or closing, after its animation. |
| `on_query_change` | `str`, `str`, `str` | Fired when the text after the trigger changes, with the query and, to a handler that takes more, the trigger and the argument being typed. |
| `on_select` | `str`, `dict[str, str]` | Fired when an item is chosen with every required argument, with its value and, to a handler that takes two, the arguments by name. The choice is inserted. |
| `on_dismiss_attempt` | `str` | Fired when dismissible refused a dismissal made on purpose, with its reason. |

### rx.ui.trigger_menu.input

The field the menu suggests into: a textarea.

- Renders: UI SDK's `TriggerMenuInput` `[data-slot="trigger-menu-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuInput` `[data-slot="trigger-menu-input"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `auto_complete` | `str` | Whether the form control should have autocomplete enabled |
| `auto_focus` | `bool` | Automatically focuses the textarea when the page loads |
| `auto_height` | `bool` | Automatically fit the content height to the text (use min-height with this prop) |
| `cols` | `int \| str` | Visible width of the text control, in average character widths |
| `default_value` | `str` | The default value of the textarea when initially rendered |
| `dirname` | `str` | Name part of the textarea to submit in 'dir' and 'name' pair when form is submitted |
| `disabled` | `bool` | Disables the textarea |
| `enter_key_submit` | `bool` | Enter key submits form (shift-enter adds new line) |
| `form` | `str` | Associates the textarea with a form (by id) |
| `max_length` | `int \| str` | Maximum number of characters allowed in the textarea |
| `min_length` | `int \| str` | Minimum number of characters required in the textarea |
| `name` | `str` | Name of the textarea, used when submitting the form |
| `placeholder` | `str` | Placeholder text in the textarea |
| `read_only` | `bool` | Indicates whether the textarea is read-only |
| `required` | `bool` | Indicates that the textarea is required |
| `rows` | `int \| str` | Visible number of lines in the text control |
| `value` | `str` | The controlled value of the textarea, read only unless used with on_change |
| `wrap` | `str` | How the text in the textarea is to be wrapped when submitting the form |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field: "1" - "3". |
| `variant` | `"soft" \| "surface"` | The look of the field: "surface" (the default) or "soft". |
| `color_scheme` | `AccentColor` | The accent color of the soft variant. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_focus` | `str` | Fired when the input gains focus |
| `on_blur` | `str` | Fired when the input loses focus |
| `on_change` | `str` | Fired when the input value changes |
| `on_key_down` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `str`, `KeyInputInfo` | Fired when a key is released |

Styling hooks:

- Selector: `[data-slot="trigger-menu-input"]`
- `data-closed`: Present while the list is closed, including while it animates out.
- `data-open`: Present while the list is open.
- `data-trigger`: The trigger of the current match, like `@`, while there is one.
- rx.ui's own styles select it by `:disabled`, `:focus`.

### rx.ui.trigger_menu.status

A polite status that says the count and the keys, hidden but to screen readers.

- Renders: UI SDK's `TriggerMenuStatus`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuStatus`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.trigger_menu.content

The popup of the suggestions, anchored at the caret.

- Renders: UI SDK's `TriggerMenuContent` `[data-slot="trigger-menu-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuContent` `[data-slot="trigger-menu-content"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2"]` | The size of the list: "1" or "2". |
| `variant` | `"soft" \| "solid"` | How the highlighted item looks: "solid" (the default) or "soft". |
| `color_scheme` | `AccentColor` | The accent color of the highlighted item. |
| `high_contrast` | `bool` | Whether the highlighted item has higher contrast. |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | Which side of the caret the list opens on. Flips when there is no room. Defaults to "bottom". |
| `align` | `"center" \| "end" \| "start"` | How the list lines up with the trigger along that side. Defaults to "start". |
| `side_offset` | `float \| int` | The gap between the line of text and the list, in pixels. Defaults to 4. |
| `align_offset` | `float \| int` | The shift along the text, in pixels. |
| `collision_padding` | `float \| int` | The space to keep from the edges of the viewport, in pixels. Defaults to 10. |
| `arrow_padding` | `float \| int` | The space to keep between an arrow and the corners of the list, in pixels. |
| `anchor` | `str` | A CSS selector of the element to place the list against, instead of the caret. |
| `keep_mounted` | `bool` | Whether the list stays in the page, hidden, while closed. |

Styling hooks:

- Selector: `[data-slot="trigger-menu-content"]`
- `data-closed`: Present while the list is closed, including while it animates out.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while the list animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the list ended up, after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How the list lines up with the trigger.
- `data-open`: Present while the list is open.
- `data-trigger`: The trigger of the current match, like `@`, while there is one.
- `data-has-icons`: Present while any item inside holds an icon part, so items without one can line up.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`, `:popover-open`.

### rx.ui.trigger_menu.list

The listbox. Without children, UI SDK renders the current trigger's items, filtered.

- Renders: UI SDK's `TriggerMenuList`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuList`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- rx.ui's own styles select it by `[aria-busy='true']`.

### rx.ui.trigger_menu.item

A suggestion: choosing it inserts it into the text.

- Renders: UI SDK's `TriggerMenuItem` `[data-slot="trigger-menu-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuItem` `[data-slot="trigger-menu-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | What on_select receives when the item is chosen. |
| `label` | `str` | The text inserted and matched, when what the item shows is not plain text. |
| `keywords` | `Sequence[str]` | More words filtering matches. |
| `disabled` | `bool` | Keeps the item from being chosen. It can still be highlighted. |
| `color_scheme` | `AccentColor` | The accent color of the item. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_select` | `str`, `dict[str, str]` | Fired before the menu's on_select, with the value and, to a handler that takes two, the arguments by name. |

Styling hooks:

- Selector: `[data-slot="trigger-menu-item"]`
- `data-disabled`: Present when the item can't be chosen.
- `data-highlighted`: Present on the highlighted item. Focus stays in the field.
- `data-has-icon`: Present on an item while it holds an icon part.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.trigger_menu.item_icon

An icon inside a suggestion, which screen readers and filtering skip.

- Renders: UI SDK's `TriggerMenuItemIcon` `[data-slot="trigger-menu-item-icon"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuItemIcon` `[data-slot="trigger-menu-item-icon"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `mirror` | `bool` | Flips the icon in right-to-left text, for icons that point a way. |

Styling hooks:

- Selector: `[data-slot="trigger-menu-item-icon"]`
- `data-mirror`: Present on an icon that flips in right-to-left text, with `mirror`.

### rx.ui.trigger_menu.group

A group of items, named by its label.

- Renders: UI SDK's `TriggerMenuGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.trigger_menu.group_label

The heading of a group, which names it.

- Renders: UI SDK's `TriggerMenuGroupLabel`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuGroupLabel`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.trigger_menu.separator

A line between items or groups, hidden from screen readers.

- Renders: UI SDK's `TriggerMenuSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.trigger_menu.empty

Shown while no item matches, which keeps the list open.

- Renders: UI SDK's `TriggerMenuEmpty` `[data-slot="trigger-menu-empty"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuEmpty` `[data-slot="trigger-menu-empty"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="trigger-menu-empty"]`
- `data-empty`: Present while no item matches.
- `data-loading`: Present while items load.

### rx.ui.trigger_menu.hint

Ghost text at the caret for the arguments still to type, like <status>.

- Renders: UI SDK's `TriggerMenuHint`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TriggerMenuHint`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
