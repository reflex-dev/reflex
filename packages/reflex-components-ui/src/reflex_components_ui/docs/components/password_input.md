# rx.ui.password_input

The box of a password field, which holds its value and whether it shows.

Human docs, with live demos: https://reflex.dev/docs/library/forms/password_input/ui/

## Example

```python
class UIPasswordInputState(rx.State):
    password: str = ""

    @rx.event
    def set_password(self, value: str):
        self.password = value


def ui_password_input_example():
    return rx.ui.flex(
        rx.ui.password_input(
            value=UIPasswordInputState.password,
            on_value_change=UIPasswordInputState.set_password,
            placeholder="Password",
            aria_label="Password",
        ),
        rx.ui.text("Length: ", UIPasswordInputState.password.length()),
        direction="column",
        spacing="3",
        style={"max_width": "280px"},
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.password_input` | UI SDK's `PasswordInput` `[data-slot="password-input"]` |   |
| `rx.ui.password_input.root` | UI SDK's `PasswordInput` `[data-slot="password-input"]` |   |
| `rx.ui.password_input.control` | UI SDK's `PasswordInputControl` `[data-slot="password-input-control"]` |   |
| `rx.ui.password_input.toggle` | UI SDK's `PasswordInputToggle` `[data-slot="password-input-toggle"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.password_input`, `rx.ui.password_input.root` | `str`, `ChangeDetails` | Fired when the password changes: typing, a form reset. Receives the password. |
| `on_visible_change` | `rx.ui.password_input`, `rx.ui.password_input.root` | `bool`, `ChangeDetails` | Fired when the password is shown or hidden: by the toggle, or hidden when its form is submitted or reset, or the page is left. Receives whether it shows. |

## API Reference

### rx.ui.password_input

A password field with the toggle that shows the password.

- Renders: UI SDK's `PasswordInput` `[data-slot="password-input"]`.
- Attributes: `aria_label`, `id`, `custom_attrs` → UI SDK's `PasswordInputControl` `[data-slot="password-input-control"]`. `class_name`, `style`, `on_click` → UI SDK's `PasswordInput` `[data-slot="password-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The accent color of the field: its focus ring, and the fill of soft. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the field: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `str` | The password. Pass it with on_value_change to control the field. |
| `default_value` | `str` | The password at first, when uncontrolled. A form reset returns to it. |
| `visible` | `bool` | Whether the password is shown. Pass it with on_visible_change to control it. |
| `default_visible` | `bool` | Whether the password is shown at first, when uncontrolled. |
| `auto_complete` | `str` | What the browser and password managers fill in: "current-password" to sign in, "new-password" to sign up or change it, or "off". |
| `name` | `str` | The name the password submits under. |
| `form` | `str` | The id of a form the field belongs to, when it isn't inside it. |
| `required` | `bool` | Whether a password is required to submit the form. |
| `disabled` | `bool` | Disables the field and the toggle. |
| `read_only` | `bool` | Makes the field read-only. The toggle still shows and hides it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the password changes: typing, a form reset. Receives the password. |
| `on_visible_change` | `bool`, `ChangeDetails` | Fired when the password is shown or hidden: by the toggle, or hidden when its form is submitted or reset, or the page is left. Receives whether it shows. |

Styling hooks:

- Selector: `[data-slot="password-input"]`
- `data-visible`: Present while the password is shown, so the field is a text field.
- `data-filled`: Present while the field holds any text.
- `data-disabled`: Present when disabled, by its own prop, a Field or a `<fieldset>`.
- `data-readonly`: Present when the field is read-only.
- `data-required`: Present when a password is required.
- `data-capslock`: Present while Caps Lock is on and the field has focus.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.password_input.root

The box of a password field, which holds its value and whether it shows.

- Renders: UI SDK's `PasswordInput` `[data-slot="password-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PasswordInput` `[data-slot="password-input"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the field: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the field: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The accent color of the field: its focus ring, and the fill of soft. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the field: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `str` | The password. Pass it with on_value_change to control the field. |
| `default_value` | `str` | The password at first, when uncontrolled. A form reset returns to it. |
| `visible` | `bool` | Whether the password is shown. Pass it with on_visible_change to control it. |
| `default_visible` | `bool` | Whether the password is shown at first, when uncontrolled. |
| `auto_complete` | `str` | What the browser and password managers fill in: "current-password" to sign in, "new-password" to sign up or change it, or "off". |
| `name` | `str` | The name the password submits under. |
| `form` | `str` | The id of a form the field belongs to, when it isn't inside it. |
| `required` | `bool` | Whether a password is required to submit the form. |
| `disabled` | `bool` | Disables the field and the toggle. |
| `read_only` | `bool` | Makes the field read-only. The toggle still shows and hides it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the password changes: typing, a form reset. Receives the password. |
| `on_visible_change` | `bool`, `ChangeDetails` | Fired when the password is shown or hidden: by the toggle, or hidden when its form is submitted or reset, or the page is left. Receives whether it shows. |

Styling hooks:

- Selector: `[data-slot="password-input"]`
- `data-visible`: Present while the password is shown, so the field is a text field.
- `data-filled`: Present while the field holds any text.
- `data-disabled`: Present when disabled, by its own prop, a Field or a `<fieldset>`.
- `data-readonly`: Present when the field is read-only.
- `data-required`: Present when a password is required.
- `data-capslock`: Present while Caps Lock is on and the field has focus.
- rx.ui's own styles select it by `:focus`, `[data-side='left']`, `[data-side='right']`, `:disabled`, `:read-only`, `:placeholder-shown`, `[aria-invalid='true']`, `:autofill`.

### rx.ui.password_input.control

The native input the password is typed in.

- Renders: UI SDK's `PasswordInputControl` `[data-slot="password-input-control"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PasswordInputControl` `[data-slot="password-input-control"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `placeholder` | `str` | What the input shows while it is empty. |
| `auto_focus` | `bool` | Whether the input takes the focus on load. |
| `max_length` | `int` | The most characters the password can have. |
| `min_length` | `int` | The fewest characters the password can have. |
| `pattern` | `str` | A regular expression the password must match to submit. |

Styling hooks:

- Selector: `[data-slot="password-input-control"]`
- `data-visible`: Present while the password is shown, so the field is a text field.
- `data-filled`: Present while the field holds any text.
- `data-disabled`: Present when disabled, by its own prop, a Field or a `<fieldset>`.
- `data-readonly`: Present when the field is read-only.
- `data-required`: Present when a password is required.
- `data-capslock`: Present while Caps Lock is on and the field has focus.
- rx.ui's own styles select it by `:disabled`, `:read-only`, `:placeholder-shown`, `:autofill`.

### rx.ui.password_input.toggle

The button that shows and hides the password.

- Renders: UI SDK's `PasswordInputToggle` `[data-slot="password-input-toggle"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PasswordInputToggle` `[data-slot="password-input-toggle"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="password-input-toggle"]`
- `data-visible`: Present while the password is shown, so the field is a text field.
- `data-filled`: Present while the field holds any text.
- `data-disabled`: Present when disabled, by its own prop, a Field or a `<fieldset>`.
- `data-readonly`: Present when the field is read-only.
- `data-required`: Present when a password is required.
- `data-capslock`: Present while Caps Lock is on and the field has focus.
- rx.ui's own styles select it by `:hover`, `:active`, `[data-disabled]`, `:focus-visible`, `[data-visible]`.
