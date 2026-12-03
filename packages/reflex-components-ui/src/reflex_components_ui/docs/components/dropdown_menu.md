# rx.ui.dropdown_menu

The Dropdown Menu Root Component.

Same component: `rx.ui.menu`.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/dropdown_menu/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.dropdown_menu.root` | no element: UI SDK's `Menu` holds the state of its parts |   |
| `rx.ui.dropdown_menu.trigger` | UI SDK's `MenuTrigger` `[data-slot="menu-trigger"]` |   |
| `rx.ui.dropdown_menu.content` | UI SDK's `MenuContent` `[data-slot="menu-content"]` |   |
| `rx.ui.dropdown_menu.sub_trigger` | UI SDK's `MenuSubTrigger` |   |
| `rx.ui.dropdown_menu.sub` | no element: UI SDK's `MenuSub` holds the state of its parts |   |
| `rx.ui.dropdown_menu.sub_content` | UI SDK's `MenuSubContent` |   |
| `rx.ui.dropdown_menu.item` | UI SDK's `MenuItem` `[data-slot="menu-item"]` |   |
| `rx.ui.dropdown_menu.separator` | UI SDK's `MenuSeparator` |   |
| `rx.ui.dropdown_menu.label` | `<div>` |   |
| `rx.ui.dropdown_menu.group` | UI SDK's `MenuGroup` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.dropdown_menu.root`, `rx.ui.dropdown_menu.sub` | `bool`, `ChangeDetails` | Fired when the open state changes. |
| `on_close_auto_focus` | `rx.ui.dropdown_menu.content` | nothing | Fired when the dialog is closed. |
| `on_escape_key_down` | `rx.ui.dropdown_menu.content`, `rx.ui.dropdown_menu.sub_content` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | `rx.ui.dropdown_menu.content`, `rx.ui.dropdown_menu.sub_content` | nothing | Fired when the pointer is down outside the dialog. |
| `on_focus_outside` | `rx.ui.dropdown_menu.content`, `rx.ui.dropdown_menu.sub_content` | nothing | Fired when focus moves outside the dialog. |
| `on_interact_outside` | `rx.ui.dropdown_menu.content`, `rx.ui.dropdown_menu.sub_content` | nothing | Fired when the pointer interacts outside the dialog. |
| `on_select` | `rx.ui.dropdown_menu.item` | nothing | Fired when the item is selected. |

## API Reference

### rx.ui.dropdown_menu.root

The Dropdown Menu Root Component.

- Renders: no element: UI SDK's `Menu` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `default_open` | `bool` | The open state of the dropdown menu when it is initially rendered. Use when you do not need to control its open state. |
| `open` | `bool` | The controlled open state of the dropdown menu. Must be used in conjunction with onOpenChange. |
| `modal` | `bool` | The modality of the dropdown menu. When set to true, interaction with outside elements will be disabled and only menu content will be visible to screen readers. Defaults to True. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |

### rx.ui.dropdown_menu.trigger

The button that toggles the dropdown menu.

- Renders: UI SDK's `MenuTrigger` `[data-slot="menu-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuTrigger` `[data-slot="menu-trigger"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="menu-trigger"]`
- `data-closed`: Present on a trigger while the menu isn't open from it.
- `data-open`: Present on the trigger that opened the menu, while it's open.

### rx.ui.dropdown_menu.content

The menu that pops out when the dropdown menu is open.

