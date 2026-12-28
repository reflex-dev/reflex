# rx.ui.tabs

Set of content sections to be displayed one at a time.

Human docs, with live demos: https://reflex.dev/docs/library/disclosure/tabs/ui/

## Example

```python
rx.ui.tabs.root(
    rx.ui.tabs.list(
        rx.ui.tabs.trigger("Account", value="account"),
        rx.ui.tabs.trigger("Documents", value="documents"),
        rx.ui.tabs.trigger("Settings", value="settings"),
    ),
    rx.ui.tabs.content(
        rx.ui.text("Make changes to your account."),
        value="account",
        style={"padding_top": "12px"},
    ),
    rx.ui.tabs.content(
        rx.ui.text("Access and update your documents."),
        value="documents",
        style={"padding_top": "12px"},
    ),
    rx.ui.tabs.content(
        rx.ui.text("Edit your profile or update contact information."),
        value="settings",
        style={"padding_top": "12px"},
    ),
    default_value="account",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.tabs` | UI SDK's `Tabs` `[data-slot="tabs"]` |   |
| `rx.ui.tabs.root` | UI SDK's `Tabs` `[data-slot="tabs"]` |   |
| `rx.ui.tabs.list` | UI SDK's `TabsList` `[data-slot="tabs-list"]` |   |
| `rx.ui.tabs.trigger` | UI SDK's `TabsTab` `[data-slot="tabs-tab"]` | `rx.ui.tabs.list` |
| `rx.ui.tabs.content` | UI SDK's `TabsPanel` `[data-slot="tabs-panel"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.tabs`, `rx.ui.tabs.root` | `str`, `ChangeDetails` | Fired when the value of the tabs changes. |

## API Reference

### rx.ui.tabs

Set of content sections to be displayed one at a time.

- Renders: UI SDK's `Tabs` `[data-slot="tabs"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Tabs` `[data-slot="tabs"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `default_value` | `str` | The value of the tab that should be active when initially rendered. Use when you do not need to control the state of the tabs. |
| `value` | `str` | The controlled value of the tab that should be active. Use when you need to control the state of the tabs. |
| `orientation` | `"horizontal" \| "vertical"` | The orientation of the tabs. |
| `activation_mode` | `"automatic" \| "manual"` | The mode of activation for the tabs. "automatic" will activate the tab when focused. "manual" will activate the tab when clicked. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `str`, `ChangeDetails` | Fired when the value of the tabs changes. |

Styling hooks:

- Selector: `[data-slot="tabs"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between tabs.
- `data-activation-direction` (`none`, `left`, `right`, `up`, `down`): Which way the last selection moved on screen. Use it to slide panels in from the right side.

### rx.ui.tabs.root

Set of content sections to be displayed one at a time.

- Renders: UI SDK's `Tabs` `[data-slot="tabs"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Tabs` `[data-slot="tabs"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `default_value` | `str` | The value of the tab that should be active when initially rendered. Use when you do not need to control the state of the tabs. |
| `value` | `str` | The controlled value of the tab that should be active. Use when you need to control the state of the tabs. |
| `orientation` | `"horizontal" \| "vertical"` | The orientation of the tabs. |
| `activation_mode` | `"automatic" \| "manual"` | The mode of activation for the tabs. "automatic" will activate the tab when focused. "manual" will activate the tab when clicked. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `str`, `ChangeDetails` | Fired when the value of the tabs changes. |

Styling hooks:

- Selector: `[data-slot="tabs"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between tabs.
- `data-activation-direction` (`none`, `left`, `right`, `up`, `down`): Which way the last selection moved on screen. Use it to slide panels in from the right side.

### rx.ui.tabs.list

Contains the triggers that sit alongside the active content.

- Renders: UI SDK's `TabsList` `[data-slot="tabs-list"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TabsList` `[data-slot="tabs-list"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2"]` | Tabs size "1" - "2" |
| `loop` | `bool` | When true, the tabs will loop when reaching the end. |

Styling hooks:

- Selector: `[data-slot="tabs-list"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between tabs.
- `data-activation-direction` (`none`, `left`, `right`, `up`, `down`): Which way the last selection moved on screen. Use it to slide panels in from the right side.
- `data-has-icons`: Present while any tab inside holds an icon part, so items without one can line up.

### rx.ui.tabs.trigger

The button that activates its associated content.

- Renders: UI SDK's `TabsTab` `[data-slot="tabs-tab"]`.
- Goes inside: `rx.ui.tabs.list`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TabsTab` `[data-slot="tabs-tab"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the tab. Must be unique for each tab. |
| `disabled` | `bool` | Whether the tab is disabled |
| `color_scheme` | `AccentColor` | The color of the line under the tab when active. |

Styling hooks:

- Selector: `[data-slot="tabs-tab"]`
- `data-selected`: Present on the selected tab and its panel.
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between tabs.
- `data-activation-direction` (`none`, `left`, `right`, `up`, `down`): Which way the last selection moved on screen. Use it to slide panels in from the right side.
- `data-disabled`: Present when the tab can't be selected.
- `data-has-icon`: Present on a tab while it holds an icon part.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `[aria-selected='true']`, `:focus-visible`.

### rx.ui.tabs.content

Contains the content associated with each trigger.

- Renders: UI SDK's `TabsPanel` `[data-slot="tabs-panel"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TabsPanel` `[data-slot="tabs-panel"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the tab. Must be unique for each tab. |
| `force_mount` | `bool` | Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries. |

Styling hooks:

- Selector: `[data-slot="tabs-panel"]`
- `data-selected`: Present on the selected tab and its panel.
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between tabs.
- `data-activation-direction` (`none`, `left`, `right`, `up`, `down`): Which way the last selection moved on screen. Use it to slide panels in from the right side.
- `data-starting-style`: Present for a panel's first frame. Style the state you animate from.
- `data-ending-style`: Present while the previous panel animates out. Style the state you animate to.
- rx.ui's own styles select it by `:focus-visible`.
