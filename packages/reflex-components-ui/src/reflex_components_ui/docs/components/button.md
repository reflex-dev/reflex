# rx.ui.button

Trigger an action or event, such as submitting a form or displaying a dialog.

Human docs, with live demos: https://reflex.dev/docs/library/forms/button/ui/

## Example

```python
class UICountState(rx.State):
    count: int = 0

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1


def ui_counter():
    return rx.ui.flex(
        rx.ui.button("Decrement", color_scheme="red", on_click=UICountState.decrement),
        rx.ui.heading(UICountState.count, as_="h2"),
        rx.ui.button(
            "Increment", color_scheme="grass", on_click=UICountState.increment
        ),
        spacing="3",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.button` | `<button>` |   |

## API Reference

### rx.ui.button

Trigger an action or event, such as submitting a form or displaying a dialog.

- Renders: `<button>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<button>`.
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
| `type` | `"button" \| "reset" \| "submit"` | Type of the button (submit, reset, or button) |
| `value` | `float \| int \| str` | Value of the button, used when sending form data |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | Button size "1" - "4" |
| `color_scheme` | `AccentColor` | Override theme color for button |
| `high_contrast` | `bool` | Whether to render the button with higher contrast color against background |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | Override theme radius for button: "none" \| "small" \| "medium" \| "large" \| "full" |
| `loading` | `bool` | If set, show an rx.spinner instead of the component children. |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | Variant of button: "solid" \| "soft" \| "outline" \| "ghost" |

Styling hooks:

- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.
