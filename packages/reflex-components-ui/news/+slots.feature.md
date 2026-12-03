Style the elements inside an `rx.ui` component by their slot, the `data-slot` UI SDK renders such as `select-item`, in any state they have: every `rx.ui` component, `rx.ui.theme` and the app's `rx.ui.Theme` take `slots`, and the components built on UI SDK name the CSS variables it sets under `vars`. See [Slots](/docs/rx-ui/styling/#slots).

```python
rx.ui.select.root(
    ...,
    slots={
        "select-content": {"min_width": rx.ui.select.vars.anchor_width},
        "select-item": {
            "background_color": {"[data-highlighted]": rx.ui.tokens.accent[4]}
        },
    },
)
```
