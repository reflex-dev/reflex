---
components:
  - rx.ui.shortcuts.shortcut
  - rx.ui.shortcuts.hint
  - rx.ui.shortcuts.scope
---
```python exec
import reflex as rx
```

# Shortcuts

`rx.ui.shortcuts` binds keyboard shortcuts to event handlers through UI SDK's `useShortcut`, and shows their keys as the user's platform writes them. UI SDK matches the keys, leaves plain keys to a text field, pauses page shortcuts while a modal is open, lets the shortcuts of the topmost popup win and unregisters each one when it leaves the page. [rx.ui](/rx-ui/overview/) covers installing the package.

Keys are joined with `+`, like `"mod+k"`, `"shift+?"` or `"escape"`. `mod` is Command on Apple platforms and Control elsewhere.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.shortcuts({...})` | nothing | Binds each keys to its event handler. |
| `rx.ui.shortcuts.shortcut` | nothing | One shortcut, with its options. |
| `rx.ui.shortcuts.hint` | a `kbd` | The keys as this platform writes them, like `⌘S` or `Ctrl+S`, with their `aria-keyshortcuts`. |
| `rx.ui.shortcuts.scope` | nothing | Turns a named scope of shortcuts on while it is active. |

## Basic Example

```python demo exec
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

```python test
def test_ui_shortcuts_keys_and_hint(demo, page):
    status = demo.locator("p")
    expect(status).to_have_text("Press N, or the keys to save.")
    hint = demo.locator("kbd")
    expect(hint).to_have_text("\u2066Ctrl+S\u2069")
    expect(hint).to_have_attribute("aria-keyshortcuts", "Control+S")
    page.keyboard.press("n")
    expect(status).to_have_text("Note created")
    page.keyboard.press("Control+s")
    expect(status).to_have_text("Saved")
```

## Options

```python
rx.ui.shortcuts.shortcut(
    keys="escape",
    on_press=State.clear,
    description="Clear the note",
    scope="note",
    allow_in_input=True,
)
```

A handler that takes arguments gets the key that was pressed and the modifiers held, as `on_key_down` does.

## Scopes

A shortcut with a `scope` runs only while that scope is on. `rx.ui.shortcuts.scope` turns it on while `active` is true and it is in the page, such as while a note is being edited:

```python
(
    rx.ui.text_area(
        on_focus=State.set_editing(True),
        on_blur=State.set_editing(False),
    ),
)
(rx.ui.shortcuts.scope(name="note", active=State.editing),)
(rx.ui.shortcuts.shortcut(keys="mod+enter", on_press=State.save, scope="note"),)
```

## Inside a Popup

Page shortcuts pause while a modal is open. `layer_id` names an element inside a popup, such as a dialog's content: the shortcut belongs to that popup and runs only while it is open.

```python
rx.ui.dialog.content(
    rx.ui.shortcuts.shortcut(keys="mod+enter", on_press=State.save, layer_id="editor"),
    id="editor",
)
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `keys` | shortcut, hint | `str` | The keys. |
| `description` | shortcut | `str` | What it does, for a help screen. |
| `scope` | shortcut | `str` | The scope it runs in. |
| `allow_in_input` | shortcut | `bool` | Run while the focus is in a text field. Shortcuts with Command, Control or Option always do. |
| `repeat` | shortcut | `bool` | Run again while the keys are held. |
| `disabled` | shortcut | `bool` | Turn it off; UI SDK checks it on each press. |
| `layer_id` | shortcut | `str` | The id of an element inside the popup it belongs to. |
| `name` | scope | `str` | The scope. |
| `active` | scope | `bool` | Whether it is on, true by default. |

| Event | On | Receives |
| --- | --- | --- |
| `on_press` | shortcut | the key, and the modifiers held |
