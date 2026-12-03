# rx.ui.drawer

The Root component of a Drawer, contains all parts of a drawer.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/drawer/ui/

## Example

```python
rx.ui.drawer.root(
    rx.ui.drawer.trigger(rx.ui.button("Open Drawer")),
    rx.ui.drawer.overlay(),
    rx.ui.drawer.portal(
        rx.ui.drawer.content(
            rx.ui.flex(
                rx.ui.drawer.title("Settings"),
                rx.ui.drawer.description("A drawer from the right edge."),
                rx.ui.drawer.close(rx.ui.button("Close", variant="soft")),
                direction="column",
                spacing="3",
                align="start",
            ),
            style={
                "top": "auto",
                "right": "auto",
                "height": "100%",
                "width": "20em",
                "padding": "2em",
                "background_color": rx.ui.tokens.color.panel_solid,
            },
        ),
    ),
    direction="right",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.drawer` | no element: UI SDK's `Drawer` holds the state of its parts |   |
| `rx.ui.drawer.root` | no element: UI SDK's `Drawer` holds the state of its parts |   |
| `rx.ui.drawer.trigger` | UI SDK's `DrawerTrigger` `[data-slot="drawer-trigger"]` |   |
| `rx.ui.drawer.portal` | no element: what it is given reaches none |   |
| `rx.ui.drawer.content` | UI SDK's `DrawerContent` `[data-slot="drawer-content"]` |   |
| `rx.ui.drawer.overlay` | UI SDK's `DrawerBackdrop` `[data-slot="drawer-backdrop"]` |   |
| `rx.ui.drawer.close` | UI SDK's `DrawerClose` `[data-slot="drawer-close"]` |   |
| `rx.ui.drawer.title` | UI SDK's `DrawerTitle` |   |
| `rx.ui.drawer.description` | UI SDK's `DrawerDescription` |   |
| `rx.ui.drawer.handle` | UI SDK's `DrawerHandle` `[data-slot="drawer-handle"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_open_change` | `rx.ui.drawer`, `rx.ui.drawer.root` | `bool`, `ChangeDetails` | Fires when the drawer is opened or closed. |
| `on_animation_end` | `rx.ui.drawer`, `rx.ui.drawer.root` | `bool` | Gets triggered after the open or close animation ends, it receives an open argument with the open state of the drawer by the time the function was triggered. |
| `on_open_auto_focus` | `rx.ui.drawer.content` | nothing | Fired when the drawer content is opened. |
| `on_close_auto_focus` | `rx.ui.drawer.content` | nothing | Fired when the drawer content is closed. |
| `on_escape_key_down` | `rx.ui.drawer.content` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | `rx.ui.drawer.content` | nothing | Fired when the pointer is down outside the drawer content. |
| `on_interact_outside` | `rx.ui.drawer.content` | nothing | Fired when interacting outside the drawer content. |

## API Reference

### rx.ui.drawer

The Root component of a Drawer, contains all parts of a drawer.

- Renders: no element: UI SDK's `Drawer` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.
- Also takes `as_child`.

| Prop | Type | Description |
| --- | --- | --- |
| `default_open` | `bool` | The open state of the drawer when it is initially rendered. Use when you do not need to control its open state. |
| `open` | `bool` | Whether the drawer is open or not. |
| `modal` | `bool` | When `False`, it allows interaction with elements outside of the drawer without closing it. Defaults to `True`. |
| `direction` | `"top" \| "right" \| "bottom" \| "left"` | Direction of the drawer. This adjusts the animations and the drag direction. Defaults to `"bottom"` |
| `dismissible` | `bool` | When `False`, dragging, clicking outside, pressing esc, etc. will not close the drawer. Use this in combination with the open prop, otherwise you won't be able to open/close the drawer. |
| `handle_only` | `bool` | When `True`, dragging will only be possible by the handle. |
| `snap_points` | `Sequence[str \| float]` | Array of numbers from 0 to 100 that corresponds to % of the screen a given snap point should take up. Should go from least visible. Also Accept px values, which doesn't take screen height into account. |
| `fade_from_index` | `int` | Index of a snapPoint from which the overlay fade should be applied. Defaults to the last snap point. |
| `scroll_lock_timeout` | `int` | Duration for which the drawer is not draggable after scrolling content inside of the drawer. Defaults to 500ms |
| `prevent_scroll_restoration` | `bool` | When `True`, it prevents scroll restoration. Defaults to `True`. |
| `should_scale_background` | `bool` | Enable background scaling, it requires container element with `vaul-drawer-wrapper` attribute to scale its background. |
| `close_threshold` | `float` | Number between 0 and 1 that determines when the drawer should be closed. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fires when the drawer is opened or closed. |
| `on_animation_end` | `bool` | Gets triggered after the open or close animation ends, it receives an open argument with the open state of the drawer by the time the function was triggered. |

### rx.ui.drawer.root

The Root component of a Drawer, contains all parts of a drawer.

- Renders: no element: UI SDK's `Drawer` holds the state of its parts.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.
- Also takes `as_child`.

