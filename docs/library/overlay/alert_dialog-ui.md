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

An alert dialog does not close on a press outside it: only its action and
cancel buttons, or Escape, close it.
