---
components:
  - rx.ui.autocomplete
  - rx.ui.autocomplete.root
  - rx.ui.autocomplete.label
  - rx.ui.autocomplete.control
  - rx.ui.autocomplete.input
  - rx.ui.autocomplete.trigger
  - rx.ui.autocomplete.clear
  - rx.ui.autocomplete.content
  - rx.ui.autocomplete.arrow
  - rx.ui.autocomplete.status
  - rx.ui.autocomplete.empty
  - rx.ui.autocomplete.list
  - rx.ui.autocomplete.group
  - rx.ui.autocomplete.group_label
  - rx.ui.autocomplete.item
  - rx.ui.autocomplete.item_icon
  - rx.ui.autocomplete.item_text
  - rx.ui.autocomplete.separator
---
```python exec
import reflex as rx
```

# Autocomplete

`rx.ui.autocomplete` suggests text while the user types, but anything typed is a valid value: the value is the text. Its parts are the ones of UI SDK's autocomplete, in the look of Radix Themes. Radix Themes has none, so there is no **rx** tab. Use [Combobox](/library/forms/combobox/) when the value must be one of the options.

## Basic Example

```python demo exec
class UIAutocompleteState(rx.State):
    text: str = ""
    searched: str = ""

    @rx.event
    def set_text(self, value: str):
        self.text = value

    @rx.event
    def search(self, value: str):
        self.searched = value


def ui_autocomplete_example():
    return rx.ui.flex(
        rx.ui.autocomplete(
            ["Apple", "Apricot", "Avocado", "Banana", "Blueberry", "Cherry"],
            label="Favorite fruit",
            placeholder="e.g. Mango",
            clearable=True,
            value=UIAutocompleteState.text,
            on_value_change=UIAutocompleteState.set_text,
            on_submit=UIAutocompleteState.search,
        ),
        rx.ui.text("Searched: ", UIAutocompleteState.searched),
        direction="column",
        spacing="3",
        max_width="300px",
    )
```

Type "a", press Down Arrow, then Enter to fill in a suggestion. Press Enter with no suggestion highlighted to submit the text, which fires `on_submit`. `inline_complete=True` completes the text with the first suggestion as you type. `open_on_focus=True` shows the suggestions before anything is typed, and `empty_items` shows suggestions, such as recent searches, while the field is empty.

## Composing the Parts

```python demo
rx.ui.autocomplete.root(
    rx.ui.autocomplete.label("City"),
    rx.ui.autocomplete.control(
        rx.ui.autocomplete.input(placeholder="Type a city"),
        rx.ui.autocomplete.clear(),
    ),
    rx.ui.autocomplete.content(
        rx.ui.autocomplete.empty("No city matches, but you can keep it."),
        rx.ui.autocomplete.list(
            rx.ui.autocomplete.group(
                rx.ui.autocomplete.group_label("Europe"),
                rx.ui.autocomplete.item(
                    rx.ui.autocomplete.item_text(), value="Paris", label="Paris"
                ),
                rx.ui.autocomplete.item(
                    rx.ui.autocomplete.item_text(), value="Prague", label="Prague"
                ),
            ),
            rx.ui.autocomplete.separator(),
            rx.ui.autocomplete.item("Tokyo", value="Tokyo"),
        ),
    ),
    filter="startsWith",
    max_width="300px",
)
```

```text
rx.ui.autocomplete.root   no element: its parts take its size, variant, color and radius
├── label
├── control               the box of the field (rx.ui's own): input, clear, trigger
└── content
    ├── arrow, status, empty
    └── list
        ├── group ─ group_label
        ├── item ─ item_icon, item_text
        └── separator
```

`status`, `empty`, `list` and `item_text` can take a function of their state as their only child, as in the [combobox](/library/forms/combobox/). Pass [`rx.ui.async_options`](/library/forms/async-options/) in place of the suggestions to load them as the user types.

## Events

| Event | Passes |
| --- | --- |
| `on_value_change` | the text, then the details, whose `reason` is one of `"input-change"`, `"item-press"`, `"clear-press"`, `"list-navigation"`, `"reset"` |
| `on_submit` | the text, when Enter is pressed with nothing highlighted, or a suggestion is chosen with `submit_on_select` |
| `on_open_change` | whether the suggestions are open, then the details |
| `on_open_change_complete` | whether they are open, after the animation |
| `on_highlight` | the highlighted suggestion or `None`, then its row |
| `on_load_more` | nothing: the last suggestion was reached |
| `on_dismiss_attempt` | the dismissal `dismissible=False` refused |

## Styling

`size`, `variant` and `color_scheme` on the root style the field and the suggestions. Every part keeps UI SDK's `data-slot`, such as `autocomplete-item`, and its state attributes, such as `data-highlighted` and `data-open`.
