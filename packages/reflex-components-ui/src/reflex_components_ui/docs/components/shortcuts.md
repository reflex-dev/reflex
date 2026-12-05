# rx.ui.shortcuts

Runs an event handler when its keys are pressed, while it is in the page.

Human docs, with live demos: https://reflex.dev/docs/library/other/shortcuts/ui/

## Example

```python
class UIShortcutState(rx.State):
    status: str = "Press N, or the keys to save."

    @rx.event
    def new_note(self):
        self.status = "Note created"

    @rx.event
    def save(self):
        self.status = "Saved"


def ui_shortcuts():
    return rx.ui.flex(
        rx.ui.shortcuts({"n": UIShortcutState.new_note, "mod+s": UIShortcutState.save}),
        rx.ui.flex(
            rx.ui.button("Save", on_click=UIShortcutState.save),
            rx.ui.shortcuts.hint(keys="mod+s"),
            align="center",
            spacing="2",
        ),
        rx.ui.text(UIShortcutState.status),
        direction="column",
        spacing="2",
    )
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.shortcuts.shortcut` | no element: what it is given reaches none |   |
| `rx.ui.shortcuts.hint` | `<kbd>` |   |
| `rx.ui.shortcuts.scope` | no element: what it is given reaches none |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_press` | `rx.ui.shortcuts.shortcut` | `str`, `KeyInputInfo` | Fired when the keys are pressed, with the key and the modifiers held. |

## API Reference

### rx.ui.shortcuts.shortcut

Runs an event handler when its keys are pressed, while it is in the page.

- Renders: no element: what it is given reaches none.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `keys` | `str` | The keys, joined with "+", like "mod+k", "shift+?" or "escape". mod is Command on Apple platforms and Control elsewhere. |
| `description` | `str` | What the shortcut does, for a help screen that lists the shortcuts. |
| `scope` | `str` | A named scope, like "editor": the shortcut runs only while rx.ui.shortcuts.scope turns it on. |
| `allow_in_input` | `bool` | Whether it runs while focus is in a text field. Shortcuts with Command, Control or Option always do. |
| `repeat` | `bool` | Whether it runs again while the keys are held down, like j moving through a list. |
| `disabled` | `bool` | Whether the shortcut is off: UI SDK checks it each time the keys are pressed. |
| `layer_id` | `str` | The id of an element inside a popup, such as a dialog's content: the shortcut belongs to that popup, and runs only while it is open, over a modal too. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_press` | `str`, `KeyInputInfo` | Fired when the keys are pressed, with the key and the modifiers held. |

### rx.ui.shortcuts.hint

The keys of a shortcut as this platform writes them, like ⌘S or Ctrl+S.

- Renders: `<kbd>`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → `<kbd>`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `keys` | `str` | The keys, as a shortcut takes them, like "mod+s". |

### rx.ui.shortcuts.scope

Turns a named scope of shortcuts on while it is active and in the page.

- Renders: no element: what it is given reaches none.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `name` | `str` | The scope, as the shortcuts that run in it name it. |
| `active` | `bool` | Whether the scope is on. It turns off when the element leaves the page. |
