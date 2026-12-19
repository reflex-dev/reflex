# rx.ui.menubar

A row of menus with one tab stop, which sizes their triggers.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/menubar/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.menubar` | UI SDK's `Menubar` `[data-slot="menubar"]` |   |
| `rx.ui.menubar.root` | UI SDK's `Menubar` `[data-slot="menubar"]` |   |
| `rx.ui.menubar.menu` | no element: UI SDK's `Menu` holds the state of its parts |   |
| `rx.ui.menubar.trigger` | UI SDK's `MenuTrigger` `[data-slot="menu-trigger"]` |   |
| `rx.ui.menubar.content` | UI SDK's `MenuContent` `[data-slot="menu-content"]` |   |
| `rx.ui.menubar.item` | UI SDK's `MenuItem` `[data-slot="menu-item"]` |   |
| `rx.ui.menubar.checkbox_item` | UI SDK's `MenuCheckboxItem` `[data-slot="menu-checkbox-item"]` |   |
| `rx.ui.menubar.radio_group` | UI SDK's `MenuRadioGroup` |   |
| `rx.ui.menubar.radio_item` | UI SDK's `MenuRadioItem` `[data-slot="menu-radio-item"]` |   |
| `rx.ui.menubar.item_indicator` | UI SDK's `MenuItemIndicator` `[data-slot="menu-item-indicator"]` |   |
| `rx.ui.menubar.item_icon` | UI SDK's `MenuItemIcon` `[data-slot="menu-item-icon"]` |   |
| `rx.ui.menubar.shortcut` | UI SDK's `MenuShortcut` |   |
| `rx.ui.menubar.group` | UI SDK's `MenuGroup` |   |
| `rx.ui.menubar.group_label` | UI SDK's `MenuGroupLabel` |   |
| `rx.ui.menubar.separator` | UI SDK's `MenuSeparator` |   |
| `rx.ui.menubar.sub` | no element: UI SDK's `MenuSub` holds the state of its parts |   |
| `rx.ui.menubar.sub_trigger` | UI SDK's `MenuSubTrigger` |   |
| `rx.ui.menubar.sub_content` | UI SDK's `MenuSubContent` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.menubar.menu` | `bool`, `ChangeDetails` | Fired when the menu opens or closes, with whether it is open. |
| `on_open_change_complete` | `rx.ui.menubar.menu` | `bool` | Fired once the menu has finished opening or closing, after its animation. |
| `on_action` | `rx.ui.menubar.menu` | `str` | Fired when a plain item of the menu or its submenus is chosen, with the value of the item. |
| `on_checked_change` | `rx.ui.menubar.menu` | `bool`, `str` | Fired when a checkbox item of the menu or its submenus toggles, with whether it is checked and, to a handler that takes two, the value of the item. |
| `on_value_change` | `rx.ui.menubar.menu` | `str`, `str` | Fired when a radio group of the menu or its submenus changes, with the value and, to a handler that takes two, the name of the group. |
| `on_dismiss_attempt` | `rx.ui.menubar.menu` | `str` | Fired when dismissible refused a dismissal made on purpose, with its reason. |
| `on_select` | `rx.ui.menubar.item` | nothing | Fired when the item is chosen, by the pointer or the keyboard. |
| `on_checked_change` | `rx.ui.menubar.checkbox_item` | `bool`, `ChangeDetails` | Fired when the item toggles, with whether it is checked. |
| `on_value_change` | `rx.ui.menubar.radio_group` | `str`, `ChangeDetails` | Fired when the selection changes, with the selected value. |
| `on_open_change` | `rx.ui.menubar.sub` | `bool`, `ChangeDetails` | Fired when the submenu opens or closes, with whether it is open. |
| `on_open_change_complete` | `rx.ui.menubar.sub` | `bool` | Fired once the submenu has finished opening or closing. |

## API Reference

### rx.ui.menubar

A row of menus with one tab stop, which sizes their triggers.

- Renders: UI SDK's `Menubar` `[data-slot="menubar"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Menubar` `[data-slot="menubar"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between the menus: "horizontal" (left and right) or "vertical" (up and down). A vertical bar opens its menus to the side. |
| `loop` | `bool` | Whether the arrow keys wrap from the last menu to the first. Defaults to True. |
| `disabled` | `bool` | Stops every menu from opening. The triggers stay focusable with aria-disabled. |
| `modal` | `"pointer" \| bool` | The modal setting of every menu that sets none: "pointer" (the default) makes an outside press only close the menu, True also makes the rest of the page inert, False lets outside presses reach what they hit. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the bar and its triggers: "1" - "3". |
| `variant` | `"ghost" \| "soft" \| "surface"` | The look of the bar: "surface" (the default), "soft" or "ghost". |
| `color_scheme` | `AccentColor` | The accent color of the trigger whose menu is open. |

