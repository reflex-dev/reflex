---
components:
  - rx.checkbox
meta_description: "Add checkboxes to Python web forms with Reflex. rx.checkbox captures true/false input with state and form integration, all in pure Python."

HighLevelCheckbox: |
  lambda **props: rx.checkbox("Basic Checkbox", **props)
---

```python exec
import reflex as rx
```

# Checkbox

Use `rx.checkbox` for an independent choice, such as accepting terms. For several mutually exclusive options, use [Select](/docs/library/forms/select/).

## Basic Example

Toggle the checkbox. The `on_change` handler receives the new boolean value and displays it in the heading.

```python demo exec
class CheckboxState(rx.State):
    checked: bool = False

    @rx.event
    def set_checked(self, value: bool):
        self.checked = value


def checkbox_example():
    return rx.vstack(
        rx.heading(CheckboxState.checked, as_="h2"),
        rx.checkbox(on_change=CheckboxState.set_checked),
    )
```

In a [form](/docs/library/forms/form/), set `name` to identify the checkbox. Submit once with the box checked and once without. The unchecked field is omitted from the submitted dictionary.

```python demo exec
class FormCheckboxState(rx.State):
    form_data: dict = {}

    @rx.event
    def handle_submit(self, form_data: dict):
        """Handle the form submit."""
        print(form_data)
        self.form_data = form_data


def form_checkbox_example():
    return rx.card(
        rx.vstack(
            rx.heading("Example Form", as_="h2"),
            rx.form.root(
                rx.hstack(
                    rx.checkbox(
                        name="checkbox",
                        label="Accept terms and conditions",
                    ),
                    rx.button("Submit", type="submit"),
                    width="100%",
                ),
                on_submit=FormCheckboxState.handle_submit,
                reset_on_submit=True,
            ),
            rx.divider(),
            rx.hstack(
                rx.heading("Results:", as_="h2"),
                rx.badge(FormCheckboxState.form_data.to_string()),
            ),
            align_items="left",
            width="100%",
        ),
        width="50%",
    )
```