- Renders: UI SDK's `MenuContent` `[data-slot="menu-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuContent` `[data-slot="menu-content"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2"]` | The size of the menu: "1" - "2" |
| `variant` | `"soft" \| "solid"` | The variant of the menu: "solid" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for the menu |
| `high_contrast` | `bool` | Renders the menu in higher contrast |
| `loop` | `bool` | When True, keyboard navigation will loop from last item to first, and vice versa. Defaults to False. |
| `force_mount` | `bool` | Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries. |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | The preferred side of the trigger to render against when open. Will be reversed when collisions occur and `avoid_collisions` is enabled. Defaults to "bottom". |
| `side_offset` | `float \| int` | The distance in pixels from the trigger. Defaults to 0. |
| `align` | `"center" \| "end" \| "start"` | The preferred alignment against the trigger. May change when collisions occur. Defaults to "center". |
| `align_offset` | `float \| int` | An offset in pixels from the "start" or "end" alignment options. |
| `avoid_collisions` | `bool` | When true, overrides the side and align preferences to prevent collisions with boundary edges. Defaults to True. |
| `collision_padding` | `dict[str, float \| int] \| float \| int` | The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { "top": 20, "left": 20 }. Defaults to 0. |
| `sticky` | `"always" \| "partial"` | The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial". |
| `hide_when_detached` | `bool` | Whether to hide the content when the trigger becomes fully occluded. Defaults to False. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_close_auto_focus` | nothing | Fired when the dialog is closed. |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when the pointer is down outside the dialog. |
| `on_focus_outside` | nothing | Fired when focus moves outside the dialog. |
| `on_interact_outside` | nothing | Fired when the pointer interacts outside the dialog. |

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

### rx.ui.dropdown_menu.sub_trigger

An item that opens a submenu.

- Renders: UI SDK's `MenuSubTrigger`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuSubTrigger`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | When true, prevents the user from interacting with the item. |
| `text_value` | `str` | Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside. |

Styling hooks:

- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.dropdown_menu.sub

Contains all the parts of a submenu.

- Renders: no element: UI SDK's `MenuSub` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | The controlled open state of the submenu. Must be used in conjunction with `on_open_change`. |
| `default_open` | `bool` | The open state of the submenu when it is initially rendered. Use when you do not need to control its open state. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |

### rx.ui.dropdown_menu.sub_content

The component that pops out when a submenu is open. Must be rendered inside DropdownMenuSub.

- Renders: UI SDK's `MenuSubContent`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuSubContent`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `loop` | `bool` | When True, keyboard navigation will loop from last item to first, and vice versa. Defaults to False. |
| `force_mount` | `bool` | Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries. |
| `side_offset` | `float \| int` | The distance in pixels from the trigger. Defaults to 0. |
| `align_offset` | `float \| int` | An offset in pixels from the "start" or "end" alignment options. |
| `avoid_collisions` | `bool` | When true, overrides the side and align preferences to prevent collisions with boundary edges. Defaults to True. |
| `collision_padding` | `dict[str, float \| int] \| float \| int` | The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { "top": 20, "left": 20 }. Defaults to 0. |
| `sticky` | `"always" \| "partial"` | The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial". |
| `hide_when_detached` | `bool` | Whether to hide the content when the trigger becomes fully occluded. Defaults to False. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when the pointer is down outside the dialog. |
| `on_focus_outside` | nothing | Fired when focus moves outside the dialog. |
| `on_interact_outside` | nothing | Fired when the pointer interacts outside the dialog. |

Styling hooks:

- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`, `:popover-open`.

### rx.ui.dropdown_menu.item

The Dropdown Menu Item Component.

- Renders: UI SDK's `MenuItem` `[data-slot="menu-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuItem` `[data-slot="menu-item"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | Override theme color for Dropdown Menu Item |
| `shortcut` | `str` | Shortcut to render a menu item as a link |
| `disabled` | `bool` | When true, prevents the user from interacting with the item. |
| `text_value` | `str` | Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_select` | nothing | Fired when the item is selected. |

Styling hooks:

- Selector: `[data-slot="menu-item"]`
- `data-disabled`: Present when the item can't be chosen.
- `data-highlighted`: Present on the item with keyboard focus or under the pointer.
- `data-has-icon`: Present on an item while it holds an icon part.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.dropdown_menu.separator

Dropdown Menu Separator Component. Used to visually separate items in the dropdown menu.

- Renders: UI SDK's `MenuSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.dropdown_menu.label

A label in a dropdown menu, which cannot be chosen.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.dropdown_menu.group

A group of items in a dropdown menu.

- Renders: UI SDK's `MenuGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuGroup`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
