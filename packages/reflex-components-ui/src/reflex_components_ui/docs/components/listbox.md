# rx.ui.listbox

An always-visible list to choose one option from, or several with ``multiple``.

Human docs, with live demos: https://reflex.dev/docs/library/forms/listbox/ui/

## Example

```python
class UIListboxState(rx.State):
    topics: list[str] = ["mentions"]

    @rx.event
    def set_topics(self, value: list[str]):
        self.topics = value


def ui_listbox_example():
    return rx.ui.flex(
        rx.ui.listbox(
            [
                {"value": "comments", "label": "Comments"},
                {"value": "mentions", "label": "Mentions"},
                {"value": "reactions", "label": "Reactions"},
                {"value": "sign-ins", "label": "New sign-ins"},
            ],
            multiple=True,
            aria_label="Email me about",
            value=UIListboxState.topics,
            on_value_change=UIListboxState.set_topics,
        ),
        rx.ui.text("Selected: ", UIListboxState.topics.join(", ")),
        direction="column",
        spacing="3",
        max_width="260px",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.listbox` | UI SDK's `Listbox` `[data-slot="listbox"]` |   |
| `rx.ui.listbox.root` | UI SDK's `Listbox` `[data-slot="listbox"]` |   |
| `rx.ui.listbox.item` | UI SDK's `ListboxItem` `[data-slot="listbox-item"]` |   |
| `rx.ui.listbox.item_indicator` | UI SDK's `ListboxItemIndicator` `[data-slot="listbox-item-indicator"]` |   |
| `rx.ui.listbox.item_icon` | UI SDK's `ListboxItemIcon` `[data-slot="listbox-item-icon"]` |   |
| `rx.ui.listbox.group` | UI SDK's `ListboxGroup` |   |
| `rx.ui.listbox.group_label` | UI SDK's `ListboxGroupLabel` |   |
| `rx.ui.listbox.separator` | UI SDK's `ListboxSeparator` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.listbox`, `rx.ui.listbox.root` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the value changes: the new value (a string, a list with `multiple`, or `None`), then why, such as `"item-press"` or `"list-navigation"`. |
| `on_highlight` | `rx.ui.listbox`, `rx.ui.listbox.root` | `str`, `int` | Fired when the focus moves to another option: its value, then its row. |

## API Reference

### rx.ui.listbox

A listbox of the options given, in one call.

- Renders: UI SDK's `Listbox` `[data-slot="listbox"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Listbox` `[data-slot="listbox"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the options: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"classic" \| "ghost" \| "soft" \| "surface"` | The look of the list: `"surface"` (the default) and `"classic"` boxed as a text field, `"soft"` tinted, or `"ghost"` with no box. |
| `color_scheme` | `AccentColor` | The accent color of the focused and the selected options. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the list. |
| `high_contrast` | `bool` | Whether the focused option is marked in the highest contrast. |
| `value` | `Sequence[str] \| str` | The selected value, or the list of values with `multiple`. Pass it with `on_value_change` to control the listbox; `None` selects nothing. |
| `default_value` | `Sequence[str] \| str` | The value selected at first, when the listbox is not controlled. A form reset returns to it. |
| `multiple` | `bool` | Whether several options can be selected. The value is then a list, Shift selects ranges, and Ctrl or ⌘ with A selects every option. |
| `activation` | `"automatic" \| "manual"` | Whether the selection follows the focus. `"automatic"`: the arrow keys, Home, End and typing select the option they move to. `"manual"`: the keys only move the focus, and Space, Enter or a press selects. |
| `deselectable` | `bool` | Whether pressing the selected option of a single listbox unselects it. |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between the options: Up and Down for `"vertical"` (the default), Left and Right for `"horizontal"`, which lays them in a row. |
| `loop` | `bool` | Whether the arrow keys wrap from the last option to the first. |
| `virtual_focus` | `bool` | Whether the focus stays on the list itself, which points at the highlighted option, instead of moving onto the options. |
| `keep_in_view` | `bool` | Whether the list scrolls the option the keys move to into view, and the selected one when it first shows. |
| `items` | `Sequence[Mapping[str, Any] \| str]` | The options as data: strings, or dicts of a `value`, a `label` and maybe `disabled`. The listbox renders them, unstyled, when it has no children, and typing finds options a long list has not rendered. |
| `disabled` | `bool` | Whether the listbox is disabled: its options cannot be focused or chosen, and its value is not submitted. |
| `read_only` | `bool` | Whether the listbox keeps its value and stays focusable, but refuses changes. |
| `required` | `bool` | Whether a form cannot be submitted until a value is selected. |
| `name` | `str` | The name the value submits under in a form. Without it, the listbox submits nothing. |
| `form` | `str` | The id of the form the listbox belongs to, when it is not inside it. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the value changes: the new value (a string, a list with `multiple`, or `None`), then why, such as `"item-press"` or `"list-navigation"`. |
| `on_highlight` | `str`, `int` | Fired when the focus moves to another option: its value, then its row. |

Styling hooks:

- Selector: `[data-slot="listbox"]`
- `data-orientation` (`vertical`, `horizontal`): Which arrow keys move between items.
- `data-disabled`: Present when the listbox is disabled, by its own prop, a Field or a `<fieldset>`.
- `data-readonly`: Present when the listbox is read-only.
- `data-required`: Present when the listbox is required.
- `data-has-icons`: Present while any item inside holds an icon part, so items without one can line up.
- rx.ui's own styles select it by `:focus-within`.

### rx.ui.listbox.root

An always-visible list to choose one option from, or several with ``multiple``.

