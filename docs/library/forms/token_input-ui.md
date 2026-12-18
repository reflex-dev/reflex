---
components:
  - rx.ui.token_input
  - rx.ui.token_input.root
  - rx.ui.token_input.editor
  - rx.ui.token_input.token
  - rx.ui.token_input.token_remove
---
```python exec
import reflex as rx
```

# Token Input

`rx.ui.token_input` renders the parts of a UI SDK token input: a text field that holds tokens beside its text, like the people mentioned in a message or the files attached to a prompt. A token moves, deletes, copies and undoes as one piece, and reads out as its label and its kind. Its styles are compiled at build time; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

The value is a list of strings and tokens. A token is a dict of its `type`, like `"mention"`, its `value`, the id it stands for, and its `label`, what it shows and reads as, with an optional `id` and a `status` of `"pending"` or `"unresolved"`. `on_value_change` and `on_submit` get the value.

```python demo exec
class UITokenInputState(rx.State):
    value: list = []
    sent: str = ""

    @rx.event
    def set_value(self, value: list):
        self.value = value

    @rx.event
    def send(self, value: list):
        self.sent = "".join(
            piece if isinstance(piece, str) else f"@{piece['value']}" for piece in value
        )


def ui_token_input_example():
    return rx.ui.flex(
        rx.ui.token_input(
            default_value=[
                "Ask ",
                {"type": "mention", "value": "ada", "label": "Ada Lovelace"},
                " to review the draft",
            ],
            placeholder="Write a message",
            submit_shortcut="enter",
            on_value_change=UITokenInputState.set_value,
            on_submit=UITokenInputState.send,
            aria_label="Message",
        ),
        rx.ui.text("Sent: ", UITokenInputState.sent, size="2"),
        direction="column",
        spacing="3",
        style={"width": "100%"},
    )
```

```python test
def test_ui_token_input_sends_text_and_tokens(demo):
    editor = demo.get_by_role("textbox", name="Message")
    sent = demo.get_by_role("paragraph")
    token = editor.locator('[data-slot="token-input-token"]')
    expect(editor).to_have_attribute("aria-placeholder", "Write a message")
    expect(token).to_have_text("Ada Lovelace")
    expect(token).to_have_attribute("data-token-type", "mention")
    expect(sent).to_have_text("Sent:")
    editor.click()
    editor.press("End")
    editor.press_sequentially(" today")
    editor.press("Enter")
    expect(sent).to_have_text("Sent: Ask @ada to review the draft today")
```

```python test
def test_ui_token_input_shift_enter_adds_a_line(demo):
    editor = demo.get_by_role("textbox", name="Message")
    editor.click()
    editor.press("End")
    editor.press("Shift+Enter")
    editor.press_sequentially("Thanks")
    editor.press("Enter")
    expect(demo.get_by_role("paragraph")).to_have_text(
        "Sent: Ask @ada to review the draft Thanks"
    )
```

Press Enter to send, or Shift+Enter for a new line. The arrow keys move past a token in one press, Backspace and Delete remove it, and Ctrl+Z (⌘Z) undoes.

## Composing the Parts

- `rx.ui.token_input.root` holds the value and the options. It renders no element, so its id, class name, styles and attributes belong to the editor: the one-call form gives every prop the root does not take to the editor.
- `rx.ui.token_input.editor` is the text people edit, a box like a text area. Its `placeholder` shows while the input is empty, and is read out through `aria-placeholder`. It takes `size` (`"1"` to `"3"`), `variant` (`"classic"`, `"surface"` or `"soft"`), `color_scheme` and `radius`, which its tokens follow.
- `rx.ui.token_input.token`, a child of the root, is how each token renders. Its children read the token through `rx.ui.token_input.token_label()`, `token_type()` and `token_value()`. Without one, a token shows its label and a cross that removes it.
- `rx.ui.token_input.token_remove` removes its token when pressed and keeps the focus in the editor. It is hidden from assistive technology: keyboard users remove a token with Backspace.

A trigger menu inside the root suggests tokens as people type a character such as `@`.

```python demo
rx.ui.token_input.root(
    rx.ui.token_input.editor(
        placeholder="Describe the change",
        size="3",
        variant="soft",
        color_scheme="violet",
    ),
    rx.ui.token_input.token(
        rx.ui.token_input.token_type(),
        ": ",
        rx.ui.token_input.token_label(),
        rx.ui.token_input.token_remove(),
    ),
    default_value=[
        "Update ",
        {"type": "file", "value": "src/routes.py", "label": "routes.py"},
        " and its tests",
    ],
    token_deletion="select",
)
```

```python test
def test_ui_token_input_composed_token_and_remove(demo):
    editor = demo.get_by_role("textbox")
    token = editor.locator('[data-slot="token-input-token"]')
    expect(editor).to_have_attribute("aria-placeholder", "Describe the change")
    expect(token).to_have_text("file: routes.py")
    expect(token).to_have_attribute("data-token-type", "file")
    editor.click()
    token.locator('[data-slot="token-input-token-remove"]').click()
    expect(token).to_have_count(0)
    expect(editor).to_be_focused()
    editor.press("ControlOrMeta+z")
    expect(token).to_have_text("file: routes.py")
```

## Options

- `submit_shortcut`: `"enter"`, with Shift+Enter for a new line, or `"mod+enter"`, with Enter for a new line. `on_submit` runs on it; without a handler, the form the input is in submits. Without a shortcut, Enter starts a new line.
- `token_deletion`: how Backspace and Delete treat a token beside the caret: `"whole"` removes it, `"select"` selects it first, and `"revert"` turns it back into its text.
- `copy`: what copying writes as plain text: `"codec"` keeps the tokens as `[@label](type:value)`, which pastes back into a token input, and `"label"` writes what people read.
- `token_description`: what a token says to screen readers besides its label, a template where `{type}`, `{value}` and `{label}` are the token's.
- `history_limit` and `history_group_delay`: how many steps of undo are kept, and how many milliseconds of pause start a new step.
- `value` or `default_value`, `disabled`, `read_only`, `required`, `name` and `form`: with a `name`, a form submits the text with the tokens written as `[@label](type:value)`.

## Styling

Each part keeps UI SDK's `data-slot`, such as `token-input-editor` and `token-input-token`, and its state attributes: `data-empty`, `data-disabled` and `data-readonly` on the editor; `data-token-type`, `data-selected`, `data-pending` and `data-unresolved` on a token.

## What Is Not Exposed

UI SDK's `controller` and `codec` take JavaScript objects and functions, which Python does not write: the input reads and writes tokens in its default format.
