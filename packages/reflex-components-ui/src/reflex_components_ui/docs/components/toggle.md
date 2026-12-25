# rx.ui.toggle

A button that stays pressed until it is pressed again.

Human docs, with live demos: https://reflex.dev/docs/library/forms/toggle/ui/

## Example

```python
rx.ui.toggle("Pin", default_pressed=True)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.toggle` | UI SDK's `Toggle` `[data-slot="toggle"]` |   |
| `rx.ui.toggle.root` | UI SDK's `Toggle` `[data-slot="toggle"]` |   |
| `rx.ui.toggle.icon` | UI SDK's `ToggleIcon` `[data-slot="toggle-icon"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_pressed_change` | `rx.ui.toggle`, `rx.ui.toggle.root` | `bool`, `ChangeDetails` | Fired when a press presses or unpresses the toggle, with whether it is now pressed. In a group, before the group's `on_value_change`. |

## API Reference

### rx.ui.toggle

A button that stays pressed until it is pressed again.

- Renders: UI SDK's `Toggle` `[data-slot="toggle"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Toggle` `[data-slot="toggle"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the toggle: "1" \| "2" \| "3". In a group, the group's. |
| `variant` | `"ghost" \| "outline" \| "soft" \| "surface"` | The look of the toggle: "soft" \| "surface" \| "outline" \| "ghost". Gray at rest and in the accent color while pressed. In a group, the group's. |
| `color_scheme` | `AccentColor` | The accent color of the toggle while it is pressed. |
| `high_contrast` | `bool` | Whether a pressed toggle has text of a higher contrast. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the toggle: "none" \| "small" \| "medium" \| "large" \| "full". |
| `pressed` | `bool` | Whether the toggle is pressed, to control it with `on_pressed_change`. In a group, the group's value decides. |
| `default_pressed` | `bool` | Whether the toggle is pressed at first, when it is not controlled. |
| `value` | `str` | What names the toggle in a group, whose value lists the pressed ones. |
| `disabled` | `bool` | Stops presses. Alone, the toggle is natively disabled; in a group it stays focusable with `aria-disabled`, so the arrow keys reach it. |
| `focusable_when_disabled` | `bool` | Keeps a disabled toggle in the tab order with `aria-disabled`, so it can say why it is disabled. Toggles in a group always are. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_pressed_change` | `bool`, `ChangeDetails` | Fired when a press presses or unpresses the toggle, with whether it is now pressed. In a group, before the group's `on_value_change`. |

Styling hooks:

- Selector: `[data-slot="toggle"]`
- `data-pressed`: Present while pressed.
- `data-disabled`: Present when disabled, by its own prop or its group.
- `data-orientation` (`horizontal`, `vertical`): Inside a group, the group's orientation.
- `data-has-icon`: Present while the toggle holds an icon part.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `[data-pressed]`, `:focus-visible`.

### rx.ui.toggle.root

A button that stays pressed until it is pressed again.

- Renders: UI SDK's `Toggle` `[data-slot="toggle"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Toggle` `[data-slot="toggle"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the toggle: "1" \| "2" \| "3". In a group, the group's. |
| `variant` | `"ghost" \| "outline" \| "soft" \| "surface"` | The look of the toggle: "soft" \| "surface" \| "outline" \| "ghost". Gray at rest and in the accent color while pressed. In a group, the group's. |
| `color_scheme` | `AccentColor` | The accent color of the toggle while it is pressed. |
| `high_contrast` | `bool` | Whether a pressed toggle has text of a higher contrast. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the toggle: "none" \| "small" \| "medium" \| "large" \| "full". |
| `pressed` | `bool` | Whether the toggle is pressed, to control it with `on_pressed_change`. In a group, the group's value decides. |
| `default_pressed` | `bool` | Whether the toggle is pressed at first, when it is not controlled. |
| `value` | `str` | What names the toggle in a group, whose value lists the pressed ones. |
| `disabled` | `bool` | Stops presses. Alone, the toggle is natively disabled; in a group it stays focusable with `aria-disabled`, so the arrow keys reach it. |
| `focusable_when_disabled` | `bool` | Keeps a disabled toggle in the tab order with `aria-disabled`, so it can say why it is disabled. Toggles in a group always are. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_pressed_change` | `bool`, `ChangeDetails` | Fired when a press presses or unpresses the toggle, with whether it is now pressed. In a group, before the group's `on_value_change`. |

Styling hooks:

- Selector: `[data-slot="toggle"]`
- `data-pressed`: Present while pressed.
- `data-disabled`: Present when disabled, by its own prop or its group.
- `data-orientation` (`horizontal`, `vertical`): Inside a group, the group's orientation.
- `data-has-icon`: Present while the toggle holds an icon part.
- rx.ui's own styles select it by `[data-disabled]`, `:hover`, `[data-pressed]`, `:focus-visible`.

### rx.ui.toggle.icon

The icon of a toggle, hidden from screen readers: the text names the toggle.

- Renders: UI SDK's `ToggleIcon` `[data-slot="toggle-icon"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToggleIcon` `[data-slot="toggle-icon"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `mirror` | `bool` | Flips the icon in right-to-left text, for an icon that points a way, such as an arrow. An icon that pictures a thing stays as it is. |

Styling hooks:

- Selector: `[data-slot="toggle-icon"]`
- `data-mirror`: Present on an icon that flips in right-to-left text, with `mirror`.
- rx.ui's own styles select it by `[data-mirror]`.
