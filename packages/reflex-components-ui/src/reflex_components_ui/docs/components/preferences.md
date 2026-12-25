# rx.ui.preferences

Shows one preference on a ``data-*`` attribute, for the page inside it or the whole page.

Human docs, with live demos: https://reflex.dev/docs/library/other/preferences/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.preferences` | UI SDK's `Preferences` |   |
| `rx.ui.preferences.root` | UI SDK's `Preferences` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.preferences`, `rx.ui.preferences.root` | `str` | Fired with the value whenever it changes: restored from storage after hydration, set, or changed in another tab. |

## API Reference

### rx.ui.preferences

Shows one preference on a ``data-*`` attribute, for the page inside it or the whole page.

- Renders: UI SDK's `Preferences`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Preferences`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `attribute` | `str` | The attribute that shows the value, which has to start with "data-", like "data-view". |
| `values` | `Sequence[str]` | Every value people can choose. A saved value that is not one of them is ignored. |
| `default_value` | `str` | The value before anything is saved, and after a saved value is removed. |
| `global_` | `bool` | Whether the attribute goes on <html>, for a preference the whole page styles by. Otherwise it goes on this element. |
| `storage` | `"cookie" \| "local" \| "session"` | Where the value is kept between visits: "local", "session" or "cookie". Left out, it is not kept. |
| `storage_key` | `str` | The key the value is kept under: the storage key, or the name of the cookie. The attribute by default. |
| `nonce` | `str` | The nonce your Content Security Policy gives inline scripts, for the script that applies the saved value. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str` | Fired with the value whenever it changes: restored from storage after hydration, set, or changed in another tab. |

### rx.ui.preferences.root

Shows one preference on a ``data-*`` attribute, for the page inside it or the whole page.

- Renders: UI SDK's `Preferences`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Preferences`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `attribute` | `str` | The attribute that shows the value, which has to start with "data-", like "data-view". |
| `values` | `Sequence[str]` | Every value people can choose. A saved value that is not one of them is ignored. |
| `default_value` | `str` | The value before anything is saved, and after a saved value is removed. |
| `global_` | `bool` | Whether the attribute goes on <html>, for a preference the whole page styles by. Otherwise it goes on this element. |
| `storage` | `"cookie" \| "local" \| "session"` | Where the value is kept between visits: "local", "session" or "cookie". Left out, it is not kept. |
| `storage_key` | `str` | The key the value is kept under: the storage key, or the name of the cookie. The attribute by default. |
| `nonce` | `str` | The nonce your Content Security Policy gives inline scripts, for the script that applies the saved value. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str` | Fired with the value whenever it changes: restored from storage after hydration, set, or changed in another tab. |
