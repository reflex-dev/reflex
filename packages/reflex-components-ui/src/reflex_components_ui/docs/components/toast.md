# rx.ui.toast

Places and configures the region of the app's toasts.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/toast/ui/

## Example

```python
rx.ui.flex(
    rx.ui.button(
        "Create event",
        on_click=rx.ui.toast("Event created", description="Friday at 10:00 AM"),
    ),
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.toast.root` | no element: what it is given reaches none |   |
| `rx.ui.toast.region` | no element: what it is given reaches none |   |
| `rx.ui.toast.item` | UI SDK's `Toast` `[data-slot="toast"]` |   |
| `rx.ui.toast.title` | UI SDK's `ToastTitle` |   |
| `rx.ui.toast.description` | UI SDK's `ToastDescription` |   |
| `rx.ui.toast.action` | UI SDK's `ToastAction` `[data-slot="toast-action"]` |   |
| `rx.ui.toast.close` | UI SDK's `ToastClose` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_action` | `rx.ui.toast.action` | nothing | Fired when it is pressed, instead of the toast's own action. |
| `on_action` | `rx.ui.toast.close` | nothing | Fired when it is pressed, before the toast closes. |

## API Reference

### rx.ui.toast.root

Places and configures the region of the app's toasts.

- Renders: no element: what it is given reaches none.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `side` | `"bottom" \| "top"` | The edge of the viewport the region sits on: "top" or "bottom". Swiping a toast toward it dismisses it. |
| `align` | `"center" \| "end" \| "start"` | Where along that edge: "start", "center" or "end", which follow the writing direction. |
| `max_visible` | `int` | How many toasts show at once, three by default. Older ones wait, with their timers stopped. |
| `expanded` | `bool` | Whether the stack is always expanded. Otherwise it expands while the pointer or focus is in it. |
| `shortcut` | `str` | The key that moves focus into the region and back, "F6" by default, like "alt+t". None turns it off. |
| `pending_announcement` | `str` | What screen readers hear once a toast's button has been pending for a second, in the page's language. |

Styling hooks:

- rx.ui's own styles select it by `[data-expanded]`, `[data-side='top']`, `[data-align='center']`, `[data-align='start']`, `[data-align='end']`.

### rx.ui.toast.region

Places and configures the region of the app's toasts.

- Renders: no element: what it is given reaches none.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → dropped: no element of the page gets them.

| Prop | Type | Description |
| --- | --- | --- |
| `side` | `"bottom" \| "top"` | The edge of the viewport the region sits on: "top" or "bottom". Swiping a toast toward it dismisses it. |
| `align` | `"center" \| "end" \| "start"` | Where along that edge: "start", "center" or "end", which follow the writing direction. |
| `max_visible` | `int` | How many toasts show at once, three by default. Older ones wait, with their timers stopped. |
| `expanded` | `bool` | Whether the stack is always expanded. Otherwise it expands while the pointer or focus is in it. |
| `shortcut` | `str` | The key that moves focus into the region and back, "F6" by default, like "alt+t". None turns it off. |
| `pending_announcement` | `str` | What screen readers hear once a toast's button has been pending for a second, in the page's language. |

Styling hooks:

- rx.ui's own styles select it by `[data-expanded]`, `[data-side='top']`, `[data-align='center']`, `[data-align='start']`, `[data-align='end']`.

### rx.ui.toast.item

One toast. Swipe it toward the region's side, or press Escape on it, to dismiss it.

- Renders: UI SDK's `Toast` `[data-slot="toast"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Toast` `[data-slot="toast"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `color_scheme` | `AccentColor` | The accent of the toast, which colors its icon and its action. |

Styling hooks:

- Selector: `[data-slot="toast"]`
- `data-type` (`default`, `success`, `error`, `info`, `warning`, `loading`): What the toast is about.
- `data-front`: Present on the newest toast, in front of a collapsed stack. A closing toast keeps it while it animates out.
- `data-expanded`: Present while the stack is expanded: hovered, focused, or always with `expanded`.
- `data-starting-style`: Present for a toast's first frame. Style the state you animate from.
- `data-ending-style`: Present while a toast animates out. Style the state you animate to.
- rx.ui's own styles select it by `[data-front]`, `[data-expanded]`, `[data-starting-style]`, `[data-ending-style]`, `[data-swiping]`, `:focus-visible`, `[data-type='success']`, `[data-type='error']`, `[data-type='warning']`, `[data-type='info']`, `[data-type='loading']`.

### rx.ui.toast.title

The toast's title: the toast's own when it is given no children.

- Renders: UI SDK's `ToastTitle`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToastTitle`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.toast.description

The toast's description: the toast's own when it is given no children.

- Renders: UI SDK's `ToastDescription`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToastDescription`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.toast.action

The toast's action, like Undo: its label when it has no children, a link when it has an href.

- Renders: UI SDK's `ToastAction` `[data-slot="toast-action"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToastAction` `[data-slot="toast-action"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `"1" \| "2" \| "3" \| "4"` | Button size "1" - "4". |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button. |
| `color_scheme` | `AccentColor` | Override the color of the button. |
| `high_contrast` | `bool` | Whether to render the button with higher contrast color against background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | Override the radius of the button. |
| `dismiss` | `bool` | Whether pressing it dismisses the toast. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_action` | nothing | Fired when it is pressed, instead of the toast's own action. |

Styling hooks:

- Selector: `[data-slot="toast-action"]`
- `data-pending`: Present on an action or close button while its handler's Promise runs.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.

### rx.ui.toast.close

Closes the toast, a cross when it has no children.

- Renders: UI SDK's `ToastClose`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ToastClose`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `"1" \| "2" \| "3" \| "4"` | Button size "1" - "4". |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button. |
| `color_scheme` | `AccentColor` | Override the color of the button. |
| `high_contrast` | `bool` | Whether to render the button with higher contrast color against background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | Override the radius of the button. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_action` | nothing | Fired when it is pressed, before the toast closes. |

Styling hooks:

- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.