Styling hooks:

- Selector: `[data-slot="menubar"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between menus.
- `data-disabled`: Present when the whole menubar is disabled.
- `data-open`: Present while one of its menus is open.
- rx.ui's own styles select it by `[data-orientation='vertical']`.

### rx.ui.menubar.root

A row of menus with one tab stop, which sizes their triggers.

- Renders: UI SDK's `Menubar` `[data-slot="menubar"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Menubar` `[data-slot="menubar"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between the menus: "horizontal" (left and right) or "vertical" (up and down). A vertical bar opens its menus to the side. |
| `loop` | `bool` | Whether the arrow keys wrap from the last menu to the first. Defaults to True. |
| `disabled` | `bool` | Stops every menu from opening. The triggers stay focusable with aria-disabled. |
| `modal` | `"pointer" \| bool` | The modal setting of every menu that sets none: "pointer" (the default) makes an outside press only close the menu, True also makes the rest of the page inert, False lets outside presses reach what they hit. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the bar and its triggers: "1" - "3". |
| `variant` | `"ghost" \| "soft" \| "surface"` | The look of the bar: "surface" (the default), "soft" or "ghost". |
| `color_scheme` | `AccentColor` | The accent color of the trigger whose menu is open. |

Styling hooks:

- Selector: `[data-slot="menubar"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between menus.
- `data-disabled`: Present when the whole menubar is disabled.
- `data-open`: Present while one of its menus is open.
- rx.ui's own styles select it by `[data-orientation='vertical']`.

### rx.ui.menubar.menu

A menu of the bar: no element, the root of its trigger and its content.

- Renders: no element: UI SDK's `Menu` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | Whether the menu is open. Pass it with on_open_change to control the menu. |
| `default_open` | `bool` | Whether the menu is open at first, when uncontrolled. |
| `loop` | `bool` | Whether the arrow keys wrap from the last item to the first. |
| `delay` | `int` | Milliseconds the pointer rests on a submenu trigger before its submenu opens. |
| `modal` | `"pointer" \| bool` | The modal setting of this menu, over the one of the bar. |
| `dismissible` | `bool` | Whether Escape, an outside press or focus leaving can close the menu. Pass False while it holds unsaved work, and ask in on_dismiss_attempt. |
| `pending_announcement` | `str` | What screen readers hear once an item has been pending for a second. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the menu opens or closes, with whether it is open. |
| `on_open_change_complete` | `bool` | Fired once the menu has finished opening or closing, after its animation. |
| `on_action` | `str` | Fired when a plain item of the menu or its submenus is chosen, with the value of the item. |
| `on_checked_change` | `bool`, `str` | Fired when a checkbox item of the menu or its submenus toggles, with whether it is checked and, to a handler that takes two, the value of the item. |
| `on_value_change` | `str`, `str` | Fired when a radio group of the menu or its submenus changes, with the value and, to a handler that takes two, the name of the group. |
| `on_dismiss_attempt` | `str` | Fired when dismissible refused a dismissal made on purpose, with its reason. |

### rx.ui.menubar.trigger

The button of the bar that opens its menu.

- Renders: UI SDK's `MenuTrigger` `[data-slot="menu-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuTrigger` `[data-slot="menu-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | Stops the trigger from opening its menu. In a menubar it stays focusable with aria-disabled. |
| `focusable_when_disabled` | `bool` | Keeps a disabled trigger in the tab order with aria-disabled instead of the native attribute. |
| `shortcut` | `str` | A keyboard shortcut that opens the menu from anywhere, like "mod+j". mod is Command on Apple platforms and Control elsewhere. |

Styling hooks:

- Selector: `[data-slot="menu-trigger"]`
- `data-closed`: Present on a trigger while the menu isn't open from it.
- `data-open`: Present on the trigger that opened the menu, while it's open.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-open]`, `:hover`, `:focus-visible`.

### rx.ui.menubar.content

The popup of a menu, which holds its items, beside its trigger.

- Renders: UI SDK's `MenuContent` `[data-slot="menu-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuContent` `[data-slot="menu-content"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2"]` | The size of the menu: "1" or "2". |
| `variant` | `"soft" \| "solid"` | How a highlighted item looks: "solid" (the default) or "soft". |
| `color_scheme` | `AccentColor` | The accent color of a highlighted item. |
| `high_contrast` | `bool` | Whether a highlighted item has higher contrast. |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | Which side of the trigger the menu opens on. Flips when there is no room. |
| `align` | `"center" \| "end" \| "start"` | How the menu lines up with its trigger along that side. Defaults to "start". |
| `side_offset` | `float \| int` | The gap between the trigger and the menu, in pixels. Defaults to 4. |
| `align_offset` | `float \| int` | The shift along the trigger, in pixels. |
| `collision_padding` | `float \| int` | The space to keep from the edges of the viewport, in pixels. Defaults to 10. |
| `arrow_padding` | `float \| int` | The space to keep between an arrow and the corners of the menu, in pixels. |
| `anchor` | `str` | A CSS selector of the element to place the menu against, instead of its trigger. |
| `final_focus` | `str` | Where the focus goes when the menu closes with the focus inside it: "trigger", "none" or a CSS selector. |
| `keep_mounted` | `bool` | Whether the menu stays in the page, hidden, while closed. |

Styling hooks:

- Selector: `[data-slot="menu-content"]`
- `data-closed`: Present while the menu is closed, including while it animates out.
- `data-presentation` (`popover`, `sheet`): How the menu presents this time it's open. Submenus present like their root.
- `data-nested`: Present on submenus.
- `data-open`: Present while the menu is open. A submenu trigger has it while its submenu is open.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while the menu animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the menu ended up, after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How the menu lines up with its trigger.
- `data-has-icons`: Present while any item inside holds an icon part, so items without one can line up.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`, `:popover-open`.

### rx.ui.menubar.item

An action of a menu, which runs when it is chosen.

- Renders: UI SDK's `MenuItem` `[data-slot="menu-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuItem` `[data-slot="menu-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | Handed to the menu's on_action when the item runs. |
| `label` | `str` | The text typeahead matches, when what the item shows is not plain text. |
| `disabled` | `bool` | Keeps the item focusable but stops it from running. |
| `destructive` | `bool` | Marks the item as dangerous, like Delete, with data-destructive. |
| `shortcut` | `str` | A keyboard shortcut like "mod+n", shown after the item's text as ⌘N or Ctrl+N and said in aria-keyshortcuts. |
| `close_on_select` | `bool` | Whether running the item closes the menu. Defaults to True. |
| `color_scheme` | `AccentColor` | The accent color of the item, such as red for a destructive one. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_select` | nothing | Fired when the item is chosen, by the pointer or the keyboard. |

Styling hooks:

- Selector: `[data-slot="menu-item"]`
- `data-disabled`: Present when the item can't be chosen.
- `data-highlighted`: Present on the item with keyboard focus or under the pointer.
- `data-has-icon`: Present on an item while it holds an icon part.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.menubar.checkbox_item

An item that checks and unchecks an option.

- Renders: UI SDK's `MenuCheckboxItem` `[data-slot="menu-checkbox-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuCheckboxItem` `[data-slot="menu-checkbox-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `label` | `str` | The text typeahead matches, when what the item shows is not plain text. |
| `disabled` | `bool` | Keeps the item focusable but stops it from being chosen. |
| `close_on_select` | `bool` | Whether choosing the item closes the menu. Defaults to False. |
| `color_scheme` | `AccentColor` | The accent color of the item. |
| `value` | `str` | Identifies the item in the menu's on_checked_change. One of its own is given where it has none. |
| `checked` | `bool` | Whether the item is checked. Pass it with on_checked_change to control it. |
| `default_checked` | `bool` | Whether the item is checked at first, when uncontrolled. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_checked_change` | `bool`, `ChangeDetails` | Fired when the item toggles, with whether it is checked. |

Styling hooks:

- Selector: `[data-slot="menu-checkbox-item"]`
- `data-checked`: Present on checked checkbox items, and on the radio item that's its group's value.
- `data-unchecked`: Present on items that aren't checked.
- `data-highlighted`: Present on the item with keyboard focus or under the pointer.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.menubar.radio_group

Radio items that share one value.

- Renders: UI SDK's `MenuRadioGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuRadioGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The selected value. Pass it with on_value_change to control the group. None selects nothing. |
| `default_value` | `str` | The value selected at first, when uncontrolled. |
| `name` | `str` | Identifies the group in the menu's on_value_change. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the selection changes, with the selected value. |

### rx.ui.menubar.radio_item

An item of a radio group: choosing it selects its value.

- Renders: UI SDK's `MenuRadioItem` `[data-slot="menu-radio-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuRadioItem` `[data-slot="menu-radio-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `label` | `str` | The text typeahead matches, when what the item shows is not plain text. |
| `disabled` | `bool` | Keeps the item focusable but stops it from being chosen. |
| `close_on_select` | `bool` | Whether choosing the item closes the menu. Defaults to False. |
| `color_scheme` | `AccentColor` | The accent color of the item. |
| `value` | `str` | Selected in the group when the item is chosen. |

Styling hooks:

- Selector: `[data-slot="menu-radio-item"]`
- `data-checked`: Present on checked checkbox items, and on the radio item that's its group's value.
- `data-unchecked`: Present on items that aren't checked.
- `data-highlighted`: Present on the item with keyboard focus or under the pointer.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.menubar.item_indicator

The check or dot of a checkbox or radio item, shown while it is checked.

- Renders: UI SDK's `MenuItemIndicator` `[data-slot="menu-item-indicator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuItemIndicator` `[data-slot="menu-item-indicator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `keep_mounted` | `bool` | Whether the indicator stays in the page while its item is unchecked. |

Styling hooks:

- Selector: `[data-slot="menu-item-indicator"]`
- `data-checked`: Present while its item is checked.
- `data-unchecked`: Present while its item isn't checked, with `keepMounted`.

### rx.ui.menubar.item_icon

An icon inside an item, which screen readers and typeahead skip.

- Renders: UI SDK's `MenuItemIcon` `[data-slot="menu-item-icon"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuItemIcon` `[data-slot="menu-item-icon"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `mirror` | `bool` | Flips the icon in right-to-left text, for icons that point a way. |

Styling hooks:

- Selector: `[data-slot="menu-item-icon"]`
- `data-mirror`: Present on an icon that flips in right-to-left text, with `mirror`.

### rx.ui.menubar.shortcut

The keys of a shortcut, like ⌘S, hidden from screen readers.

- Renders: UI SDK's `MenuShortcut`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuShortcut`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.menubar.group

A group of items, named by its label.

- Renders: UI SDK's `MenuGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.menubar.group_label

The heading of a group, which names it.

- Renders: UI SDK's `MenuGroupLabel`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuGroupLabel`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.menubar.separator

A line between items or groups.

- Renders: UI SDK's `MenuSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.menubar.sub

A submenu: no element, the root of its trigger and its content.

- Renders: no element: UI SDK's `MenuSub` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | Whether the submenu is open. Pass it with on_open_change to control it. |
| `default_open` | `bool` | Whether the submenu is open at first, when uncontrolled. |
| `loop` | `bool` | Whether the arrow keys wrap from the last item to the first. |
| `delay` | `int` | Milliseconds the pointer rests on the trigger before the submenu opens. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the submenu opens or closes, with whether it is open. |
| `on_open_change_complete` | `bool` | Fired once the submenu has finished opening or closing. |

### rx.ui.menubar.sub_trigger

The item that opens its submenu, with a chevron after its text.

- Renders: UI SDK's `MenuSubTrigger`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuSubTrigger`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | Keeps the item focusable but stops it from opening its submenu. |

Styling hooks:

- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.menubar.sub_content

The popup of a submenu, beside its trigger, in the look of its menu.

- Renders: UI SDK's `MenuSubContent`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuSubContent`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `side_offset` | `float \| int` | The gap between the trigger and the submenu, in pixels. |
| `align_offset` | `float \| int` | The shift along the trigger, in pixels. By default its first item lines up with the trigger. |
| `collision_padding` | `float \| int` | The space to keep from the edges of the viewport, in pixels. |
| `arrow_padding` | `float \| int` | The space to keep between an arrow and the corners of the submenu, in pixels. |
| `final_focus` | `str` | Where the focus goes when the submenu closes with the focus inside it: "trigger", "none" or a CSS selector. |
| `keep_mounted` | `bool` | Whether the submenu stays in the page, hidden, while closed. |

Styling hooks:

- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`, `:popover-open`.
