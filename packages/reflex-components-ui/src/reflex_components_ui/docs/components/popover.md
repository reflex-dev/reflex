# rx.ui.popover

Floating element for displaying rich content, triggered by a button.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/popover/ui/

## Example

```python
rx.ui.popover.root(
    rx.ui.popover.trigger(rx.ui.button("Comment", variant="soft")),
    rx.ui.popover.content(
        rx.ui.flex(
            rx.ui.text_area(placeholder="Write your comment..."),
            rx.ui.flex(
                rx.ui.popover.close(rx.ui.button("Comment", size="1")),
                justify="end",
            ),
            direction="column",
            spacing="3",
        ),
        style={"width": "300px"},
    ),
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.popover.root` | no element: UI SDK's `Popover` holds the state of its parts |   |
| `rx.ui.popover.trigger` | UI SDK's `PopoverTrigger` `[data-slot="popover-trigger"]` |   |
| `rx.ui.popover.content` | UI SDK's `PopoverContent` `[data-slot="popover-content"]` |   |
| `rx.ui.popover.close` | UI SDK's `PopoverClose` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.popover.root` | `bool`, `ChangeDetails` | Fired when the open state changes. |
| `on_open_auto_focus` | `rx.ui.popover.content` | nothing | Fired when the dialog is opened. |
| `on_close_auto_focus` | `rx.ui.popover.content` | nothing | Fired when the dialog is closed. |
| `on_escape_key_down` | `rx.ui.popover.content` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | `rx.ui.popover.content` | nothing | Fired when the pointer is down outside the dialog. |
| `on_focus_outside` | `rx.ui.popover.content` | nothing | Fired when focus moves outside the dialog. |
| `on_interact_outside` | `rx.ui.popover.content` | nothing | Fired when the pointer interacts outside the dialog. |

## API Reference

### rx.ui.popover.root

Floating element for displaying rich content, triggered by a button.

- Renders: no element: UI SDK's `Popover` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `open` | `bool` | The controlled open state of the popover. |
| `modal` | `bool` | The modality of the popover. When set to true, interaction with outside elements will be disabled and only popover content will be visible to screen readers. |
| `default_open` | `bool` | The open state of the popover when it is initially rendered. Use when you do not need to control its open state. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |

### rx.ui.popover.trigger

Wraps the control that will open the popover.

- Renders: UI SDK's `PopoverTrigger` `[data-slot="popover-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PopoverTrigger` `[data-slot="popover-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="popover-trigger"]`
- `data-closed`: Present while the popover is closed, including while it animates out.
- `data-disabled`: Present when the trigger is disabled.
- `data-open`: Present while the popover is open. On a trigger, while it's open from that trigger.

### rx.ui.popover.content

Contains content to be rendered in the open popover.

- Renders: UI SDK's `PopoverContent` `[data-slot="popover-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PopoverContent` `[data-slot="popover-content"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | Size of the button: "1" \| "2" \| "3" \| "4" |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | The preferred side of the anchor to render against when open. Will be reversed when collisions occur and avoidCollisions is enabled. |
| `side_offset` | `int` | The distance in pixels from the anchor. |
| `align` | `"center" \| "end" \| "start"` | The preferred alignment against the anchor. May change when collisions occur. |
| `align_offset` | `int` | The vertical distance in pixels from the anchor. |
| `avoid_collisions` | `bool` | When true, overrides the side andalign preferences to prevent collisions with boundary edges. |
| `collision_padding` | `dict[str, float \| int] \| float \| int` | The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { "top": 20, "left": 20 }. Defaults to 0. |
| `sticky` | `"always" \| "partial"` | The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial". |
| `hide_when_detached` | `bool` | Whether to hide the content when the trigger becomes fully occluded. Defaults to False. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_auto_focus` | nothing | Fired when the dialog is opened. |
| `on_close_auto_focus` | nothing | Fired when the dialog is closed. |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when the pointer is down outside the dialog. |
| `on_focus_outside` | nothing | Fired when focus moves outside the dialog. |
| `on_interact_outside` | nothing | Fired when the pointer interacts outside the dialog. |

Styling hooks:

- Selector: `[data-slot="popover-content"]`
- `data-closed`: Present while the popover is closed, including while it animates out.
- `data-presentation` (`popover`, `sheet`): How the popover presents this time it's open.
- `data-open`: Present while the popover is open. On a trigger, while it's open from that trigger.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while the popover animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the popover ended up, after flipping away from edges. Set on the arrow too.
- `data-align` (`start`, `center`, `end`): How the popover lines up with its trigger.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`.

### rx.ui.popover.close

Wraps the control that will close the popover.

- Renders: UI SDK's `PopoverClose`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PopoverClose`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
