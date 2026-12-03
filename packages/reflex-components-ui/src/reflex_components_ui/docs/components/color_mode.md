# rx.ui.color_mode

Displays the current color mode as an icon.

Human docs, with live demos: https://reflex.dev/docs/library/other/theme/ui/

## Example

```python
rx.ui.flex(
    rx.ui.color_mode.button(),
    rx.ui.color_mode.switch(),
    rx.ui.color_mode.icon(),
    spacing="4",
    align="center",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.color_mode.icon` | no element of its own: what it holds renders |   |
| `rx.ui.color_mode.button` | `<button>` |   |
| `rx.ui.color_mode.switch` | `<input>` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_change` | `rx.ui.color_mode.switch` | `bool` | Fired when the value of the switch changes |

## API Reference

### rx.ui.color_mode.icon

Displays the current color mode as an icon.

- Renders: no element of its own: what it holds renders.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → refused: passing them is an error.

| Prop | Type | Description |
| --- | --- | --- |
| `cond` | `Any` | The cond to determine which component to render. |

### rx.ui.color_mode.button

Icon Button for toggling light / dark mode via toggle_color_mode.

- Renders: `<button>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs` → `<button>`. `on_click` → refused: passing them is an error.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `auto_focus` | `bool` | Automatically focuses the button when the page loads |
| `disabled` | `bool` | Disables the button |
| `form` | `str` | Associates the button with a form (by id) |
| `form_action` | `str` | URL to send the form data to (for type="submit" buttons) |
| `form_enc_type` | `str` | How the form data should be encoded when submitting to the server (for type="submit" buttons) |
| `form_method` | `str` | HTTP method to use for sending form data (for type="submit" buttons) |
| `form_no_validate` | `bool` | Bypasses form validation when submitting (for type="submit" buttons) |
| `form_target` | `str` | Specifies where to display the response after submitting the form (for type="submit" buttons) |
| `name` | `str` | Name of the button, used when sending form data |
| `type` | `"submit" \| "reset" \| "button"` | Type of the button (submit, reset, or button) |
| `value` | `str \| int \| float` | Value of the button, used when sending form data |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | Button size "1" - "4" |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `high_contrast` | `bool` | Whether to render the button with higher contrast color against background |
| `radius` | `"none" \| "small" \| "medium" \| "large" \| "full"` | Override theme radius for button: "none" \| "small" \| "medium" \| "large" \| "full" |
| `loading` | `bool` | If set, show an rx.spinner instead of the component children. |
| `variant` | `"classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost"` | Variant of button: "classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost" |

Styling hooks:

- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.

### rx.ui.color_mode.switch

Switch for toggling light / dark mode via toggle_color_mode.

- Renders: `<input>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<input>`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `default_checked` | `bool` | Whether the switch is checked by default |
| `checked` | `bool` | Whether the switch is checked |
| `disabled` | `bool` | If true, prevent the user from interacting with the switch |
| `required` | `bool` | If true, the user must interact with the switch to submit the form |
| `name` | `str` | The name of the switch (when submitting a form) |
| `value` | `str` | The value associated with the "on" position |
| `size` | `Responsive["1" \| "2" \| "3"]` | Switch size "1" - "4" |
| `variant` | `"classic" \| "surface" \| "soft"` | Variant of switch: "classic" \| "surface" \| "soft" |
| `color_scheme` | `AccentColor` | Override theme color for switch |
| `high_contrast` | `bool` | Whether to render the switch with higher contrast color against background |
| `radius` | `"none" \| "small" \| "full"` | Override theme radius for switch: "none" \| "small" \| "full" |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_change` | `bool` | Fired when the value of the switch changes |

Styling hooks:

- rx.ui's own styles select it by `:disabled`, `:checked`, `:active`, `:focus-visible`.
