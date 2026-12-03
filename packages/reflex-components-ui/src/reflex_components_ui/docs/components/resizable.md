# rx.ui.resizable

The group: lays its panels out along its orientation.

Human docs, with live demos: https://reflex.dev/docs/library/layout/resizable/ui/

## Example

```python
rx.ui.resizable.root(
    rx.ui.resizable.panel(
        rx.ui.text("Files", weight="medium"),
        default_size=35,
        min_size=20,
        padding="12px",
    ),
    rx.ui.resizable.handle(aria_label="Resize files"),
    rx.ui.resizable.panel(
        rx.ui.text("page.py", weight="medium"),
        default_size=65,
        min_size=40,
        padding="12px",
    ),
    variant="surface",
    height="160px",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.resizable` | UI SDK's `Resizable` `[data-slot="resizable"]` |   |
| `rx.ui.resizable.root` | UI SDK's `Resizable` `[data-slot="resizable"]` |   |
| `rx.ui.resizable.panel` | UI SDK's `ResizablePanel` `[data-slot="resizable-panel"]` |   |
| `rx.ui.resizable.handle` | UI SDK's `ResizableHandle` `[data-slot="resizable-handle"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_layout_change` | `rx.ui.resizable`, `rx.ui.resizable.root` | `list[float]`, `ChangeDetails` | Fired while the layout changes, on every frame of a drag and every key, with each panel's size in percent. |
| `on_layout_commit` | `rx.ui.resizable`, `rx.ui.resizable.root` | `list[float]`, `ChangeDetails` | Fired once an interaction that changed the layout ends, with each panel's size in percent. For saving. |

## API Reference

### rx.ui.resizable

The group: lays its panels out along its orientation.

- Renders: UI SDK's `Resizable` `[data-slot="resizable"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Resizable` `[data-slot="resizable"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `layout` | `Sequence[float]` | Each panel's size in percent, in panel order, like [25, 75]. Pass it with on_layout_change to control the group. |
| `default_layout` | `Sequence[float]` | The layout at first, when uncontrolled. A panel's own default_size is what a server renders. |
| `orientation` | `"horizontal" \| "vertical"` | The direction panels are laid out in: "horizontal" side by side, "vertical" stacked. |
| `disabled` | `bool` | Stops every handle: no drags, no keys, and handles leave the tab order. |
| `step` | `float` | How far an arrow key moves a handle, in percent. |
| `large_step` | `float` | How far Shift with an arrow key moves a handle, in percent. |
| `auto_save_id` | `str` | Saves the layout in local storage when an interaction completes, and restores it on the next visit, under this key. |
| `variant` | `"ghost" \| "surface"` | The look: "ghost" (no surface) or "surface" (a bordered card). |
| `color_scheme` | `AccentColor` | The accent color of a handle that is moved, hovered or focused. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_layout_change` | `list[float]`, `ChangeDetails` | Fired while the layout changes, on every frame of a drag and every key, with each panel's size in percent. |
| `on_layout_commit` | `list[float]`, `ChangeDetails` | Fired once an interaction that changed the layout ends, with each panel's size in percent. For saving. |

Styling hooks:

- Selector: `[data-slot="resizable"]`
- `data-orientation` (`horizontal`, `vertical`): The group's direction, on every part. A handle's own `aria-orientation` is the other one, since it runs across the group.
- `data-disabled`: Present when the group, or this handle, is disabled.
- `data-dragging`: Present while a handle of the group is being dragged.

### rx.ui.resizable.root

The group: lays its panels out along its orientation.

- Renders: UI SDK's `Resizable` `[data-slot="resizable"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Resizable` `[data-slot="resizable"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `layout` | `Sequence[float]` | Each panel's size in percent, in panel order, like [25, 75]. Pass it with on_layout_change to control the group. |
| `default_layout` | `Sequence[float]` | The layout at first, when uncontrolled. A panel's own default_size is what a server renders. |
| `orientation` | `"horizontal" \| "vertical"` | The direction panels are laid out in: "horizontal" side by side, "vertical" stacked. |
| `disabled` | `bool` | Stops every handle: no drags, no keys, and handles leave the tab order. |
| `step` | `float` | How far an arrow key moves a handle, in percent. |
| `large_step` | `float` | How far Shift with an arrow key moves a handle, in percent. |
| `auto_save_id` | `str` | Saves the layout in local storage when an interaction completes, and restores it on the next visit, under this key. |
| `variant` | `"ghost" \| "surface"` | The look: "ghost" (no surface) or "surface" (a bordered card). |
| `color_scheme` | `AccentColor` | The accent color of a handle that is moved, hovered or focused. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_layout_change` | `list[float]`, `ChangeDetails` | Fired while the layout changes, on every frame of a drag and every key, with each panel's size in percent. |
| `on_layout_commit` | `list[float]`, `ChangeDetails` | Fired once an interaction that changed the layout ends, with each panel's size in percent. For saving. |

Styling hooks:

- Selector: `[data-slot="resizable"]`
- `data-orientation` (`horizontal`, `vertical`): The group's direction, on every part. A handle's own `aria-orientation` is the other one, since it runs across the group.
- `data-disabled`: Present when the group, or this handle, is disabled.
- `data-dragging`: Present while a handle of the group is being dragged.

### rx.ui.resizable.panel

A panel, whose share of the group is ``--resizable-panel-size``.

- Renders: UI SDK's `ResizablePanel` `[data-slot="resizable-panel"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ResizablePanel` `[data-slot="resizable-panel"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `default_size` | `float \| str` | Where the panel starts, in percent or with a unit, like 30 or "240px". Without one, panels share what is left evenly. |
| `min_size` | `float \| str` | The smallest the panel gets while open, in percent or with a unit. |
| `max_size` | `float \| str` | The largest the panel gets, in percent or with a unit. |
| `collapsible` | `bool` | Lets the panel collapse below its minimum to collapsed_size: by dragging past half the way there, or with Enter or a double-click on its handle. |
| `collapsed_size` | `float \| str` | The size a collapsible panel collapses to. At 0, its content leaves the tab order and the accessibility tree. |

Styling hooks:

- Selector: `[data-slot="resizable-panel"]`
- `data-orientation` (`horizontal`, `vertical`): The group's direction, on every part. A handle's own `aria-orientation` is the other one, since it runs across the group.
- `data-collapsed`: Present while a collapsible panel is collapsed.

### rx.ui.resizable.handle

The handle between two panels: a focusable separator to drag or move with the arrow keys.

- Renders: UI SDK's `ResizableHandle` `[data-slot="resizable-handle"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `ResizableHandle` `[data-slot="resizable-handle"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `disabled` | `bool` | Stops this handle: no drags and no keys, and it leaves the tab order. |

Styling hooks:

- Selector: `[data-slot="resizable-handle"]`
- `data-orientation` (`horizontal`, `vertical`): The group's direction, on every part. A handle's own `aria-orientation` is the other one, since it runs across the group.
- `data-disabled`: Present when the group, or this handle, is disabled.
- `data-dragging`: Present while this handle is being dragged.
- `data-hovering`: Present while the pointer is over the handle or within its hit area, which reaches past the handle itself.
- rx.ui's own styles select it by `[data-orientation='vertical']`, `[data-hovering]`, `[data-dragging]`, `:focus-visible`, `[data-disabled]`.
