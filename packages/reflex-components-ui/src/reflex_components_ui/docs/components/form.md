# rx.ui.form

A form: a ``form`` element that hands the values of its controls to a handler.

Human docs, with live demos: https://reflex.dev/docs/library/forms/form/ui/

## Example

```python
class UIFormState(rx.State):
    form_data: dict = {}

    @rx.event
    def handle_submit(self, form_data: dict):
        self.form_data = form_data


def ui_form_example():
    return rx.ui.vstack(
        rx.ui.form(
            rx.ui.vstack(
                rx.ui.input(placeholder="First Name", name="first_name"),
                rx.ui.input(placeholder="Last Name", name="last_name"),
                rx.ui.hstack(
                    rx.ui.checkbox("Checked", name="check"),
                    rx.ui.text(rx.ui.switch(name="switch"), " Switched", as_="label"),
                ),
                rx.ui.button("Submit", type="submit"),
            ),
            on_submit=UIFormState.handle_submit,
            reset_on_submit=True,
        ),
        rx.ui.separator(),
        rx.ui.heading("Results", as_="h3", size="3"),
        rx.ui.text(UIFormState.form_data.to_string()),
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.form` | `<form>` |   |
| `rx.ui.form.root` | `<form>` |   |
| `rx.ui.form.control` | UI SDK's `FieldControl` `[data-slot="field-control"]` |   |
| `rx.ui.form.field` | UI SDK's `Field` `[data-slot="field"]` |   |
| `rx.ui.form.label` | `<label>` |   |
| `rx.ui.form.message` | `<span>` |   |
| `rx.ui.form.submit` | `<button>` |   |
| `rx.ui.form.validity_state` | `<span>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_submit` | `rx.ui.form`, `rx.ui.form.root` | `dict[str, Any]` | Fired when the form is submitted |
| `on_clear_server_errors` | `rx.ui.form`, `rx.ui.form.root` | nothing | Fired when the errors are cleared. |

## API Reference

### rx.ui.form

The Form component.

- Renders: `<form>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<form>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `accept` | `str` | MIME types the server accepts for file upload |
| `accept_charset` | `str` | Character encodings to be used for form submission |
| `action` | `str` | URL where the form's data should be submitted |
| `auto_complete` | `str` | Whether the form should have autocomplete enabled |
| `enc_type` | `str` | Encoding type for the form data when submitted |
| `method` | `str` | HTTP method to use for form submission |
| `name` | `str` | Name of the form |
| `no_validate` | `bool` | Indicates that the form should not be validated on submit |
| `target` | `str` | Where to display the response after submitting the form |
| `reset_on_submit` | `bool` | If true, the form will be cleared after submit. |
| `handle_submit_unique_name` | `str` | The name used to make this form's submit handler function unique. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_submit` | `dict[str, Any]` | Fired when the form is submitted |
| `on_clear_server_errors` | nothing | Fired when the errors are cleared. |

### rx.ui.form.root

A form: a ``form`` element that hands the values of its controls to a handler.

- Renders: `<form>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<form>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `accept` | `str` | MIME types the server accepts for file upload |
| `accept_charset` | `str` | Character encodings to be used for form submission |
| `action` | `str` | URL where the form's data should be submitted |
| `auto_complete` | `str` | Whether the form should have autocomplete enabled |
| `enc_type` | `str` | Encoding type for the form data when submitted |
| `method` | `str` | HTTP method to use for form submission |
| `name` | `str` | Name of the form |
| `no_validate` | `bool` | Indicates that the form should not be validated on submit |
| `target` | `str` | Where to display the response after submitting the form |
| `reset_on_submit` | `bool` | If true, the form will be cleared after submit. |
| `handle_submit_unique_name` | `str` | The name used to make this form's submit handler function unique. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_submit` | `dict[str, Any]` | Fired when the form is submitted |
| `on_clear_server_errors` | nothing | Fired when the errors are cleared. |

### rx.ui.form.control

A form control component.

- Renders: UI SDK's `FieldControl` `[data-slot="field-control"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `FieldControl` `[data-slot="field-control"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `name` | `str` | The name of the control, in place of the name of the enclosing form field. |

Styling hooks:

- Selector: `[data-slot="field-control"]`
- `data-disabled`: Present when the field is disabled.
- `data-invalid`: Present while the field shows as invalid: with `invalid`, or once a submit finds the control invalid.

### rx.ui.form.field

A form field component.

- Renders: UI SDK's `Field` `[data-slot="field"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Field` `[data-slot="field"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `name` | `str` | The name of the form field, that is passed down to the control and used to match with validation messages. |
| `server_invalid` | `bool` | Flag to mark the form field as invalid, for server side validation. |

Styling hooks:

- Selector: `[data-slot="field"]`
- `data-disabled`: Present when the field is disabled.
- `data-invalid`: Present while the field shows as invalid: with `invalid`, or once a submit finds the control invalid.

### rx.ui.form.label

A form label component.

- Renders: `<label>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<label>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.form.message

A form message component.

- Renders: `<span>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<span>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `name` | `str` | Used to target a specific field by name when rendering outside of a Field part. |
| `match` | `"badInput" \| "patternMismatch" \| "rangeOverflow" \| "rangeUnderflow" \| "stepMismatch" \| "tooLong" \| "tooShort" \| "typeMismatch" \| "valid" \| "valueMissing"` | Used to indicate on which condition the message should be visible. |
| `force_match` | `bool` | Forces the message to be shown. This is useful when using server-side validation. |

### rx.ui.form.submit

A form submit component.

- Renders: `<button>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<button>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.form.validity_state

A form validity state component.

- Renders: `<span>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<span>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
