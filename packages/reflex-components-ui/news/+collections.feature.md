Add UI SDK's collections to `rx.ui`: `combobox`, `autocomplete`, `command` (a command palette, also in a dialog), `listbox` and `tree`. Each exposes every part of UI SDK, its props and its events, and has the look of Radix Themes. `rx.ui.async_options` loads their options as the user types, from an API route of the app or from state:

```python
rx.ui.combobox(["Apple", "Banana"], label="Fruit", on_value_change=State.set_fruit)
rx.ui.combobox(rx.ui.async_options("/api/movies", debounce=300), label="Movie")
```
