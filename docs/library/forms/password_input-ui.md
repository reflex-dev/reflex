---
components:
  - rx.ui.password_input.root
  - rx.ui.password_input.control
  - rx.ui.password_input.toggle
---
```python exec
import reflex as rx
```

# Password Input

`rx.ui.password_input` is a password field, drawn as a text field, with a button that shows and hides the password. Its behaviour comes from UI SDK's password input: the toggle switches the input between a password and text, keeps the focus and the caret in the input when it is pressed with a pointer, and hides the password again before its form is submitted or the page is left, so the browser offers to save it. [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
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

`on_value_change` receives the password on every change. A field bound to state shows what is typed at once: no key is lost while the state catches up.

## Showing the Password

`default_visible=True` shows the password at first. To control it, pass `visible` with `on_visible_change`, which receives whether the password wants to show: when the toggle is pressed, and when the password is hidden because its form is submitted or reset, or the page is left.

```python demo exec
class UIPasswordVisibleState(rx.State):
    shown: bool = False

    @rx.event
    def set_shown(self, value: bool):
        self.shown = value


def ui_password_visible_example():
    return rx.ui.flex(
        rx.ui.password_input(
            default_value="correct horse battery staple",
            visible=UIPasswordVisibleState.shown,
            on_visible_change=UIPasswordVisibleState.set_shown,
            aria_label="Password",
        ),
        rx.ui.text("Shown: ", UIPasswordVisibleState.shown.to_string()),
        direction="column",
        spacing="3",
        style={"max_width": "280px"},
    )
```

## Forms

`name` is what the password submits under, `form` the id of a form the field belongs to when it is not inside it, and `required` blocks the form while the field is empty. `auto_complete` tells the browser and password managers what to fill in: `"current-password"` to sign in, `"new-password"` to sign up or change it. `disabled` disables the field and the toggle; `read_only` stops changes, while the toggle still shows the password.

```python demo exec
class UIPasswordFormState(rx.State):
    submitted: str = ""

    @rx.event
    def submit(self, data: dict):
        self.submitted = str(data)


def ui_password_form_example():
    return rx.el.form(
        rx.ui.flex(
            rx.ui.password_input(
                name="password",
                auto_complete="new-password",
                required=True,
                min_length=8,
                placeholder="At least 8 characters",
                aria_label="New password",
            ),
            rx.ui.button("Sign up", type="submit"),
            rx.ui.text(UIPasswordFormState.submitted),
            direction="column",
            spacing="3",
            style={"max_width": "280px"},
        ),
        on_submit=UIPasswordFormState.submit,
    )
```

## Sizes and Variants

`size` (`"1"` to `"3"`), `variant` (`"surface"`, `"classic"` or `"soft"`), `color_scheme` and `radius` are those of `rx.ui.text_field`.

```python demo
rx.ui.flex(
    rx.ui.password_input(default_value="secret", size="1", aria_label="Small"),
    rx.ui.password_input(
        default_value="secret", variant="classic", aria_label="Classic"
    ),
    rx.ui.password_input(
        default_value="secret",
        size="3",
        variant="soft",
        color_scheme="crimson",
        aria_label="Soft",
    ),
    direction="column",
    spacing="3",
    style={"max_width": "280px"},
)
```

## Parts

The high-level `rx.ui.password_input(...)` builds this anatomy; its `id`, `placeholder`, `min_length`, `max_length`, `pattern`, `aria_*` and the handlers of the keys and the focus go to the input, its look, value and form options to the root.

- `rx.ui.password_input.root` is the box, and holds the password and whether it shows. It hands its size and variant to its parts.
- `rx.ui.password_input.control` is the native input. It takes `placeholder`, `auto_focus`, `min_length`, `max_length`, `pattern` and `aria_*`.
- `rx.ui.password_input.toggle` shows and hides the password. Without children it draws an eye, crossed while the password shows. It is named "Show password" unless given an `aria_label`; keep its name the same in both states, as `aria-pressed` says which one it is in.

```python demo
rx.ui.password_input.root(
    rx.ui.password_input.control(placeholder="Passphrase", aria_label="Passphrase"),
    rx.ui.password_input.toggle(
        rx.ui.text("Show", size="1"), aria_label="Show passphrase"
    ),
    style={"max_width": "280px"},
)
```

## Styling

Every part keeps UI SDK's `data-slot` (`password-input`, `password-input-control`, `password-input-toggle`) and its state attributes: `data-visible` while the password shows, `data-capslock` while Caps Lock is on in the focused field, and `data-filled`, `data-disabled`, `data-readonly` and `data-required`.

UI SDK's controller and debug option are not exposed: change the password and whether it shows through state.
