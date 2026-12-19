# rx.ui.otp_input

Holds a one-time code, which its slots show a character each of.

Human docs, with live demos: https://reflex.dev/docs/library/forms/otp_input/ui/

## Example

```python
class UIOTPInputState(rx.State):
    code: str = ""
    verified: str = ""

    @rx.event
    def set_code(self, value: str):
        self.code = value

    @rx.event
    def verify(self, value: str):
        self.verified = value


def ui_otp_input_example():
    return rx.ui.flex(
        rx.ui.otp_input(
            groups=[3, 3],
            value=UIOTPInputState.code,
            on_value_change=UIOTPInputState.set_code,
            on_value_commit=UIOTPInputState.verify,
            aria_label="Verification code",
        ),
        rx.ui.text("Verified: ", UIOTPInputState.verified),
        direction="column",
        spacing="3",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.otp_input` | UI SDK's `OTPInput` `[data-slot="otp-input"]` |   |
| `rx.ui.otp_input.root` | UI SDK's `OTPInput` `[data-slot="otp-input"]` |   |
| `rx.ui.otp_input.group` | UI SDK's `OTPInputGroup` `[data-slot="otp-input-group"]` |   |
| `rx.ui.otp_input.slot` | UI SDK's `OTPInputSlot` `[data-slot="otp-input-slot"]` |   |
| `rx.ui.otp_input.separator` | UI SDK's `OTPInputSeparator` `[data-slot="otp-input-separator"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.otp_input`, `rx.ui.otp_input.root` | `str`, `ChangeDetails` | Fired when the code changes: typing, a paste, undo, autofill or a form reset. Receives the code. |
| `on_value_commit` | `rx.ui.otp_input`, `rx.ui.otp_input.root` | `str`, `ChangeDetails` | Fired when a change fills every slot, with the whole code, like to verify it. |

## API Reference

### rx.ui.otp_input

An OTP input with a slot for each character.

- Renders: UI SDK's `OTPInput` `[data-slot="otp-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `OTPInput` `[data-slot="otp-input"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the slots: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the slots: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The accent color of the slots: the fill of soft. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the slots: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `str` | The code. Pass it with on_value_change to control the input. |
| `default_value` | `str` | The code at first, when uncontrolled. A form reset returns to it. |
| `max_length` | `int` | How many characters the code has, one slot each. |
| `pattern` | `str` | Which characters it accepts: "digits", "letters", "alphanumeric", or the source of a regular expression each character must match, like "[0-9A-F]". Anything else typed or pasted is ignored. |
| `text_align` | `"center" \| "end" \| "start"` | Where the invisible input keeps its text and caret, which places the browser's own popups, like the paste menu on phones. |
| `auto_complete` | `str` | The autocomplete of the input. "one-time-code" lets phones offer a code from a message. |
| `auto_focus` | `bool` | Whether the input takes the focus on load. |
| `disabled` | `bool` | Disables the input: it can't be focused, and isn't submitted. |
| `read_only` | `bool` | Makes the input read-only: focusable and submitted, but the code can't change. |
| `required` | `bool` | Requires a code before the form submits. |
| `name` | `str` | The name the code submits under. |
| `form` | `str` | The id of a form the input belongs to, when it isn't inside it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the code changes: typing, a paste, undo, autofill or a form reset. Receives the code. |
| `on_value_commit` | `str`, `ChangeDetails` | Fired when a change fills every slot, with the whole code, like to verify it. |

Styling hooks:

- Selector: `[data-slot="otp-input"]`
- `data-complete`: Present while every slot is filled.
- `data-filled`: Present while the code holds any character.
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-focused`: Present while the input has focus.
- rx.ui's own styles select it by `[data-disabled]`.

### rx.ui.otp_input.root

Holds a one-time code, which its slots show a character each of.

- Renders: UI SDK's `OTPInput` `[data-slot="otp-input"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `OTPInput` `[data-slot="otp-input"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the slots: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The look of the slots: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The accent color of the slots: the fill of soft. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the slots: "none" \| "small" \| "medium" \| "large" \| "full". |
| `value` | `str` | The code. Pass it with on_value_change to control the input. |
| `default_value` | `str` | The code at first, when uncontrolled. A form reset returns to it. |
| `max_length` | `int` | How many characters the code has, one slot each. |
| `pattern` | `str` | Which characters it accepts: "digits", "letters", "alphanumeric", or the source of a regular expression each character must match, like "[0-9A-F]". Anything else typed or pasted is ignored. |
| `text_align` | `"center" \| "end" \| "start"` | Where the invisible input keeps its text and caret, which places the browser's own popups, like the paste menu on phones. |
| `auto_complete` | `str` | The autocomplete of the input. "one-time-code" lets phones offer a code from a message. |
| `auto_focus` | `bool` | Whether the input takes the focus on load. |
| `disabled` | `bool` | Disables the input: it can't be focused, and isn't submitted. |
| `read_only` | `bool` | Makes the input read-only: focusable and submitted, but the code can't change. |
| `required` | `bool` | Requires a code before the form submits. |
| `name` | `str` | The name the code submits under. |
| `form` | `str` | The id of a form the input belongs to, when it isn't inside it. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when the code changes: typing, a paste, undo, autofill or a form reset. Receives the code. |
| `on_value_commit` | `str`, `ChangeDetails` | Fired when a change fills every slot, with the whole code, like to verify it. |

Styling hooks:

- Selector: `[data-slot="otp-input"]`
- `data-complete`: Present while every slot is filled.
- `data-filled`: Present while the code holds any character.
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-focused`: Present while the input has focus.
- rx.ui's own styles select it by `[data-disabled]`.

### rx.ui.otp_input.group

A run of slots, read as one.

- Renders: UI SDK's `OTPInputGroup` `[data-slot="otp-input-group"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `OTPInputGroup` `[data-slot="otp-input-group"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="otp-input-group"]`
- `data-complete`: Present while every slot is filled.
- `data-filled`: Present while the code holds any character.
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-focused`: Present while the input has focus.

### rx.ui.otp_input.slot

The box that shows one character of the code.

- Renders: UI SDK's `OTPInputSlot` `[data-slot="otp-input-slot"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `OTPInputSlot` `[data-slot="otp-input-slot"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `index` | `int` | Which character of the code the slot shows, from 0. |

Styling hooks:

- Selector: `[data-slot="otp-input-slot"]`
- `data-filled`: Present while the slot holds a character.
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- `data-active`: Present on the slot typing goes to: the selected character, or the empty slot after the last one. Only while focused.
- `data-fake-caret`: Present on the active slot while it's empty. Draw a blinking caret in it; the input's own caret is hidden.
- rx.ui's own styles select it by `[data-active]`, `[data-fake-caret]`, `[data-disabled]`.

### rx.ui.otp_input.separator

What stands between two groups, a dash without children.

- Renders: UI SDK's `OTPInputSeparator` `[data-slot="otp-input-separator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `OTPInputSeparator` `[data-slot="otp-input-separator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="otp-input-separator"]`
- `data-disabled`: Present when disabled, by its own prop or a `<fieldset>`.
- rx.ui's own styles select it by `[data-disabled]`.