| Prop | Type | Description |
| --- | --- | --- |
| `default_open` | `bool` | The open state of the drawer when it is initially rendered. Use when you do not need to control its open state. |
| `open` | `bool` | Whether the drawer is open or not. |
| `modal` | `bool` | When `False`, it allows interaction with elements outside of the drawer without closing it. Defaults to `True`. |
| `direction` | `"top" \| "right" \| "bottom" \| "left"` | Direction of the drawer. This adjusts the animations and the drag direction. Defaults to `"bottom"` |
| `dismissible` | `bool` | When `False`, dragging, clicking outside, pressing esc, etc. will not close the drawer. Use this in combination with the open prop, otherwise you won't be able to open/close the drawer. |
| `handle_only` | `bool` | When `True`, dragging will only be possible by the handle. |
| `snap_points` | `Sequence[str \| float]` | Array of numbers from 0 to 100 that corresponds to % of the screen a given snap point should take up. Should go from least visible. Also Accept px values, which doesn't take screen height into account. |
| `fade_from_index` | `int` | Index of a snapPoint from which the overlay fade should be applied. Defaults to the last snap point. |
| `scroll_lock_timeout` | `int` | Duration for which the drawer is not draggable after scrolling content inside of the drawer. Defaults to 500ms |
| `prevent_scroll_restoration` | `bool` | When `True`, it prevents scroll restoration. Defaults to `True`. |
| `should_scale_background` | `bool` | Enable background scaling, it requires container element with `vaul-drawer-wrapper` attribute to scale its background. |
| `close_threshold` | `float` | Number between 0 and 1 that determines when the drawer should be closed. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_change` | `bool`, `ChangeDetails` | Fires when the drawer is opened or closed. |
| `on_animation_end` | `bool` | Gets triggered after the open or close animation ends, it receives an open argument with the open state of the drawer by the time the function was triggered. |

### rx.ui.drawer.trigger

The button that opens the dialog.

- Renders: UI SDK's `DrawerTrigger` `[data-slot="drawer-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DrawerTrigger` `[data-slot="drawer-trigger"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="drawer-trigger"]`
- `data-closed`: Present while the drawer is closed, including while it animates out.
- `data-disabled`: Present when the trigger is disabled.
- `data-open`: Present while the drawer is open. On a trigger, while it's open from that trigger.

### rx.ui.drawer.portal

Portals your drawer into the body.

- Renders: no element: what it is given reaches none.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.
- Also takes `as_child`.

### rx.ui.drawer.content

The panel of the drawer, which UI SDK places at its edge and slides.

- Renders: UI SDK's `DrawerContent` `[data-slot="drawer-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DrawerContent` `[data-slot="drawer-content"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_open_auto_focus` | nothing | Fired when the drawer content is opened. |
| `on_close_auto_focus` | nothing | Fired when the drawer content is closed. |
| `on_escape_key_down` | nothing | Fired when the escape key is pressed. |
| `on_pointer_down_outside` | nothing | Fired when the pointer is down outside the drawer content. |
| `on_interact_outside` | nothing | Fired when interacting outside the drawer content. |

Styling hooks:

- Selector: `[data-slot="drawer-content"]`
- `data-closed`: Present while the drawer is closed, including while it animates out.
- `data-side` (`top`, `right`, `bottom`, `left`): The edge it comes from, with `start` and `end` resolved for the writing direction.
- `data-open`: Present while the drawer is open. On a trigger, while it's open from that trigger.
- `data-snap-point` (`content`, `0.2`): The snap point it rests on or is moving to, as written, like `0.5` or `content`.
- `data-interactive`: Present while it rests at or below `modalAbove`, so the page behind is usable. The backdrop lets presses through.
- `data-starting-style`: Present for the first frame. The drawer slides itself, so leave the content's translate and the backdrop's opacity alone.
- `data-ending-style`: Present while the drawer animates out.
- `data-driver` (`pointer`, `scroll-snap`): What moves it.
- `data-expanded`: Present while it rests at its largest snap point.
- `data-dragging`: Present while a finger, mouse or pen drags it.

### rx.ui.drawer.overlay

What is drawn over the page behind the drawer: UI SDK fades it.

- Renders: UI SDK's `DrawerBackdrop` `[data-slot="drawer-backdrop"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DrawerBackdrop` `[data-slot="drawer-backdrop"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="drawer-backdrop"]`
- `data-closed`: Present while the drawer is closed, including while it animates out.
- `data-open`: Present while the drawer is open. On a trigger, while it's open from that trigger.
- `data-interactive`: Present while it rests at or below `modalAbove`, so the page behind is usable. The backdrop lets presses through.
- `data-starting-style`: Present for the first frame. The drawer slides itself, so leave the content's translate and the backdrop's opacity alone.
- `data-ending-style`: Present while the drawer animates out.
- `data-dragging`: Present while a finger, mouse or pen drags it.

### rx.ui.drawer.close

A button that closes the drawer.

- Renders: UI SDK's `DrawerClose` `[data-slot="drawer-close"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DrawerClose` `[data-slot="drawer-close"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="drawer-close"]`
- `data-disabled`
- `data-pending`: Present on a Close part while its action runs.

### rx.ui.drawer.title

A title for the drawer.

- Renders: UI SDK's `DrawerTitle`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DrawerTitle`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.drawer.description

A description for the drawer.

- Renders: UI SDK's `DrawerDescription`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DrawerDescription`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.drawer.handle

The handle of the drawer: a bar, which drags it.

- Renders: UI SDK's `DrawerHandle` `[data-slot="drawer-handle"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `DrawerHandle` `[data-slot="drawer-handle"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="drawer-handle"]`
- `data-snap-point` (`content`, `0.2`): The snap point it rests on or is moving to, as written, like `0.5` or `content`.
- `data-expanded`: Present while it rests at its largest snap point.
- rx.ui's own styles select it by `:hover`, `:active`.
