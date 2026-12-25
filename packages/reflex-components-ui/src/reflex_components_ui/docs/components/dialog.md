# rx.ui.dialog

Root component for Dialog.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/dialog/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.dialog` | no element: UI SDK's `Dialog` holds the state of its parts |   |
| `rx.ui.dialog.root` | no element: UI SDK's `Dialog` holds the state of its parts |   |
| `rx.ui.dialog.trigger` | UI SDK's `DialogTrigger` `[data-slot="dialog-trigger"]` |   |
| `rx.ui.dialog.title` | UI SDK's `DialogTitle` |   |
| `rx.ui.dialog.content` | UI SDK's `DialogContent` `[data-slot="dialog-content"]` |   |
| `rx.ui.dialog.description` | UI SDK's `DialogDescription` |   |
| `rx.ui.dialog.close` | UI SDK's `DialogClose` `[data-slot="dialog-close"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.dialog`, `rx.ui.dialog.root` | `bool`, `ChangeDetails` | Fired when the open state changes. |
| `on_open_auto_focus` | `rx.ui.dialog.content` | nothing | Fired when the dialog is opened. |
| `on_close_auto_focus` | `rx.ui.dialog.content` | nothing | Fired when the dialog is closed. |
| `on_escape_key_down` | `rx.ui.dialog.content` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | `rx.ui.dialog.content` | nothing | Fired when the pointer is down outside the dialog. |
| `on_interact_outside` | `rx.ui.dialog.content` | nothing | Fired when the pointer interacts outside the dialog. |

## API Reference

### rx.ui.dialog

Root component for Dialog.

- Renders: no element: UI SDK's `Dialog` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | The controlled open state of the dialog. |
| `default_open` | `bool` | The open state of the dialog when it is initially rendered. Use when you do not need to control its open state. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |

### rx.ui.dialog.root

Root component for Dialog.

- Renders: no element: UI SDK's `Dialog` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | The controlled open state of the dialog. |
| `default_open` | `bool` | The open state of the dialog when it is initially rendered. Use when you do not need to control its open state. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |

### rx.ui.dialog.trigger

Trigger an action or event, to open a Dialog modal.

- Renders: UI SDK's `DialogTrigger` `[data-slot="dialog-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DialogTrigger` `[data-slot="dialog-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="dialog-trigger"]`
- `data-closed`: Present while the dialog is closed, including while it animates out.
- `data-disabled`: Present when the trigger is disabled.
- `data-open`: Present while the dialog is open. On a trigger, while it's open from that trigger.

### rx.ui.dialog.title

Title component to display inside a Dialog modal.

- Renders: UI SDK's `DialogTitle`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DialogTitle`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Text size: "1" - "9" |
| `weight` | `Responsive["bold" \| "light" \| "medium" \| "regular"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `align` | `Responsive["center" \| "left" \| "right"]` | Alignment of text in element: "left" \| "center" \| "right" |
| `trim` | `Responsive["both" \| "end" \| "normal" \| "start"]` | Removes the leading trim space: "normal" \| "start" \| "end" \| "both" |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the Theme. |
| `high_contrast` | `bool` | Whether to render the text with higher contrast color |

### rx.ui.dialog.content

Content component to display inside a Dialog modal.

- Renders: UI SDK's `DialogContent` `[data-slot="dialog-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DialogContent` `[data-slot="dialog-content"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | DialogContent size "1" - "4" |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_auto_focus` | nothing | Fired when the dialog is opened. |
| `on_close_auto_focus` | nothing | Fired when the dialog is closed. |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when the pointer is down outside the dialog. |
| `on_interact_outside` | nothing | Fired when the pointer interacts outside the dialog. |

Styling hooks:

- rx.ui's own styles select it by `[data-ending-style]`.

### rx.ui.dialog.description

Description component to display inside a Dialog modal.

- Renders: UI SDK's `DialogDescription`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DialogDescription`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `truncate` | `bool` | Whether to cut the text off at the end of one line, with an ellipsis |
| `wrap` | `Responsive["balance" \| "nowrap" \| "pretty" \| "wrap"]` | How the text wraps: "wrap" \| "nowrap" \| "pretty" \| "balance" |
| `size` | `Responsive["1" \| "2" \| "3" \| "4" \| "5" \| "6" \| "7" \| "8" \| "9"]` | Text size: "1" - "9" |
| `weight` | `Responsive["bold" \| "light" \| "medium" \| "regular"]` | Thickness of text: "light" \| "regular" \| "medium" \| "bold" |
| `align` | `Responsive["center" \| "left" \| "right"]` | Alignment of text in element: "left" \| "center" \| "right" |
| `trim` | `Responsive["both" \| "end" \| "normal" \| "start"]` | Removes the leading trim space: "normal" \| "start" \| "end" \| "both" |
| `color_scheme` | `AccentColor` | Overrides the accent color inherited from the Theme. |
| `high_contrast` | `bool` | Whether to render the text with higher contrast color |

Styling hooks:

- rx.ui's own styles select it by `:active`.

### rx.ui.dialog.close

Close button component to close an open Dialog modal.

- Renders: UI SDK's `DialogClose` `[data-slot="dialog-close"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DialogClose` `[data-slot="dialog-close"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="dialog-close"]`
- `data-disabled`
- `data-pending`: Present on a Close part while its action runs.
