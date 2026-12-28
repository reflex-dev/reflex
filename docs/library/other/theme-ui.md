---
components:
  - rx.ui.theme
  - rx.ui.theme_panel
  - rx.ui.color_mode.button
  - rx.ui.color_mode.switch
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
    rx.ui.theme(
        rx.ui.button("Crimson, small radius"), accent_color="crimson", radius="small"
    ),
    rx.ui.theme(rx.ui.button("Teal, full radius"), accent_color="teal", radius="full"),
    rx.ui.theme(
        rx.ui.card(rx.ui.text("Dark"), style={"padding": "12px"}),
        appearance="dark",
    ),
    spacing="3",
    align="center",
)
```

```python test
def test_ui_theme_scopes(demo, page):
    crimson = demo.get_by_role("button", name="Crimson, small radius")
    teal = demo.get_by_role("button", name="Teal, full radius")
    expect(crimson).to_be_visible()
    expect(teal).to_be_visible()
    radii = [
        float(button.evaluate("el => getComputedStyle(el).borderTopLeftRadius")[:-2])
        for button in (crimson, teal)
    ]
    # Full rounds the button into a pill.
    assert radii[0] < teal.bounding_box()["height"] / 2 <= radii[1]
    backgrounds = [
        button.evaluate("el => getComputedStyle(el).backgroundColor")
        for button in (crimson, teal)
    ]
    assert backgrounds[0] != backgrounds[1]
    # The dark theme sets light text, whatever the page's mode.
    dark = demo.get_by_text("Dark", exact=True)
    page_color = demo.evaluate("el => getComputedStyle(el).color")
    assert dark.evaluate("el => getComputedStyle(el).color") != page_color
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
    spacing="4",
    align="center",
)
```

```python test
def test_ui_theme_color_mode_controls(demo, page):
    button = demo.get_by_role("button", name="Toggle color mode")
    switch = demo.get_by_role("switch")
    icons = demo.locator("svg")
    expect(switch).not_to_be_checked()
    expect(icons.nth(1)).to_have_attribute("class", "lucide lucide-sun")
    button.click()
    expect(page.locator("html")).to_have_class("dark")
    expect(switch).to_be_checked()
    expect(icons.nth(1)).to_have_attribute("class", "lucide lucide-moon")
    switch.click()
    expect(switch).not_to_be_checked()
    expect(icons.nth(1)).to_have_attribute("class", "lucide lucide-sun")
```

## Theme Panel

`rx.ui.theme_panel()` adds a panel, open by default, that edits the theme of the
page in the browser: accent, gray, appearance, radius and scaling. Use it while
designing and remove it before deploying. Pass `default_open=False` to start
it closed.

```python
rx.ui.theme_panel(default_open=False)
```
