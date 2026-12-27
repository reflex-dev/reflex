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

## Basic Example

The `on_change` trigger is called when the `checkbox` is clicked.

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

```python test
def test_checkbox_toggles_heading(demo):
    heading = demo.get_by_role("heading")
    expect(heading).to_have_text("false")
    demo.get_by_role("checkbox").click()
    expect(heading).to_have_text("true")
    demo.get_by_role("checkbox").click()
    expect(heading).to_have_text("false")
```

The `input` prop is used to set the `checkbox` as a controlled component.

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

```python test
def test_checkbox_form_submit(demo):
    results = demo.locator(".rt-Badge")
    expect(results).to_have_text("{}")
    demo.get_by_role("checkbox").click()
    demo.get_by_role("button", name="Submit").click()
    expect(results).to_have_text('{"checkbox":"on"}')
    expect(demo.get_by_role("checkbox")).not_to_be_checked()


@pytest.mark.xfail(
    raises=KnownDemoError, strict=True, reason="rx.checkbox drops the label prop"
)
def test_checkbox_form_label(demo):
    box = demo.get_by_role("checkbox")
    expect(box).to_be_visible()
    if demo.get_by_role("checkbox", name="", exact=True).count():
        raise KnownDemoError("Checkbox has no accessible name")
    expect(
        demo.get_by_role("checkbox", name="Accept terms and conditions")
    ).to_be_visible(timeout=3000)
```
