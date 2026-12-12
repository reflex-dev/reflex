---
components:
  - rx.ui.dialog.root
  - rx.ui.dialog.trigger
  - rx.ui.dialog.content
  - rx.ui.dialog.title
  - rx.ui.dialog.description
  - rx.ui.dialog.close
---
```python exec
import reflex as rx
```

# Dialog

`rx.ui.dialog` takes the props of `rx.dialog` and renders the parts of a UI SDK dialog whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.dialog.root(
    rx.ui.dialog.trigger(rx.ui.button("Open Dialog")),
    rx.ui.dialog.content(
        rx.ui.dialog.title("Welcome to Reflex!"),
        rx.ui.dialog.description(
            "This is a dialog component. You can render anything you want in here."
        ),
        rx.ui.flex(
            rx.ui.dialog.close(
                rx.ui.button("Close", variant="soft", color_scheme="gray")
            ),
            justify="end",
            style={"margin_top": "16px"},
        ),
    ),
)
```

An open dialog makes the page behind it inert and keeps the focus inside;
Escape and a press outside close it.

## Controlled

```python demo exec
class UIDialogState(rx.State):
    open: bool = False
    opened: int = 0

    @rx.event
    def set_open(self, value: bool):
        self.open = value
        if value:
            self.opened += 1


def ui_controlled_dialog():
    return rx.ui.flex(
        rx.ui.badge(f"Opened {UIDialogState.opened} times"),
        rx.ui.dialog.root(
            rx.ui.dialog.trigger(rx.ui.button("Open Dialog")),
            rx.ui.dialog.content(
                rx.ui.dialog.title("Controlled"),
                rx.ui.dialog.description("Its open state lives in UIDialogState."),
                rx.ui.dialog.close(rx.ui.button("Close", variant="soft")),
            ),
            open=UIDialogState.open,
            on_open_change=UIDialogState.set_open,
        ),
        spacing="3",
        align="center",
    )
```
