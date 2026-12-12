# rx.ui.alert_dialog

Contains all the parts of the dialog.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/alert_dialog/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.alert_dialog.root` | no element: UI SDK's `AlertDialog` holds the state of its parts |   |
| `rx.ui.alert_dialog.trigger` | UI SDK's `AlertDialogTrigger` `[data-slot="alert-dialog-trigger"]` |   |
| `rx.ui.alert_dialog.content` | UI SDK's `AlertDialogContent` `[data-slot="alert-dialog-content"]` |   |
| `rx.ui.alert_dialog.title` | UI SDK's `AlertDialogTitle` |   |
| `rx.ui.alert_dialog.description` | UI SDK's `AlertDialogDescription` |   |
| `rx.ui.alert_dialog.action` | UI SDK's `AlertDialogClose` `[data-slot="alert-dialog-close"]` |   |
| `rx.ui.alert_dialog.cancel` | UI SDK's `AlertDialogClose` `[data-slot="alert-dialog-close"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.alert_dialog.root` | `bool`, `ChangeDetails` | Fired when the open state changes. |
| `on_open_auto_focus` | `rx.ui.alert_dialog.content` | nothing | Fired when the dialog is opened. |
| `on_close_auto_focus` | `rx.ui.alert_dialog.content` | nothing | Fired when the dialog is closed. |
| `on_escape_key_down` | `rx.ui.alert_dialog.content` | nothing | Fired when the escape key is pressed. |

## API Reference

### rx.ui.alert_dialog.root

Contains all the parts of the dialog.

- Renders: no element: UI SDK's `AlertDialog` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | The controlled open state of the dialog. |
| `default_open` | `bool` | The open state of the dialog when it is initially rendered. Use when you do not need to control its open state. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |

### rx.ui.alert_dialog.trigger

Wraps the control that will open the dialog.

- Renders: UI SDK's `AlertDialogTrigger` `[data-slot="alert-dialog-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AlertDialogTrigger` `[data-slot="alert-dialog-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="alert-dialog-trigger"]`
- `data-closed`: Present while the dialog is closed, including while it animates out.
- `data-disabled`: Present when the trigger is disabled.
- `data-open`: Present while the dialog is open. On a trigger, while it's open from that trigger.

### rx.ui.alert_dialog.content

Contains the content of the dialog. This component is based on the div element.

- Renders: UI SDK's `AlertDialogContent` `[data-slot="alert-dialog-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AlertDialogContent` `[data-slot="alert-dialog-content"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the content. |
| `force_mount` | `bool` | Whether to force mount the content on open. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_auto_focus` | nothing | Fired when the dialog is opened. |
| `on_close_auto_focus` | nothing | Fired when the dialog is closed. |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |

Styling hooks:

- rx.ui's own styles select it by `[data-ending-style]`.

### rx.ui.alert_dialog.title

An accessible title that is announced when the dialog is opened. This part is based on the Heading component with a pre-defined font size and leading trim on top.

- Renders: UI SDK's `AlertDialogTitle`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AlertDialogTitle`.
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

### rx.ui.alert_dialog.description

An optional accessible description that is announced when the dialog is opened. This part is based on the Text component with a pre-defined font size.

- Renders: UI SDK's `AlertDialogDescription`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AlertDialogDescription`.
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

### rx.ui.alert_dialog.action

Wraps the control that will close the dialog. This should be distinguished visually from the Cancel control.

- Renders: UI SDK's `AlertDialogClose` `[data-slot="alert-dialog-close"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AlertDialogClose` `[data-slot="alert-dialog-close"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="alert-dialog-close"]`
- `data-disabled`
- `data-pending`: Present on a Close part while its action runs.

### rx.ui.alert_dialog.cancel

Wraps the control that will close the dialog. This should be distinguished visually from the Action control.

- Renders: UI SDK's `AlertDialogClose` `[data-slot="alert-dialog-close"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `AlertDialogClose` `[data-slot="alert-dialog-close"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="alert-dialog-close"]`
- `data-disabled`
- `data-pending`: Present on a Close part while its action runs.
