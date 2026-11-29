---
components:
  - rx.ui.alert_dialog.root
  - rx.ui.alert_dialog.trigger
  - rx.ui.alert_dialog.content
  - rx.ui.alert_dialog.title
  - rx.ui.alert_dialog.description
  - rx.ui.alert_dialog.action
  - rx.ui.alert_dialog.cancel

AlertDialogRoot: |
  lambda **props: rx.ui.alert_dialog.root(
      rx.ui.alert_dialog.trigger(rx.ui.button("Revoke access")),
      rx.ui.alert_dialog.content(
          rx.ui.alert_dialog.title("Revoke access"),
          rx.ui.alert_dialog.description("Are you sure?"),
          rx.ui.flex(
              rx.ui.alert_dialog.cancel(rx.ui.button("Cancel", variant="soft")),
              rx.ui.alert_dialog.action(rx.ui.button("Revoke", color_scheme="red")),
              gap="3",
          ),
      ),
      **props,
  )
---
```python exec
import reflex as rx
```

# Alert Dialog

`rx.ui.alert_dialog` takes the props of `rx.alert_dialog` and renders a native modal `dialog` that asks for a decision whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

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
            rx.ui.alert_dialog.cancel(rx.ui.button("Cancel", variant="soft", color_scheme="gray")),
            rx.ui.alert_dialog.action(rx.ui.button("Revoke access", color_scheme="red")),
            gap="3",
            justify="end",
            style={"margin_top": "16px"},
        ),
    ),
)
```

An alert dialog does not close on a press outside it: only its action and
cancel buttons, or Escape, close it.
