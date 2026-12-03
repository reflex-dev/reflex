---
components:
  - rx.ui.preferences.root
---
```python exec
import reflex as rx
```

# Preferences

`rx.ui.preferences` puts a value people choose on a `data-*` attribute, so CSS styles the page by it. It renders UI SDK's `Preferences`, which saves the value in local storage, session storage or a cookie and, in the server render, a script that puts the saved value on the attribute before the page hydrates: the page shows the choice from its first paint. [rx.ui](/rx-ui/overview/) covers installing the package.

The root renders an element with `display: contents`, so it adds no box of its own. It holds one preference; nest roots for several. The light and dark appearance is Reflex's color mode, so a preference on `data-color-scheme` or `class` is refused: use `rx.ui.color_mode`, `rx.color_mode` or `rx.toggle_color_mode`.

## Basic Example

```python demo exec
class UIPreferencesState(rx.State):
    view: str = "list"

    @rx.event
    def set_view(self, view: str):
        self.view = view


def ui_preferences():
    return rx.ui.preferences.root(
        rx.ui.flex(
            rx.ui.button("List", on_click=rx.ui.preferences.set("data-view", "list")),
            rx.ui.button("Grid", on_click=rx.ui.preferences.set("data-view", "grid")),
            spacing="2",
        ),
        rx.ui.text("Showing the ", UIPreferencesState.view, " view."),
        attribute="data-view",
        values=["list", "grid"],
        default_value="list",
        storage="local",
        on_value_change=UIPreferencesState.set_view,
    )
```

Choose Grid, then reload the page: the attribute is `data-view="grid"` before anything hydrates.

## Styling by the Attribute

The attribute is on the root, or on `<html>` for a preference with `global_=True`. A stylesheet of the app selects it:

```css
[data-view="grid"] .files {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
}
```

## Setting the Value

`rx.ui.preferences.set(attribute, value)` sets the preference a root on the page shows, and saves it; a handler can return it too. `on_value_change` hears every change, restored after hydration, set, or made in another tab.

## Props and Events

| Prop | Type | Does |
| --- | --- | --- |
| `attribute` | `str` | The attribute that shows the value, starting with `data-`. It names the preference, so it is a string, never bound to state. |
| `values` | `list[str]` | Every value people can choose. A saved value that is not one of them is ignored. |
| `default_value` | `str` | The value before anything is saved. |
| `global_` | `bool` | Put the attribute on `<html>`, for the whole page. |
| `storage` | `"local"`, `"session"`, `"cookie"` | Where the value is kept between visits. Left out, it is not kept. |
| `storage_key` | `str` | The key it is kept under, the attribute by default. |
| `nonce` | `str` | The nonce your Content Security Policy gives inline scripts. |

The other options may be bound to state: when one changes, the root creates the preference again with it.

| Event | Receives |
| --- | --- |
| `on_value_change` | the value |

## Styling

The root keeps UI SDK's `data-slot`, `preferences`, and the preference's attribute.
