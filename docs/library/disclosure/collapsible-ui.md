---
components:
  - rx.ui.collapsible.root
  - rx.ui.collapsible.trigger
  - rx.ui.collapsible.panel
---
```python exec
import reflex as rx
```

# Collapsible

`rx.ui.collapsible` shows and hides one panel. It renders the parts of a UI SDK collapsible, whose styles are compiled at build time: UI SDK opens and closes the panel on a press, Enter or Space, says so with `aria-expanded`, animates its height and opens it when the browser's find in page matches text inside it. For a set of panels, use [accordion](/library/disclosure/accordion/ui/). [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.collapsible.root` | a `div` | Holds whether the panel is open, and hands its `size` and `variant` to its parts. |
| `rx.ui.collapsible.trigger` | a `button` | Opens and closes the panel, with a chevron after its text that turns over while it is open. |
| `rx.ui.collapsible.panel` | a `div` | What the trigger shows and hides. |

## Basic Example

```python demo
rx.ui.collapsible.root(
    rx.ui.collapsible.trigger("Order #4189"),
    rx.ui.collapsible.panel(
        rx.ui.text("2 × Linen shirt"),
        rx.ui.text("1 × Canvas tote"),
    ),
    style={"width": "300px"},
)
```

## Variants and Sizes

`variant` is `"ghost"` (the default), `"surface"`, a bordered card, or `"soft"`, a card tinted with the accent color, which `color_scheme` changes. `size` is `"1"` to `"3"`.

```python demo
rx.ui.flex(
    *[
        rx.ui.collapsible.root(
            rx.ui.collapsible.trigger(f"{variant}, size {size}"),
            rx.ui.collapsible.panel(rx.ui.text("Shipped on Tuesday.")),
            variant=variant,
            size=size,
            default_open=True,
            style={"width": "260px"},
        )
        for variant, size in [("ghost", "1"), ("surface", "2"), ("soft", "3")]
    ],
    direction="column",
    spacing="3",
)
```

## Controlled

`open` and `on_open_change` keep the panel in state. `on_open_change_complete` fires once the panel has finished its animation.

```python demo exec
class UICollapsibleState(rx.State):
    open: bool = False

    @rx.event
    def set_open(self, open: bool):
        self.open = open


def ui_controlled_collapsible():
    return rx.ui.flex(
        rx.ui.text("Open: ", rx.ui.code(UICollapsibleState.open.to_string())),
        rx.ui.collapsible.root(
            rx.ui.collapsible.trigger("Recovery codes"),
            rx.ui.collapsible.panel(rx.ui.code("7KQ2-M9XD"), rx.ui.code("P4TR-8HZC")),
            open=UICollapsibleState.open,
            on_open_change=UICollapsibleState.set_open,
            variant="surface",
            style={"width": "300px"},
        ),
        rx.ui.button(
            "Toggle", on_click=UICollapsibleState.set_open(~UICollapsibleState.open)
        ),
        direction="column",
        spacing="3",
    )
```

## Keeping the Panel Mounted

A closed panel leaves the page, so Tab skips what it holds. `keep_mounted` keeps it in the page, hidden, so a field in it keeps what was typed; `hidden_until_found` keeps it as `hidden="until-found"`, so the browser's find in page can open it.

```python demo
rx.ui.collapsible.root(
    rx.ui.collapsible.trigger("Ingredients"),
    rx.ui.collapsible.panel(
        rx.ui.text("Flour, butter, brown sugar, eggs and a pinch of cardamom."),
        hidden_until_found=True,
    ),
    variant="surface",
    style={"width": "300px"},
)
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `open` | root | `bool` | Whether the panel is open, with `on_open_change`. |
| `default_open` | root | `bool` | Whether the panel is open at first. |
| `disabled` | root | `bool` | Stops the trigger from opening or closing the panel; it stays focusable and says `aria-disabled`. |
| `size` | root | `"1"` - `"3"` | The size of the trigger and the panel. |
| `variant` | root | `"ghost"`, `"surface"`, `"soft"` | The look. |
| `color_scheme` | root | an accent color | The tint of the soft variant. |
| `keep_mounted` | panel | `bool` | Keep the closed panel in the page, hidden. |
| `hidden_until_found` | panel | `bool` | Keep the closed panel findable by the browser. |

| Event | On | Receives |
| --- | --- | --- |
| `on_open_change` | root | whether the panel is now open |
| `on_open_change_complete` | root | whether the panel is open, once its animation has finished |

## Styling

Each part keeps UI SDK's `data-slot` (`collapsible`, `collapsible-trigger`, `collapsible-panel`) and its state attributes: `data-open`, `data-closed`, `data-disabled`, and on the panel `data-starting-style` and `data-ending-style` while it animates. The panel's height is `--collapsible-panel-height`.

```python demo
rx.ui.collapsible.root(
    rx.ui.collapsible.trigger(
        "Release notes",
        style={"color": {"default": "inherit", "[data-open]": rx.ui.tokens.accent[11]}},
    ),
    rx.ui.collapsible.panel(rx.ui.text("Search now matches file contents.")),
    style={"width": "300px"},
)
```
