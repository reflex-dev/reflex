# rx.ui.context_menu

Menu representing a set of actions, displayed at the origin of a pointer right-click or long-press.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/context_menu/ui/

## Example

```python
rx.ui.context_menu.root(
    rx.ui.context_menu.trigger(
        rx.ui.center(
            rx.ui.text("Right click here"),
            style={
                "height": "120px",
                "border": f"1px dashed {rx.ui.tokens.gray[7]}",
                "border_radius": rx.ui.tokens.radius[3],
            },
        ),
    ),
    rx.ui.context_menu.content(
        rx.ui.context_menu.item("Edit", shortcut="⌘ E"),
        rx.ui.context_menu.item("Duplicate", shortcut="⌘ D"),
        rx.ui.context_menu.separator(),
        rx.ui.context_menu.sub(
            rx.ui.context_menu.sub_trigger("More"),
            rx.ui.context_menu.sub_content(
                rx.ui.context_menu.item("Move to project…"),
                rx.ui.context_menu.item("Move to folder…"),
            ),
        ),
        rx.ui.context_menu.separator(),
        rx.ui.context_menu.item("Delete", shortcut="⌘ ⌫", color_scheme="red"),
    ),
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.context_menu.root` | no element: UI SDK's `Menu` holds the state of its parts |   |
| `rx.ui.context_menu.trigger` | UI SDK's `MenuContextTrigger` `[data-slot="menu-context-trigger"]` |   |
| `rx.ui.context_menu.content` | UI SDK's `MenuContent` `[data-slot="menu-content"]` |   |
| `rx.ui.context_menu.sub` | no element: UI SDK's `MenuSub` holds the state of its parts |   |
| `rx.ui.context_menu.sub_trigger` | UI SDK's `MenuSubTrigger` |   |
| `rx.ui.context_menu.sub_content` | UI SDK's `MenuSubContent` |   |
| `rx.ui.context_menu.item` | UI SDK's `MenuItem` `[data-slot="menu-item"]` |   |
| `rx.ui.context_menu.separator` | UI SDK's `MenuSeparator` |   |
| `rx.ui.context_menu.checkbox` | UI SDK's `MenuCheckboxItem` `[data-slot="menu-checkbox-item"]` |   |
| `rx.ui.context_menu.label` | `<div>` |   |
| `rx.ui.context_menu.group` | UI SDK's `MenuGroup` |   |
| `rx.ui.context_menu.radio_group` | UI SDK's `MenuGroup` |   |
| `rx.ui.context_menu.radio` | `<div>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.context_menu.root`, `rx.ui.context_menu.sub` | `bool` | Fired when the open state changes. |
| `on_close_auto_focus` | `rx.ui.context_menu.content` | nothing | Fired when focus moves back after closing. |
| `on_escape_key_down` | `rx.ui.context_menu.content`, `rx.ui.context_menu.sub_content` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | `rx.ui.context_menu.content`, `rx.ui.context_menu.sub_content` | nothing | Fired when a pointer down event happens outside the context menu. |
| `on_focus_outside` | `rx.ui.context_menu.content`, `rx.ui.context_menu.sub_content` | nothing | Fired when focus moves outside the context menu. |
| `on_interact_outside` | `rx.ui.context_menu.content` | nothing | Fired when the pointer interacts outside the context menu. |
| `on_interact_outside` | `rx.ui.context_menu.sub_content` | nothing | Fired when interacting outside the context menu. |
| `on_select` | `rx.ui.context_menu.item` | nothing | Fired when the item is selected. |
| `on_change` | `rx.ui.context_menu.checkbox` | `bool` | Fired when the checkbox is checked or unchecked. |
| `on_change` | `rx.ui.context_menu.radio_group`, `rx.ui.context_menu.radio` | `str` | Fired when the value of the radio group changes. |
| `on_select` | `rx.ui.context_menu.radio` | nothing | Event handler called when the user selects an item (via mouse or keyboard). Calling event.preventDefault in this handler will prevent the context menu from closing when selecting that item. |

## API Reference

### rx.ui.context_menu.root

