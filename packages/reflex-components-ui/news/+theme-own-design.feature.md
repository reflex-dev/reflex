`rx.ui.Theme` takes a design of the app's own. `accent_color` and `gray_color` take any CSS color, whose twelve-step scale (and translucent steps, light and dark) is made at compile time as Radix makes a custom palette, with the color at step 9. `background`, `fonts`, `tokens` and `shadows="none"` set the page's background, font families, any custom property, and no shadows. All of them reach menus, selects, dialogs and toasts, under every look. See [A design of your own](https://reflex.dev/docs/rx-ui/theming/#a-design-of-your-own).

```python
rx.ui.Theme(
    accent_color="#D9480F", background=("#F5F1E8", "#14161A"), fonts={"body": "Inter"}
)
```
