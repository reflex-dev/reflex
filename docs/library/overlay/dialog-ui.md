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

```python test
def test_ui_dialog_opens_and_closes(demo, page):
    trigger = demo.get_by_role("button", name="Open Dialog")
    trigger.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_have_accessible_name("Welcome to Reflex!")
    expect(dialog).to_have_accessible_description(
        "This is a dialog component. You can render anything you want in here."
    )
    expect(dialog.get_by_role("button")).to_have_text(["Close"])
    dialog.get_by_role("button", name="Close").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(trigger).to_be_focused()
    trigger.click()
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    trigger.click()
    expect(dialog).to_be_visible()
    page.mouse.click(5, 5)
    expect(page.get_by_role("dialog")).to_have_count(0)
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

```python test
def test_ui_dialog_controlled_counts_opens(demo, page):
    badge = demo.get_by_text(re.compile(r"^Opened \d+ times$"))
    expect(badge).to_have_text("Opened 0 times")
    demo.get_by_role("button", name="Open Dialog").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_have_accessible_name("Controlled")
    expect(dialog).to_have_accessible_description(
        "Its open state lives in UIDialogState."
    )
    expect(demo.get_by_text("Opened 1 times", exact=True)).to_be_attached()
    dialog.get_by_role("button", name="Close").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    demo.get_by_role("button", name="Open Dialog").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(badge).to_have_text("Opened 2 times")
```
