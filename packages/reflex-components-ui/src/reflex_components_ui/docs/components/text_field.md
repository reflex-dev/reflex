# rx.ui.text_field

Captures user input with an optional slot for buttons and icons.

Same component: `rx.ui.input`.

Human docs, with live demos: https://reflex.dev/docs/library/forms/input/ui/

## Example

```python
class UIInputState(rx.State):
    text: str = "Hello World!"

    @rx.event
    def set_text(self, value: str):
        self.text = value


def ui_input_example():
    return rx.ui.flex(
        rx.ui.heading(UIInputState.text, as_="h3", size="4"),
        rx.ui.input(value=UIInputState.text, on_change=UIInputState.set_text),
        direction="column",
        spacing="3",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.text_field` | `<div>` |   |
| `rx.ui.text_field.slot` | `<div>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_focus` | `rx.ui.text_field` | `str` | Fired when the input is focused. |
| `on_blur` | `rx.ui.text_field` | `str` | Fired when the input is blurred. |
| `on_key_down` | `rx.ui.text_field` | `str`, `KeyInputInfo` | Fired when a key is pressed down. |
| `on_key_up` | `rx.ui.text_field` | `str`, `KeyInputInfo` | Fired when a key is released. |
| `on_change` | `rx.ui.text_field` | `str`, `ChangeDetails` | Fired when the value of the input changes. |

## API Reference

### rx.ui.text_field

Captures user input with an optional slot for buttons and icons.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `custom_attrs`, `on_click` → `<input>`. `class_name`, `style` → `<div>`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `accept` | `str` | Accepted types of files when the input is file type |
| `alt` | `str` | Alternate text for input type="image" |
| `auto_complete` | `str` | The autocomplete hint, e.g. "off", "on" or "email". True and False become "on" and "off". |
| `auto_focus` | `bool` | Automatically focuses the input when the page loads |
| `capture` | `"environment" \| "user" \| bool` | Captures media from the user (camera or microphone) |
| `checked` | `bool` | Indicates whether the input is checked (for checkboxes and radio buttons) |
| `default_checked` | `bool` | The initial value (for checkboxes and radio buttons) |
| `default_value` | `str` | The value of the input when initially rendered. |
| `disabled` | `bool` | Disables the input |
| `form` | `str` | Associates the input with a form (by id) |
| `form_action` | `str` | URL to send the form data to (for type="submit" buttons) |
| `form_enc_type` | `str` | How the form data should be encoded when submitting to the server (for type="submit" buttons) |
| `form_method` | `str` | HTTP method to use for sending form data (for type="submit" buttons) |
| `form_no_validate` | `bool` | Bypasses form validation when submitting (for type="submit" buttons) |
| `form_target` | `str` | Specifies where to display the response after submitting the form (for type="submit" buttons) |
| `list` | `str` | References a datalist for suggested options |
| `max` | `float \| int \| str` | Specifies the maximum value for the input |
| `max_length` | `int` | Specifies the maximum number of characters allowed in the input |
| `min_length` | `int` | Specifies the minimum number of characters required in the input |
| `min` | `float \| int \| str` | Specifies the minimum value for the input |
| `multiple` | `bool` | Indicates whether multiple values can be entered in an input of the type email or file |
| `name` | `str` | Name of the input, used when sending form data |
| `pattern` | `str` | Regex pattern the input's value must match to be valid |
| `placeholder` | `str` | Placeholder text in the input |
| `read_only` | `bool` | Indicates whether the input is read-only |
| `required` | `bool` | Indicates that the input is required |
| `size` | `Responsive["1" \| "2" \| "3"]` | Text field size "1" - "3" |
| `src` | `str` | URL for image inputs |
| `step` | `float \| int \| str` | Specifies the legal number intervals for an input |
| `type` | `str` | Specifies the type of input |
| `value` | `float \| int \| str` | Value of the input |
| `variant` | `"classic" \| "soft" \| "surface"` | Variant of text field: "classic" \| "surface" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for text field |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | Override theme radius for text field: "none" \| "small" \| "medium" \| "large" \| "full" |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_focus` | `str` | Fired when the input is focused. |
| `on_blur` | `str` | Fired when the input is blurred. |
| `on_key_down` | `str`, `KeyInputInfo` | Fired when a key is pressed down. |
| `on_key_up` | `str`, `KeyInputInfo` | Fired when a key is released. |
| `on_change` | `str`, `ChangeDetails` | Fired when the value of the input changes. |

Styling hooks:

- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.text_field.slot

Contains icons or buttons associated with an Input.

- Renders: `<div>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<div>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | Override theme color for text field slot |
| `side` | `"left" \| "right"` | Which side of the input the slot should be placed on |
