# rx.ui.token_input

Holds the text and the tokens. It renders no element: its editor is the box.

Human docs, with live demos: https://reflex.dev/docs/library/forms/token_input/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.token_input` | UI SDK's `TokenInputEditor` `[data-slot="token-input-editor"]` |   |
| `rx.ui.token_input.root` | UI SDK's `TokenInput` |   |
| `rx.ui.token_input.editor` | UI SDK's `TokenInputEditor` `[data-slot="token-input-editor"]` |   |
| `rx.ui.token_input.token` | UI SDK's `TokenInputToken` `[data-slot="token-input-token"]` |   |
| `rx.ui.token_input.token_remove` | UI SDK's `TokenInputTokenRemove` `[data-slot="token-input-token-remove"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.token_input`, `rx.ui.token_input.root` | `list[Mapping[str, Any] \| str]`, `ChangeDetails` | Fired when typing, pasting, a menu, undo or a removal changes the value, with the text and the tokens. |
| `on_submit` | `rx.ui.token_input`, `rx.ui.token_input.root` | `list[Mapping[str, Any] \| str]` | Fired on the submit shortcut, unless an input method is composing or a trigger menu is open, with the text and the tokens. |

## API Reference

### rx.ui.token_input

A token input with its editor.

- Renders: UI SDK's `TokenInputEditor` `[data-slot="token-input-editor"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TokenInputEditor` `[data-slot="token-input-editor"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `Sequence[Mapping[str, Any] \| str]` | The text and the tokens, to control the input: a list of strings and of tokens, each a dict of `type` (like "mention"), `value` (the id it stands for) and `label` (what it shows and reads as), with an optional `id` and `status` ("pending" or "unresolved"). |
| `default_value` | `Sequence[Mapping[str, Any] \| str]` | The text and the tokens at first, when uncontrolled. A form reset returns to it. |
| `submit_shortcut` | `"enter" \| "mod+enter"` | Which keys submit: "enter", with Shift+Enter for a new line, or "mod+enter", with Enter for a new line. Without it, Enter starts a new line. `on_submit` runs on it, or the form the input is in submits. |
| `token_deletion` | `"revert" \| "select" \| "whole"` | How Backspace and Delete treat a token beside the caret: "whole" removes it at once, "select" selects it first and removes it on the second press, and "revert" turns it back into its text. |
| `copy` | `"codec" \| "label"` | What copying writes as plain text: "codec" keeps the tokens, as `[@label](type:value)`, through any app that pastes text; "label" writes what people read. |
| `token_description` | `str` | What a token says to screen readers besides its label, with `{type}`, `{value}` and `{label}` replaced by the token's, like "{type} {value}". |
| `history_limit` | `int` | How many steps of undo history are kept. Defaults to 100. |
| `history_group_delay` | `int` | How many milliseconds of pause in typing start a new step of undo history. Defaults to 500. |
| `disabled` | `bool` | Whether it is disabled: it cannot be focused or changed, and is not submitted. |
| `read_only` | `bool` | Whether it is read only: it stays focusable and is submitted, but cannot be changed. |
| `required` | `bool` | Whether a form will not submit while it is empty. |
| `name` | `str` | The name its text, with the tokens in the codec's format, submits under. Without one, it submits nothing. |
| `form` | `str` | The id of the form it belongs to, when it is not inside that form. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[Mapping[str, Any] \| str]`, `ChangeDetails` | Fired when typing, pasting, a menu, undo or a removal changes the value, with the text and the tokens. |
| `on_submit` | `list[Mapping[str, Any] \| str]` | Fired on the submit shortcut, unless an input method is composing or a trigger menu is open, with the text and the tokens. |

### rx.ui.token_input.root

Holds the text and the tokens. It renders no element: its editor is the box.

- Renders: UI SDK's `TokenInput`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs` → refused: passing them is an error. `on_click` → UI SDK's `TokenInput`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `Sequence[Mapping[str, Any] \| str]` | The text and the tokens, to control the input: a list of strings and of tokens, each a dict of `type` (like "mention"), `value` (the id it stands for) and `label` (what it shows and reads as), with an optional `id` and `status` ("pending" or "unresolved"). |
| `default_value` | `Sequence[Mapping[str, Any] \| str]` | The text and the tokens at first, when uncontrolled. A form reset returns to it. |
| `submit_shortcut` | `"enter" \| "mod+enter"` | Which keys submit: "enter", with Shift+Enter for a new line, or "mod+enter", with Enter for a new line. Without it, Enter starts a new line. `on_submit` runs on it, or the form the input is in submits. |
| `token_deletion` | `"revert" \| "select" \| "whole"` | How Backspace and Delete treat a token beside the caret: "whole" removes it at once, "select" selects it first and removes it on the second press, and "revert" turns it back into its text. |
| `copy` | `"codec" \| "label"` | What copying writes as plain text: "codec" keeps the tokens, as `[@label](type:value)`, through any app that pastes text; "label" writes what people read. |
| `token_description` | `str` | What a token says to screen readers besides its label, with `{type}`, `{value}` and `{label}` replaced by the token's, like "{type} {value}". |
| `history_limit` | `int` | How many steps of undo history are kept. Defaults to 100. |
| `history_group_delay` | `int` | How many milliseconds of pause in typing start a new step of undo history. Defaults to 500. |
| `disabled` | `bool` | Whether it is disabled: it cannot be focused or changed, and is not submitted. |
| `read_only` | `bool` | Whether it is read only: it stays focusable and is submitted, but cannot be changed. |
| `required` | `bool` | Whether a form will not submit while it is empty. |
| `name` | `str` | The name its text, with the tokens in the codec's format, submits under. Without one, it submits nothing. |
| `form` | `str` | The id of the form it belongs to, when it is not inside that form. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `list[Mapping[str, Any] \| str]`, `ChangeDetails` | Fired when typing, pasting, a menu, undo or a removal changes the value, with the text and the tokens. |
| `on_submit` | `list[Mapping[str, Any] \| str]` | Fired on the submit shortcut, unless an input method is composing or a trigger menu is open, with the text and the tokens. |