- Renders: UI SDK's `Listbox` `[data-slot="listbox"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Listbox` `[data-slot="listbox"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the options: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"classic" \| "ghost" \| "soft" \| "surface"` | The look of the list: `"surface"` (the default) and `"classic"` boxed as a text field, `"soft"` tinted, or `"ghost"` with no box. |
| `color_scheme` | `AccentColor` | The accent color of the focused and the selected options. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the list. |
| `high_contrast` | `bool` | Whether the focused option is marked in the highest contrast. |
| `value` | `Sequence[str] \| str` | The selected value, or the list of values with `multiple`. Pass it with `on_value_change` to control the listbox; `None` selects nothing. |
| `default_value` | `Sequence[str] \| str` | The value selected at first, when the listbox is not controlled. A form reset returns to it. |
| `multiple` | `bool` | Whether several options can be selected. The value is then a list, Shift selects ranges, and Ctrl or ⌘ with A selects every option. |
| `activation` | `"automatic" \| "manual"` | Whether the selection follows the focus. `"automatic"`: the arrow keys, Home, End and typing select the option they move to. `"manual"`: the keys only move the focus, and Space, Enter or a press selects. |
| `deselectable` | `bool` | Whether pressing the selected option of a single listbox unselects it. |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between the options: Up and Down for `"vertical"` (the default), Left and Right for `"horizontal"`, which lays them in a row. |
| `loop` | `bool` | Whether the arrow keys wrap from the last option to the first. |
| `virtual_focus` | `bool` | Whether the focus stays on the list itself, which points at the highlighted option, instead of moving onto the options. |
| `keep_in_view` | `bool` | Whether the list scrolls the option the keys move to into view, and the selected one when it first shows. |
| `items` | `Sequence[Mapping[str, Any] \| str]` | The options as data: strings, or dicts of a `value`, a `label` and maybe `disabled`. The listbox renders them, unstyled, when it has no children, and typing finds options a long list has not rendered. |
| `disabled` | `bool` | Whether the listbox is disabled: its options cannot be focused or chosen, and its value is not submitted. |
| `read_only` | `bool` | Whether the listbox keeps its value and stays focusable, but refuses changes. |
| `required` | `bool` | Whether a form cannot be submitted until a value is selected. |
| `name` | `str` | The name the value submits under in a form. Without it, the listbox submits nothing. |
| `form` | `str` | The id of the form the listbox belongs to, when it is not inside it. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the value changes: the new value (a string, a list with `multiple`, or `None`), then why, such as `"item-press"` or `"list-navigation"`. |
| `on_highlight` | `str`, `int` | Fired when the focus moves to another option: its value, then its row. |

Styling hooks:

- Selector: `[data-slot="listbox"]`
- `data-orientation` (`vertical`, `horizontal`): Which arrow keys move between items.
- `data-disabled`: Present when the listbox is disabled, by its own prop, a Field or a `<fieldset>`.
- `data-readonly`: Present when the listbox is read-only.
- `data-required`: Present when the listbox is required.
- `data-has-icons`: Present while any item inside holds an icon part, so items without one can line up.
- rx.ui's own styles select it by `:focus-within`.

### rx.ui.listbox.item

An option. Pressing it selects it, or toggles it with ``multiple``.

- Renders: UI SDK's `ListboxItem` `[data-slot="listbox-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ListboxItem` `[data-slot="listbox-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the item, unique in the list. |
| `label` | `str` | The text of the item when its content is not plain text: what typing and the search match, and what a field shows once the item is chosen. |
| `disabled` | `bool` | Whether the item cannot be chosen: the keys and the pointer pass over it. |
| `index` | `int` | The place of the item among all those that show, for a long list that renders only some. |

Styling hooks:

- Selector: `[data-slot="listbox-item"]`
- `data-selected`: Present on selected items, and on the check inside them.
- `data-disabled`: Present when the item can't be chosen. It can still be focused.
- `data-highlighted`: Present on the item that has focus.
- `data-has-icon`: Present on an item while it holds an icon part.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `[data-highlighted]`.

### rx.ui.listbox.item_indicator

The check of a selected option. Without children, the check of Radix Themes.

- Renders: UI SDK's `ListboxItemIndicator` `[data-slot="listbox-item-indicator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ListboxItemIndicator` `[data-slot="listbox-item-indicator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `keep_mounted` | `bool` | Whether the check stays in the page while its item is not selected. |

Styling hooks:

- Selector: `[data-slot="listbox-item-indicator"]`
- `data-selected`: Present on selected items, and on the check inside them.
- rx.ui's own styles select it by `[aria-checked]`, `[aria-checked='true']`, `[aria-checked='mixed']`.

### rx.ui.listbox.item_icon

An icon at the start of an option, which typing skips.

- Renders: UI SDK's `ListboxItemIcon` `[data-slot="listbox-item-icon"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ListboxItemIcon` `[data-slot="listbox-item-icon"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `mirror` | `bool` | Whether the icon flips in right-to-left text, for an icon that points a way. |

Styling hooks:

- Selector: `[data-slot="listbox-item-icon"]`
- `data-mirror`: Present on an icon that flips in right-to-left text, with `mirror`.
- rx.ui's own styles select it by `[data-highlighted]`, `[data-mirror]`.

### rx.ui.listbox.group

A group of options, named by its label.

- Renders: UI SDK's `ListboxGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ListboxGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.listbox.group_label

The heading of a group, which names it.

- Renders: UI SDK's `ListboxGroupLabel`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ListboxGroupLabel`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.listbox.separator

A line between options or groups.

- Renders: UI SDK's `ListboxSeparator`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ListboxSeparator`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