Menu representing a set of actions, displayed at the origin of a pointer right-click or long-press.

- Renders: no element: UI SDK's `Menu` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `modal` | `bool` | The modality of the context menu. When set to true, interaction with outside elements will be disabled and only menu content will be visible to screen readers. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool` | Fired when the open state changes. |

### rx.ui.context_menu.trigger

Wraps the element that will open the context menu: it is rendered as it.

- Renders: UI SDK's `MenuContextTrigger` `[data-slot="menu-context-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuContextTrigger` `[data-slot="menu-context-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | Whether the trigger is disabled |

Styling hooks:

- Selector: `[data-slot="menu-context-trigger"]`
- `data-closed`: Present on an area while the menu isn't open from it.
- `data-disabled`: Present when the area is disabled.
- `data-open`: Present on the area that opened the menu, while it's open.

### rx.ui.context_menu.content

The component that pops out when the context menu is open.

- Renders: UI SDK's `MenuContent` `[data-slot="menu-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuContent` `[data-slot="menu-content"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2"]` | Dropdown Menu Content size "1" - "2" |
| `variant` | `"solid" \| "soft"` | Variant of Dropdown Menu Content: "solid" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for Dropdown Menu Content |
| `high_contrast` | `bool` | Renders the Dropdown Menu Content in higher contrast |
| `loop` | `bool` | When True, keyboard navigation will loop from last item to first, and vice versa. Defaults to False. |
| `force_mount` | `bool` | Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries. |
| `side` | `"top" \| "right" \| "bottom" \| "left"` | The preferred side of the trigger to render against when open. Will be reversed when collisions occur and `avoid_collisions` is enabled. |
| `side_offset` | `float \| int` | The distance in pixels from the trigger. Defaults to 0. |
| `align` | `"start" \| "center" \| "end"` | The preferred alignment against the trigger. May change when collisions occur. Defaults to "center". |
| `align_offset` | `float \| int` | An offset in pixels from the "start" or "end" alignment options. |
| `avoid_collisions` | `bool` | When true, overrides the side and align preferences to prevent collisions with boundary edges. Defaults to True. |
| `collision_padding` | `float \| int \| dict[str, float \| int]` | The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { "top": 20, "left": 20 }. Defaults to 0. |
| `sticky` | `"partial" \| "always"` | The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial". |
| `hide_when_detached` | `bool` | Whether to hide the content when the trigger becomes fully occluded. Defaults to False. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_close_auto_focus` | nothing | Fired when focus moves back after closing. |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when a pointer down event happens outside the context menu. |
| `on_focus_outside` | nothing | Fired when focus moves outside the context menu. |
| `on_interact_outside` | nothing | Fired when the pointer interacts outside the context menu. |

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

### rx.ui.context_menu.sub

Contains all the parts of a submenu.

- Renders: no element: UI SDK's `MenuSub` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | The controlled open state of the submenu. Must be used in conjunction with `on_open_change`. |
| `default_open` | `bool` | The open state of the submenu when it is initially rendered. Use when you do not need to control its open state. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool` | Fired when the open state changes. |

### rx.ui.context_menu.sub_trigger

An item that opens a submenu.

- Renders: UI SDK's `MenuSubTrigger`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuSubTrigger`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | Whether the trigger is disabled |
| `text_value` | `str` | Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside. |

Styling hooks:

- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.context_menu.sub_content

The component that pops out when a submenu is open.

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
| `collision_padding` | `float \| int \| dict[str, float \| int]` | The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { "top": 20, "left": 20 }. Defaults to 0. |
| `sticky` | `"partial" \| "always"` | The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial". |
| `hide_when_detached` | `bool` | Whether to hide the content when the trigger becomes fully occluded. Defaults to False. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when a pointer down event happens outside the context menu. |
| `on_focus_outside` | nothing | Fired when focus moves outside the context menu. |
| `on_interact_outside` | nothing | Fired when interacting outside the context menu. |

Styling hooks:

- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`, `:popover-open`.

### rx.ui.context_menu.item

The component that contains the context menu items.

- Renders: UI SDK's `MenuItem` `[data-slot="menu-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuItem` `[data-slot="menu-item"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `shortcut` | `str` | Shortcut to render a menu item as a link |
| `disabled` | `bool` | When true, prevents the user from interacting with the item. |
| `text_value` | `str` | Optional text used for typeahead purposes. By default the typeahead behavior will use the content of the item. Use this when the content is complex, or you have non-textual content inside. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_select` | nothing | Fired when the item is selected. |

Styling hooks:

- Selector: `[data-slot="menu-item"]`
- `data-disabled`: Present when the item can't be chosen.
- `data-highlighted`: Present on the item with keyboard focus or under the pointer.
- `data-has-icon`: Present on an item while it holds an icon part.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.context_menu.separator

Separates items in a context menu.

- Renders: UI SDK's `MenuSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.context_menu.checkbox

The component that contains the checkbox.

- Renders: UI SDK's `MenuCheckboxItem` `[data-slot="menu-checkbox-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuCheckboxItem` `[data-slot="menu-checkbox-item"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | Checkbox size "1" - "3" |
| `variant` | `"classic" \| "surface" \| "soft"` | Variant of checkbox: "classic" \| "surface" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for checkbox |
| `high_contrast` | `bool` | Whether to render the checkbox with higher contrast color against background |
| `default_checked` | `bool` | Whether the checkbox is checked by default |
| `checked` | `bool` | Whether the checkbox is checked |
| `disabled` | `bool` | Whether the checkbox is disabled |
| `required` | `bool` | Whether the checkbox is required |
| `name` | `str` | The name of the checkbox control when submitting the form. |
| `value` | `str` | The value of the checkbox control when submitting the form. |
| `shortcut` | `str` | Text to render as shortcut. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `bool` | Fired when the checkbox is checked or unchecked. |

Styling hooks:

- Selector: `[data-slot="menu-checkbox-item"]`
- `data-checked`: Present on checked checkbox items, and on the radio item that's its group's value.
- `data-unchecked`: Present on items that aren't checked.
- `data-highlighted`: Present on the item with keyboard focus or under the pointer.
- rx.ui's own styles select it by `[aria-disabled='true']`, `[data-highlighted]`, `[data-open]`, `[aria-checked='true']`.

### rx.ui.context_menu.label

The component that contains the label.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.context_menu.group

The component that contains the group.

- Renders: UI SDK's `MenuGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuGroup`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.context_menu.radio_group

The component that contains context menu radio items.

- Renders: UI SDK's `MenuGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `MenuGroup`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the selected item in the group. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `str` | Fired when the value of the radio group changes. |

### rx.ui.context_menu.radio

The component that contains context menu radio items.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `items` | `Sequence[str]` | The items of the radio group. |
| `direction` | `"row" \| "column" \| "row-reverse" \| "column-reverse"` | The direction of the radio group. |
| `spacing` | `"0" \| "1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"` | The gap between the items of the radio group. |
| `size` | `"1" \| "2" \| "3"` | The size of the radio group. |
| `variant` | `"classic" \| "surface" \| "soft"` | The variant of the radio group |
| `color_scheme` | `AccentColor` | Override theme color for Dropdown Menu Content |
| `high_contrast` | `bool` | Whether to render the radio group with higher contrast color against background |
| `value` | `str` | The unique value of the item. |
| `default_value` | `str` | The initial value of checked radio item. Should be used in conjunction with on_change. |
| `disabled` | `bool` | When true, prevents the user from interacting with the item. |
| `name` | `str` | The name of the group. Submitted with its owning form as part of a name/value pair. |
| `required` | `bool` | Whether the radio group is required |
| `text_value` | `str` | Optional text used for typeahead purposes. By default the typeahead behavior will use the .textContent of the item. Use this when the content is complex, or you have non-textual content inside. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_select` | nothing | Event handler called when the user selects an item (via mouse or keyboard). Calling event.preventDefault in this handler will prevent the context menu from closing when selecting that item. |
| `on_change` | `str` | Fired when the value of the radio group changes. |
