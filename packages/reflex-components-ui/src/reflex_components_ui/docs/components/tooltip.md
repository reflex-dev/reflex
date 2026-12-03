# rx.ui.tooltip

Floating element that provides a control with contextual information via pointer or focus.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/tooltip/ui/

## Example

```python
rx.ui.tooltip(
    rx.ui.button("Hover over me"),
    content="This is the tooltip content.",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.tooltip` | UI SDK's `TooltipContent` `[data-slot="tooltip-content"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.tooltip` | `bool`, `ChangeDetails` | Fired when the open state changes. |
| `on_escape_key_down` | `rx.ui.tooltip` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | `rx.ui.tooltip` | nothing | Fired when the pointer is down outside the tooltip. |

## API Reference

### rx.ui.tooltip

Floating element that provides a control with contextual information via pointer or focus.

- Renders: UI SDK's `TooltipContent` `[data-slot="tooltip-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TooltipContent` `[data-slot="tooltip-content"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `content` | `str` | The content of the tooltip. |
| `default_open` | `bool` | The open state of the tooltip when it is initially rendered. Use when you do not need to control its open state. |
| `open` | `bool` | The controlled open state of the tooltip. Must be used in conjunction with `on_open_change`. |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | The preferred side of the trigger to render against when open. Will be reversed when collisions occur and `avoid_collisions` is enabled. Defaults to "top". |
| `side_offset` | `float \| int` | The distance in pixels from the trigger. Defaults to 0. |
| `align` | `"center" \| "end" \| "start"` | The preferred alignment against the trigger. May change when collisions occur. Defaults to "center". |
| `align_offset` | `float \| int` | An offset in pixels from the "start" or "end" alignment options. |
| `avoid_collisions` | `bool` | When true, overrides the side and align preferences to prevent collisions with boundary edges. Defaults to True. |
| `collision_padding` | `dict[str, float \| int] \| float \| int` | The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { "top": 20, "left": 20 }. Defaults to 0. |
| `arrow_padding` | `float \| int` | The padding between the arrow and the edges of the content. If your content has border-radius, this will prevent it from overflowing the corners. Defaults to 0. |
| `sticky` | `"always" \| "partial"` | The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless. Defaults to "partial". |
| `hide_when_detached` | `bool` | Whether to hide the content when the trigger becomes fully occluded. Defaults to False. |
| `delay_duration` | `float \| int` | Override the duration in milliseconds to customize the open delay for a specific tooltip. Default is 700. |
| `disable_hoverable_content` | `bool` | Prevents Tooltip content from remaining open when hovering. |
| `force_mount` | `bool` | Used to force mounting when more control is needed. Useful when controlling animation with React animation libraries. |
| `aria_label` | `str` | By default, screenreaders will announce the content inside the component. If this is not descriptive enough, or you have content that cannot be announced, use aria-label as a more descriptive label. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when the pointer is down outside the tooltip. |

Styling hooks:

- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`.
