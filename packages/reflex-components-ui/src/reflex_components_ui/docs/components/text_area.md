# rx.ui.text_area

The input part of a TextArea, may be used by itself.

Human docs, with live demos: https://reflex.dev/docs/library/forms/text_area/ui/

## Example

```python
class UITextAreaState(rx.State):
    text: str = "Hello World!"

    @rx.event
    def set_text(self, value: str):
        self.text = value


def ui_text_area_example():
    return rx.ui.flex(
        rx.ui.heading(UITextAreaState.text, as_="h3", size="4"),
        rx.ui.text_area(value=UITextAreaState.text, on_change=UITextAreaState.set_text),
        direction="column",
        spacing="3",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.text_area` | `<div>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_focus` | `rx.ui.text_area` | `str` | Fired when the input gains focus |
| `on_blur` | `rx.ui.text_area` | `str` | Fired when the input loses focus |
| `on_change` | `rx.ui.text_area` | `str`, `ChangeDetails` | Fired when the value of the textarea changes. |
| `on_key_down` | `rx.ui.text_area` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `rx.ui.text_area` | `str`, `KeyInputInfo` | Fired when a key is released |
| `on_submit` | `rx.ui.text_area` | `str` | Fired with the value on the submit shortcut, unless an input method is composing. Without it, the shortcut submits the form the text area is in. |
| `on_value_change` | `rx.ui.text_area` | `str`, `ChangeDetails` | Fired with the new value when the user changes it: typing, a form reset. |

## API Reference

### rx.ui.text_area

The input part of a TextArea, may be used by itself.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `custom_attrs`, `on_click` → UI SDK's `Textarea` `[data-slot="textarea"]`. `class_name`, `style` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `auto_focus` | `bool` | Automatically focuses the textarea when the page loads |
| `auto_height` | `bool` | Automatically fit the content height to the text (use min-height with this prop) |
| `cols` | `int \| str` | Visible width of the text control, in average character widths |
| `default_value` | `str` | The default value of the textarea when initially rendered |
| `dirname` | `str` | Name part of the textarea to submit in 'dir' and 'name' pair when form is submitted |
| `disabled` | `bool` | Disables the textarea |
| `enter_key_submit` | `bool` | Enter key submits form (shift-enter adds new line) |
| `form` | `str` | Associates the textarea with a form (by id) |
| `max_length` | `int` | Maximum number of characters allowed in the textarea |
| `min_length` | `int` | Minimum number of characters required in the textarea |
| `name` | `str` | Name of the textarea, used when submitting the form |
| `placeholder` | `str` | Placeholder text in the textarea |
| `read_only` | `bool` | Indicates whether the textarea is read-only |
| `required` | `bool` | Indicates that the textarea is required |
| `rows` | `str` | Visible number of lines in the text control |
| `value` | `str` | The controlled value of the textarea, read only unless used with on_change |
| `wrap` | `str` | How the text in the textarea is to be wrapped when submitting the form |
| `auto_resize` | `bool` | Grow and shrink with the text. Bound it with min_height and max_height; past the maximum, it scrolls. |
| `submit_shortcut` | `"enter" \| "mod+enter"` | Which keys submit: "enter", with Shift+Enter for a new line, or "mod+enter" (Cmd or Ctrl with Enter), with Enter for a new line. Without it, Enter always starts a new line. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the text area: "1" \| "2" \| "3" |
| `variant` | `"classic" \| "soft" \| "surface"` | The variant of the text area |
| `resize` | `Responsive["both" \| "horizontal" \| "none" \| "vertical"]` | The resize behavior of the text area: "none" \| "vertical" \| "horizontal" \| "both" |
| `color_scheme` | `AccentColor` | The color of the text area |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the text area: "none" \| "small" \| "medium" \| "large" \| "full" |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_focus` | `str` | Fired when the input gains focus |
| `on_blur` | `str` | Fired when the input loses focus |
| `on_change` | `str`, `ChangeDetails` | Fired when the value of the textarea changes. |
| `on_key_down` | `str`, `KeyInputInfo` | Fired when a key is pressed down |
| `on_key_up` | `str`, `KeyInputInfo` | Fired when a key is released |
| `on_submit` | `str` | Fired with the value on the submit shortcut, unless an input method is composing. Without it, the shortcut submits the form the text area is in. |
| `on_value_change` | `str`, `ChangeDetails` | Fired with the new value when the user changes it: typing, a form reset. |

Styling hooks:

- rx.ui's own styles select it by `:focus-within`, `:autofill`, `:disabled`, `:read-only`, `[aria-invalid='true']`.
