---
components:
  - rx.ui.dialog.root
  - rx.ui.dialog.trigger
  - rx.ui.dialog.content
  - rx.ui.dialog.title
  - rx.ui.dialog.description
  - rx.ui.dialog.close

DialogRoot: |
  lambda **props: rx.ui.dialog.root(
      rx.ui.dialog.trigger(rx.ui.button("Open Dialog")),
      rx.ui.dialog.content(
          rx.ui.dialog.title("Welcome to Reflex!"),
          rx.ui.dialog.description("This is a dialog component."),
          rx.ui.dialog.close(rx.ui.button("Close", variant="soft")),
      ),
      **props,
  )
---
```python exec
import reflex as rx
```

# Dialog

`rx.ui.dialog` takes the props of `rx.dialog` and renders a native modal `dialog` element whose styles are compiled at build time. The **rx** tab documents the props in depth; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.dialog.root(
    rx.ui.dialog.trigger(rx.ui.button("Open Dialog")),
    rx.ui.dialog.content(
        rx.ui.dialog.title("Welcome to Reflex!"),
        rx.ui.dialog.description("This is a dialog component. You can render anything you want in here."),
        rx.ui.flex(
            rx.ui.dialog.close(rx.ui.button("Close", variant="soft", color_scheme="gray")),
            justify="end",
            style={"margin_top": "16px"},
        ),
    ),
)
```

The trigger and close buttons command the native dialog, so a browser with
invoker commands opens and closes it with or without JavaScript. The browser
makes the page behind an open dialog inert.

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
        gap="3",
        align="center",
    )
```
