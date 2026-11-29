---
components:
  - rx.ui.theme
  - rx.ui.theme_panel
  - rx.ui.color_mode.button
  - rx.ui.color_mode.switch

ColorModeIconButton: |
  lambda **props: rx.ui.color_mode.button(**props)

ColorModeSwitch: |
  lambda **props: rx.ui.color_mode.switch(**props)
---
```python exec
import reflex as rx
```

# Theme

`rx.ui.theme` applies a theme to part of a page, `rx.ui.theme_panel` edits the theme of the page while you design it, and `rx.ui.color_mode` holds the controls of the color mode. The theme of the whole app is the `theme` of `UIPlugin`: see [Theming and Tokens](/rx-ui/theming/).

## Theme

`rx.ui.theme` takes the options of `rx.ui.Theme`, each one optional: what it
leaves out is inherited.

```python demo
rx.ui.flex(
    rx.ui.theme(rx.ui.button("Crimson, small radius"), accent_color="crimson", radius="small"),
    rx.ui.theme(rx.ui.button("Teal, full radius"), accent_color="teal", radius="full"),
    rx.ui.theme(
        rx.ui.card(rx.ui.text("Dark"), style={"padding": "12px"}),
        appearance="dark",
    ),
    gap="3",
    align="center",
)
```

## Color Mode Controls

`rx.ui.color_mode.button` toggles the color mode, `rx.ui.color_mode.switch`
does the same as a switch, and `rx.ui.color_mode.icon` shows the current mode.
They drive the color mode of the app, as `rx.color_mode` controls do.

```python demo
rx.ui.flex(
    rx.ui.color_mode.button(),
    rx.ui.color_mode.switch(),
    rx.ui.color_mode.icon(),
    gap="4",
    align="center",
)
```

## Theme Panel

`rx.ui.theme_panel()` adds a panel, open by default, that edits the theme of the
page in the browser: accent, gray, appearance, radius and scaling. Use it while
designing and remove it before deploying. Pass `default_open=False` to start
it closed.

```python
rx.ui.theme_panel(default_open=False)
```
