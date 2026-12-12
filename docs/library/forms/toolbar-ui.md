---
components:
  - rx.ui.toolbar.root
  - rx.ui.toolbar.button
  - rx.ui.toolbar.link
  - rx.ui.toolbar.input
  - rx.ui.toolbar.group
  - rx.ui.toolbar.separator
---
```python exec
import reflex as rx
```

# Toolbar

`rx.ui.toolbar` groups buttons, links and fields into one row with a single tab stop. It renders the parts of a UI SDK toolbar, whose styles are compiled at build time: UI SDK gives the row the `toolbar` role and its orientation, moves the focus between the items with the arrow keys, Home and End, remembers the item focused last, and leaves a field's caret its own keys. [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.toolbar.root` | a `div` | The row, with one tab stop. Name it with `aria_label`. It gives its `size` to the buttons and links not given one. |
| `rx.ui.toolbar.button` | a `button` | A button, drawn as `rx.ui.button` with the `"ghost"` variant by default. |
| `rx.ui.toolbar.link` | an `a` | A link, drawn as a button. With `as_child`, it renders as its child, such as an `rx.link`. |
| `rx.ui.toolbar.input` | an `input` | A text field. The arrow keys move its caret, and leave it only from the end they point at. |
| `rx.ui.toolbar.group` | a `div` | A named set of related items. Name it with `aria_label`. |
| `rx.ui.toolbar.separator` | a `div` | A line between sets, across the toolbar. |

## Basic Example

```python demo
rx.ui.toolbar.root(
    rx.ui.toolbar.group(
        rx.ui.toolbar.button("Bold"),
        rx.ui.toolbar.button("Italic"),
        rx.ui.toolbar.button("Underline"),
        aria_label="Format",
    ),
    rx.ui.toolbar.separator(),
    rx.ui.toolbar.button("Undo", color_scheme="gray"),
    rx.ui.toolbar.button("Redo", color_scheme="gray"),
    rx.ui.toolbar.separator(),
    rx.ui.toolbar.link("Help", href="#"),
    aria_label="Editor",
)
```

Press Tab to reach the toolbar, then the arrow keys to move between its items.

## Sizes and Variants

`size` is `"1"` to `"3"`, and `variant` is the panel under the items: `"surface"` (the default), `"soft"` or `"ghost"`. A button takes the `variant`, `size`, `color_scheme`, `high_contrast` and `radius` of `rx.ui.button`.

```python demo
rx.ui.flex(
    *[
        rx.ui.toolbar.root(
            rx.ui.toolbar.button("Cut"),
            rx.ui.toolbar.button("Copy"),
            rx.ui.toolbar.button("Paste", variant="soft"),
            size=size,
            variant=variant,
            aria_label=f"Clipboard {size}",
        )
        for size, variant in [("1", "surface"), ("2", "soft"), ("3", "ghost")]
    ],
    direction="column",
    align="start",
    spacing="3",
)
```

## Fields and State

`rx.ui.toolbar.input` takes the props of an input: bind it to state with `value` and `on_change`. A button runs its `on_click`.

```python demo exec
class UIToolbarState(rx.State):
    query: str = ""
    zoom: int = 100

    @rx.event
    def set_query(self, query: str):
        self.query = query

    @rx.event
    def change_zoom(self, by: int):
        self.zoom = max(10, self.zoom + by)


def ui_toolbar_state():
    return rx.ui.flex(
        rx.ui.toolbar.root(
            rx.ui.toolbar.button(
                "−", on_click=UIToolbarState.change_zoom(-10), aria_label="Zoom out"
            ),
            rx.ui.toolbar.button(
                "+", on_click=UIToolbarState.change_zoom(10), aria_label="Zoom in"
            ),
            rx.ui.toolbar.separator(),
            rx.ui.toolbar.input(
                placeholder="Find",
                value=UIToolbarState.query,
                on_change=UIToolbarState.set_query,
                aria_label="Find",
            ),
            aria_label="View",
        ),
        rx.ui.text("Zoom: ", UIToolbarState.zoom, "%. Finding: ", UIToolbarState.query),
        direction="column",
        align="start",
        spacing="3",
    )
```

## Disabled Items

A disabled button, group or toolbar stays reachable with the arrow keys and says `aria-disabled`, so a tooltip can say why. `focusable_when_disabled=False` skips a disabled item instead.

```python demo
rx.ui.toolbar.root(
    rx.ui.toolbar.button("Save"),
    rx.ui.toolbar.button("Publish", disabled=True),
    rx.ui.toolbar.button("Delete", disabled=True, focusable_when_disabled=False),
    aria_label="Document",
)
```

## Vertical

```python demo
rx.ui.toolbar.root(
    rx.ui.toolbar.button("Select"),
    rx.ui.toolbar.button("Draw"),
    rx.ui.toolbar.separator(),
    rx.ui.toolbar.button("Erase"),
    orientation="vertical",
    aria_label="Tools",
)
```

## Props

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `orientation` | root | `"horizontal"`, `"vertical"` | Which arrow keys move between items. |
| `loop` | root | `bool` | Whether the arrow keys wrap from the last item to the first. |
| `disabled` | root, group, button, input | `bool` | Stops the items from being used; they stay focusable with `aria-disabled`. |
| `size` | root | `"1"` - `"3"` | The size of the toolbar, and of the items not given one. |
| `variant` | root | `"surface"`, `"soft"`, `"ghost"` | The panel under the items. |
| `focusable_when_disabled` | button, input | `bool` | Whether a disabled item stays reachable with the arrow keys. |
| `variant`, `size`, `color_scheme`, `high_contrast`, `radius` | button, link | as `rx.ui.button` | The look of the item. |
| `as_child` | button, link | `bool` | Render as the only child, such as an `rx.link`. |

The toolbar has no events of its own: its items take the events of their elements, such as `on_click` and `on_change`.

## Styling

Each part keeps UI SDK's `data-slot` (`toolbar`, `toolbar-button`, `toolbar-link`, `toolbar-input`, `toolbar-group`, `toolbar-separator`) and its state attributes: `data-orientation`, and `data-disabled` on a disabled item.

```python demo
rx.ui.toolbar.root(
    rx.ui.toolbar.button("Draft"),
    rx.ui.toolbar.button("Review"),
    aria_label="Status",
    style={"border_radius": "9999px", "padding": "4px 8px"},
)
```