### rx.ui.token_input.editor

The text people edit, with the tokens in it: a box like a text area.

- Renders: UI SDK's `TokenInputEditor` `[data-slot="token-input-editor"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TokenInputEditor` `[data-slot="token-input-editor"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the box, its text and its tokens: "1" \| "2" \| "3". |
| `variant` | `"classic" \| "soft" \| "surface"` | The variant of the box: "classic" \| "surface" \| "soft". |
| `color_scheme` | `AccentColor` | The accent color of the box of a soft editor, and of the tokens. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the box and the tokens: "none" \| "small" \| "medium" \| "large" \| "full". |
| `placeholder` | `str` | The text shown while the input is empty, read out through `aria-placeholder`. |

Styling hooks:

- Selector: `[data-slot="token-input-editor"]`
- `data-empty`: Present while the input holds nothing. Show the placeholder with it.
- `data-disabled`: Present when the input is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the input is read-only.
- rx.ui's own styles select it by `[data-disabled]`, `:focus`, `[data-empty]`, `[data-readonly]`.

### rx.ui.token_input.token

How each token renders: a child of the root, which it renders once for each token.

- Renders: UI SDK's `TokenInputToken` `[data-slot="token-input-token"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TokenInputToken` `[data-slot="token-input-token"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="token-input-token"]`
- `data-token-type` (`file`): The token's type, like `file` or `mention`. Also on its host.
- `data-pending`: Present while the token loads. Also on its host.
- `data-disabled`: Present when the input is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the input is read-only.
- `data-slot`
- `data-selected`: Present while the token is in the selection, or selected for removal. Also on its host.
- `data-unresolved`: Present while the token needs the user, like an ambiguous mention. Also on its host.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `[data-unresolved]`, `[data-pending]`.

### rx.ui.token_input.token_remove

Removes its token when pressed. Keyboard users remove a token with Backspace.

- Renders: UI SDK's `TokenInputTokenRemove` `[data-slot="token-input-token-remove"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TokenInputTokenRemove` `[data-slot="token-input-token-remove"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="token-input-token-remove"]`
- `data-disabled`: Present when the input is disabled, by its own prop, a field or a `<fieldset>`.
- `data-readonly`: Present when the input is read-only.
- rx.ui's own styles select it by `[data-disabled]`, `[data-readonly]`, `:hover`.
