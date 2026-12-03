# rx.ui.checkbox_group

Root element for a CheckboxGroup component.

Human docs, with live demos: https://reflex.dev/docs/library/forms/checkbox/ui/

## Example

```python
class UICheckboxGroupState(rx.State):
    selected: list[str] = ["python"]

    @rx.event
    def set_selected(self, value: list[str]):
        self.selected = value


def ui_checkbox_group_example():
    return rx.ui.flex(
        rx.ui.checkbox_group.root(
            rx.ui.checkbox_group.item("Python", value="python"),
            rx.ui.checkbox_group.item("TypeScript", value="typescript"),
            rx.ui.checkbox_group.item("Rust", value="rust"),
            value=UICheckboxGroupState.selected,
            on_value_change=UICheckboxGroupState.set_selected,
            aria_label="Languages",
        ),
        rx.ui.text("Selected: ", UICheckboxGroupState.selected.join(", ")),
        direction="column",
        spacing="3",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.checkbox_group.root` | `<div>` |   |
| `rx.ui.checkbox_group.item` | `<input>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.checkbox_group.root` | `list[str]`, `ChangeDetails` | Fired when the set of checked checkboxes changes. |

## API Reference

### rx.ui.checkbox_group.root

Root element for a CheckboxGroup component.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `aria_label` | `str` | The name of the group for assistive technology, where no visible label names it. |
| `aria_labelledby` | `str` | The id of the element whose text names the group, such as its heading. |
| `size` | `Responsive["1" \| "2" \| "3"]` | Use the size prop to control the checkbox size. |
| `variant` | `"classic" \| "soft" \| "surface"` | Variant of button: "classic" \| "surface" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `high_contrast` | `bool` | Uses a higher contrast color for the component. |
| `default_value` | `Sequence[str]` | determines which checkboxes, if any, are checked by default. |
| `value` | `Sequence[str]` | The controlled value of the checked checkboxes. Should be used in conjunction with on_value_change. |
| `name` | `str` | used to assign a name to the entire group of checkboxes |
| `disabled` | `bool` | Whether the checkbox group is disabled |
| `required` | `bool` | When true, every checkbox in the group must be checked before the owning form can be submitted. |
| `orientation` | `"horizontal" \| "vertical"` | The orientation of the component. |
| `loop` | `bool` | When true, keyboard navigation will loop from last item to first, and vice versa. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[str]`, `ChangeDetails` | Fired when the set of checked checkboxes changes. |

### rx.ui.checkbox_group.item

An item in the CheckboxGroup component.

- Renders: `<input>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<input>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | specifies the value associated with a particular checkbox option. |
| `disabled` | `bool` | Use the native disabled attribute to create a disabled checkbox. |
| `required` | `bool` | When true, indicates that the user must check the checkbox item before the owning form can be submitted. |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `:focus-visible`, `:checked`, `:indeterminate`.
