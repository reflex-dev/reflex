---
components:
  - rx.ui.alert_dialog.root
  - rx.ui.alert_dialog.trigger
  - rx.ui.alert_dialog.content
  - rx.ui.alert_dialog.title
  - rx.ui.alert_dialog.description
  - rx.ui.alert_dialog.action
  - rx.ui.alert_dialog.cancel
---
```python exec
import reflex as rx
```

# Alert Dialog

`rx.ui.alert_dialog` takes the props of `rx.alert_dialog` and renders the parts of a UI SDK alert dialog, which asks for a decision, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.alert_dialog.root(
    rx.ui.alert_dialog.trigger(rx.ui.button("Revoke access", color_scheme="red")),
    rx.ui.alert_dialog.content(
        rx.ui.alert_dialog.title("Revoke access"),
        rx.ui.alert_dialog.description(
            "Are you sure? This application will no longer be accessible and any existing sessions will be expired.",
        ),
        rx.ui.flex(
            rx.ui.alert_dialog.cancel(
                rx.ui.button("Cancel", variant="soft", color_scheme="gray")
            ),
            rx.ui.alert_dialog.action(
                rx.ui.button("Revoke access", color_scheme="red")
            ),
            spacing="3",
            justify="end",
            style={"margin_top": "16px"},
        ),
    ),
)
```

```python test
def test_ui_alert_dialog_cancel_escape_and_action(demo, page):
    trigger = demo.get_by_role("button", name="Revoke access")
    trigger.click()
    dialog = page.get_by_role("alertdialog")
    expect(dialog).to_have_accessible_name("Revoke access")
    expect(dialog.get_by_role("heading")).to_have_text("Revoke access")
    expect(dialog).to_have_accessible_description(
        "Are you sure? This application will no longer be accessible and any existing sessions will be expired."
    )
    expect(dialog.get_by_role("button")).to_have_text(["Cancel", "Revoke access"])
    # A press outside does not close an alert dialog.
    page.mouse.click(5, 5)
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("alertdialog")).to_have_count(0)
    expect(trigger).to_be_focused()
    trigger.click()
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("alertdialog")).to_have_count(0)
    trigger.click()
    dialog.get_by_role("button", name="Revoke access").click()
    expect(page.get_by_role("alertdialog")).to_have_count(0)
```

An alert dialog does not close on a press outside it: only its action and
cancel buttons, or Escape, close it.
