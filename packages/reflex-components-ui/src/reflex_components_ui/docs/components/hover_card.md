# rx.ui.hover_card

For sighted users to preview content available behind a link.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/hover_card/ui/

## Example

```python
rx.ui.flex(
    rx.ui.text("Hover over the link to see the card:"),
    rx.ui.hover_card.root(
        rx.ui.hover_card.trigger(
            rx.ui.link(
                "@reflex_dev", href="https://github.com/reflex-dev", color_scheme="blue"
            )
        ),
        rx.ui.hover_card.content(
            rx.ui.flex(
                rx.ui.avatar(fallback="RX", radius="full"),
                rx.ui.box(
                    rx.ui.text("Reflex", size="3", weight="bold", as_="div"),
                    rx.ui.text("Web apps in pure Python.", size="2"),
                ),
                spacing="3",
            ),
        ),
    ),
    spacing="2",
    align="center",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.hover_card` | no element: UI SDK's `HoverCard` holds the state of its parts |   |
| `rx.ui.hover_card.root` | no element: UI SDK's `HoverCard` holds the state of its parts |   |
| `rx.ui.hover_card.trigger` | UI SDK's `HoverCardTrigger` `[data-slot="hover-card-trigger"]` |   |
| `rx.ui.hover_card.content` | UI SDK's `HoverCardContent` `[data-slot="hover-card-content"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.hover_card`, `rx.ui.hover_card.root` | `bool`, `ChangeDetails` | Fired when the open state changes. |

## API Reference

### rx.ui.hover_card

For sighted users to preview content available behind a link.

- Renders: no element: UI SDK's `HoverCard` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `default_open` | `bool` | The open state of the hover card when it is initially rendered. Use when you do not need to control its open state. |
| `open` | `bool` | The controlled open state of the hover card. Must be used in conjunction with onOpenChange. |
| `open_delay` | `int` | The duration from when the mouse enters the trigger until the hover card opens. |
| `close_delay` | `int` | The duration from when the mouse leaves the trigger until the hover card closes. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |

### rx.ui.hover_card.root

For sighted users to preview content available behind a link.

- Renders: no element: UI SDK's `HoverCard` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `default_open` | `bool` | The open state of the hover card when it is initially rendered. Use when you do not need to control its open state. |
| `open` | `bool` | The controlled open state of the hover card. Must be used in conjunction with onOpenChange. |
| `open_delay` | `int` | The duration from when the mouse enters the trigger until the hover card opens. |
| `close_delay` | `int` | The duration from when the mouse leaves the trigger until the hover card closes. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fired when the open state changes. |

### rx.ui.hover_card.trigger

Wraps the link that will open the hover card: it is rendered as it.

- Renders: UI SDK's `HoverCardTrigger` `[data-slot="hover-card-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `HoverCardTrigger` `[data-slot="hover-card-trigger"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="hover-card-trigger"]`
- `data-closed`: Present while the card is closed, including while it animates out.
- `data-open`: Present while the card is open. On a trigger, while it's open from that trigger.

### rx.ui.hover_card.content

Contains the content of the open hover card.

- Renders: UI SDK's `HoverCardContent` `[data-slot="hover-card-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `HoverCardContent` `[data-slot="hover-card-content"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `side` | `Responsive["top" \| "right" \| "bottom" \| "left"]` | The preferred side of the trigger to render against when open. Will be reversed when collisions occur and avoidCollisions is enabled. |
| `side_offset` | `int` | The distance in pixels from the trigger. |
| `align` | `"start" \| "center" \| "end"` | The preferred alignment against the trigger. May change when collisions occur. |
| `align_offset` | `int` | An offset in pixels from the "start" or "end" alignment options. |
| `avoid_collisions` | `bool` | Whether or not the hover card should avoid collisions with its trigger. |
| `collision_padding` | `float \| int \| dict[str, float \| int]` | The distance in pixels from the boundary edges where collision detection should occur. Accepts a number (same for all sides), or a partial padding object, for example: { top: 20, left: 20 }. |
| `sticky` | `"partial" \| "always"` | The sticky behavior on the align axis. "partial" will keep the content in the boundary as long as the trigger is at least partially in the boundary whilst "always" will keep the content in the boundary regardless |
| `hide_when_detached` | `bool` | Whether to hide the content when the trigger becomes fully occluded. |
| `size` | `Responsive["1" \| "2" \| "3"]` | Hovercard size "1" - "3" |

Styling hooks:

- Selector: `[data-slot="hover-card-content"]`
- `data-closed`: Present while the card is closed, including while it animates out.
- `data-open`: Present while the card is open. On a trigger, while it's open from that trigger.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while the card animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the card ended up, after flipping away from edges. Set on the arrow too.
- `data-align` (`start`, `center`, `end`): How the card lines up with its trigger.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`.
