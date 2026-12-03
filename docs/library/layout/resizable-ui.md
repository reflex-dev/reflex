---
components:
  - rx.ui.resizable.root
  - rx.ui.resizable.panel
  - rx.ui.resizable.handle
---
```python exec
import reflex as rx
```

# Resizable

`rx.ui.resizable` lets people size the panes of a layout, like a file list beside an editor, by dragging the handle between them or with the keyboard. It renders the parts of a UI SDK resizable group, whose styles are compiled at build time: UI SDK lays the panels out, moves a handle with the pointer and the arrow keys, collapses a panel on Enter or a double-click on its handle, says each handle's place with the ARIA of a window splitter and can save the layout across visits. [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.resizable.root` | a `div` | Lays its panels out along its `orientation`, and holds the layout. |
| `rx.ui.resizable.panel` | a `div` | A pane, whose size is a percentage of the space the panels share. |
| `rx.ui.resizable.handle` | a `div` with the role `separator` | Goes between two panels: drag it, or focus it and use the arrow keys. Name it with `aria_label`. |

## Basic Example

Give the group a size: the panels share it.

```python demo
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

## Vertical and Nested

`orientation="vertical"` stacks the panels. A group can sit inside a panel, like an editor above a terminal.

```python demo
rx.ui.resizable.root(
    rx.ui.resizable.panel(rx.ui.text("Files"), default_size=30, padding="12px"),
    rx.ui.resizable.handle(aria_label="Resize files"),
    rx.ui.resizable.panel(
        rx.ui.resizable.root(
            rx.ui.resizable.panel(
                rx.ui.text("Editor"), default_size=60, padding="12px"
            ),
            rx.ui.resizable.handle(aria_label="Resize editor"),
            rx.ui.resizable.panel(
                rx.ui.text("Terminal"), default_size=40, padding="12px"
            ),
            orientation="vertical",
        ),
        default_size=70,
    ),
    variant="surface",
    height="220px",
)
```

## Collapsible Panels

`collapsible` lets a panel collapse below its `min_size` to its `collapsed_size`: by dragging past half the way there, or with Enter or a double-click on its handle.

```python demo
rx.ui.resizable.root(
    rx.ui.resizable.panel(
        rx.ui.text("Sidebar"),
        default_size=25,
        min_size=15,
        collapsible=True,
        collapsed_size=0,
        padding="12px",
    ),
    rx.ui.resizable.handle(aria_label="Resize sidebar"),
    rx.ui.resizable.panel(rx.ui.text("Content"), padding="12px"),
    variant="surface",
    height="140px",
)
```

## Saving the Layout

`on_layout_commit` fires once a drag or a key press ends, with each panel's size in percent: save it there. `on_layout_change` fires on every frame of a drag, so a handler of the backend on it sends an event each frame; bind `layout` and `on_layout_change` only when the page must follow a drag as it happens. `auto_save_id` saves the layout in the browser on its own instead, and restores it on the next visit.

```python demo exec
class UIResizableState(rx.State):
    layout: list[float] = [40, 60]

    @rx.event
    def save_layout(self, layout: list[float]):
        self.layout = layout


def ui_saved_resizable():
    return rx.ui.flex(
        rx.ui.text("Saved: ", rx.ui.code(UIResizableState.layout.to_string())),
        rx.ui.resizable.root(
            rx.ui.resizable.panel(rx.ui.text("Left"), min_size=20, padding="12px"),
            rx.ui.resizable.handle(aria_label="Resize left"),
            rx.ui.resizable.panel(rx.ui.text("Right"), min_size=20, padding="12px"),
            default_layout=[40, 60],
            on_layout_commit=UIResizableState.save_layout,
            step=10,
            variant="surface",
            height="120px",
        ),
        direction="column",
        spacing="3",
    )
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `layout` | root | `list[float]` | Each panel's size in percent, in panel order, with `on_layout_change`. |
| `default_layout` | root | `list[float]` | The layout at first. A panel's own `default_size` is what the server renders. |
| `orientation` | root | `"horizontal"`, `"vertical"` | Side by side, or stacked. |
| `disabled` | root, handle | `bool` | Stops the handles: no drags, no keys, and they leave the tab order. |
| `step` | root | `float` | How far an arrow key moves a handle, in percent. |
| `large_step` | root | `float` | How far Shift with an arrow key moves a handle, in percent. |
| `auto_save_id` | root | `str` | Saves the layout under this key and restores it on the next visit. Give panels an `id`. |
| `variant` | root | `"ghost"`, `"surface"` | No surface, or a bordered card. |
| `color_scheme` | root | an accent color | The color of a handle that is moved, hovered or focused. |
| `default_size` | panel | `float` or `str` | Where the panel starts, in percent or with a unit, like `30` or `"240px"`. |
| `min_size`, `max_size` | panel | `float` or `str` | The smallest and largest the panel gets. |
| `collapsible` | panel | `bool` | Lets the panel collapse below its minimum. |
| `collapsed_size` | panel | `float` or `str` | The size a collapsed panel has. At 0, its content leaves the tab order. |

| Event | On | Receives |
| --- | --- | --- |
| `on_layout_change` | root | each panel's size in percent, on every frame of a drag and every key |
| `on_layout_commit` | root | each panel's size in percent, once the interaction ends |

## Styling

Each part keeps UI SDK's `data-slot` (`resizable`, `resizable-panel`, `resizable-handle`) and its state attributes: `data-orientation` on every part, `data-disabled` and `data-dragging` on the group and a handle, `data-hovering` on a handle under the pointer and `data-collapsed` on a collapsed panel. A panel's share of the group is `--resizable-panel-size`.

```python demo
rx.ui.resizable.root(
    rx.ui.resizable.panel(rx.ui.text("Left"), padding="12px"),
    rx.ui.resizable.handle(
        aria_label="Resize",
        style={"width": "4px", "background_color": rx.ui.tokens.accent.a[5]},
    ),
    rx.ui.resizable.panel(rx.ui.text("Right"), padding="12px"),
    variant="surface",
    height="100px",
)
```
