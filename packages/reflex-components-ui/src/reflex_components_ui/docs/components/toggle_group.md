# rx.ui.toggle_group

Toggles that share a value, one tab stop and the arrow keys between them.

Human docs, with live demos: https://reflex.dev/docs/library/forms/toggle/ui/

## Example

```python
class UIToggleGroupState(rx.State):
    formats: list[str] = ["bold"]

    @rx.event
    def set_formats(self, formats: list[str]):
        self.formats = formats


def ui_toggle_group_example():
    return rx.ui.flex(
        rx.ui.toggle_group(
            ["bold", "italic", "underline"],
            value=UIToggleGroupState.formats,
            on_value_change=UIToggleGroupState.set_formats,
            multiple=True,
            aria_label="Formatting",
        ),
        rx.ui.toggle_group(
            ["start", "center", "end"],
            default_value=["start"],
            deselectable=False,
            variant="surface",
            aria_label="Alignment",
        ),
        rx.ui.text("Formats: ", rx.ui.code(UIToggleGroupState.formats.to_string())),
        direction="column",
        spacing="3",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.toggle_group` | UI SDK's `ToggleGroup` `[data-slot="toggle-group"]` |   |
| `rx.ui.toggle_group.root` | UI SDK's `ToggleGroup` `[data-slot="toggle-group"]` |   |
| `rx.ui.toggle_group.item` | UI SDK's `Toggle` `[data-slot="toggle"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.toggle_group`, `rx.ui.toggle_group.root` | `list[str]`, `ChangeDetails` | Fired when a toggle is pressed or unpressed, with the pressed values. |
| `on_pressed_change` | `rx.ui.toggle_group.item` | `bool`, `ChangeDetails` | Fired when a press presses or unpresses the toggle, with whether it is now pressed. In a group, before the group's `on_value_change`. |

## API Reference

### rx.ui.toggle_group

A group with a toggle for each of a list of values.

- Renders: UI SDK's `ToggleGroup` `[data-slot="toggle-group"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToggleGroup` `[data-slot="toggle-group"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the toggles: "1" \| "2" \| "3". |
| `variant` | `"ghost" \| "outline" \| "soft" \| "surface"` | The look of the toggles: "soft" \| "surface" \| "outline" \| "ghost". |
| `color_scheme` | `AccentColor` | The accent color of the pressed toggles. |
| `high_contrast` | `bool` | Whether the pressed toggles have text of a higher contrast. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the toggles: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `Sequence[str]` | The values of the pressed toggles, to control the group with `on_value_change`. Always a list, in the toggles' order. |
| `default_value` | `Sequence[str]` | The values of the toggles pressed at first, when it is not controlled. |
| `multiple` | `bool` | Whether several toggles can be pressed at once. Otherwise pressing one unpresses the others. |
| `deselectable` | `bool` | Whether the pressed toggle can be unpressed when only one may be pressed. With False, one stays pressed once any is. |
| `disabled` | `bool` | Stops every toggle from being pressed. They stay focusable. |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between the toggles, left and right or up and down, and which way they are laid out. |
| `loop` | `bool` | Whether the arrow keys go round from the last toggle to the first. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[str]`, `ChangeDetails` | Fired when a toggle is pressed or unpressed, with the pressed values. |

Styling hooks:

- Selector: `[data-slot="toggle-group"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between toggles.
- `data-disabled`: Present when the whole group is disabled.
- `data-has-icons`: Present while any toggle inside holds an icon part, so toggles without one can line up.

### rx.ui.toggle_group.root

Toggles that share a value, one tab stop and the arrow keys between them.

- Renders: UI SDK's `ToggleGroup` `[data-slot="toggle-group"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToggleGroup` `[data-slot="toggle-group"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the toggles: "1" \| "2" \| "3". |
| `variant` | `"ghost" \| "outline" \| "soft" \| "surface"` | The look of the toggles: "soft" \| "surface" \| "outline" \| "ghost". |
| `color_scheme` | `AccentColor` | The accent color of the pressed toggles. |
| `high_contrast` | `bool` | Whether the pressed toggles have text of a higher contrast. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the toggles: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `Sequence[str]` | The values of the pressed toggles, to control the group with `on_value_change`. Always a list, in the toggles' order. |
| `default_value` | `Sequence[str]` | The values of the toggles pressed at first, when it is not controlled. |
| `multiple` | `bool` | Whether several toggles can be pressed at once. Otherwise pressing one unpresses the others. |
| `deselectable` | `bool` | Whether the pressed toggle can be unpressed when only one may be pressed. With False, one stays pressed once any is. |
| `disabled` | `bool` | Stops every toggle from being pressed. They stay focusable. |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between the toggles, left and right or up and down, and which way they are laid out. |
| `loop` | `bool` | Whether the arrow keys go round from the last toggle to the first. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[str]`, `ChangeDetails` | Fired when a toggle is pressed or unpressed, with the pressed values. |

Styling hooks:

- Selector: `[data-slot="toggle-group"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between toggles.
- `data-disabled`: Present when the whole group is disabled.
- `data-has-icons`: Present while any toggle inside holds an icon part, so toggles without one can line up.

### rx.ui.toggle_group.item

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
