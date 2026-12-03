---
components:
  - rx.ui.form
  - rx.ui.form.root
  - rx.ui.form.field
  - rx.ui.form.control
  - rx.ui.form.label
  - rx.ui.form.message
  - rx.ui.form.submit
---
```python exec
import reflex as rx
```

# Form

`rx.ui.form` takes the props of `rx.form` and renders a `form` element whose fields are UI SDK's, which show the validity the browser computes, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

`on_submit` hands the values of the named controls to the event handler as a
dict.

```python demo exec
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

## Fields and Messages

`rx.ui.form.field` ties a label, a control and its messages together.
`rx.ui.form.message` shows when the control's validity matches `match`.

```python demo
rx.ui.form.root(
    rx.ui.form.field(
        rx.ui.flex(
            rx.ui.form.label("Email"),
            rx.ui.form.control(
                rx.ui.input(placeholder="Email Address", type="email", required=True),
                as_child=True,
            ),
            rx.ui.form.message("Please enter a valid email.", match="typeMismatch"),
            rx.ui.form.submit(rx.ui.button("Submit"), as_child=True),
            direction="column",
            spacing="2",
            align="stretch",
        ),
        name="email",
    ),
    on_submit=lambda form_data: rx.window_alert(form_data.to_string()),
    reset_on_submit=True,
)
```
