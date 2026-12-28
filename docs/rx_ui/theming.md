---
title: "rx.ui Theming and Tokens"
meta_description: "Set the theme of rx.ui components with UIPlugin and rx.ui.Theme, theme part of a page with rx.ui.theme, and use the design tokens of rx.ui.tokens in styles."
---

```python exec
import reflex as rx
```

# Theming and Tokens

The theme of `rx.ui` components is the theme of Radix Themes: the same options,
the same values, and the same custom properties, generated from the installed
`@radix-ui/themes`. It is compiled into CSS classes ahead of time.

## The Theme of the App

`UIPlugin` takes the theme of the app as an `rx.ui.Theme`:

```python
# rxconfig.py
import reflex as rx

config = rx.Config(
    app_name="shop",
    plugins=[
        rx.plugins.UIPlugin(
            theme=rx.ui.Theme(accent_color="indigo", radius="large"),
        ),
    ],
)
```

| Option | Values | Default |
| --- | --- | --- |
| `accent_color` | the 26 accents, `"gray"` among them, or a CSS color: see [A design of your own](#a-design-of-your-own) | `"blue"`, as `rx.theme` has in Reflex (Radix Themes has `"indigo"`) |
| `gray_color` | `"auto"`, `"gray"`, `"mauve"`, `"slate"`, `"sage"`, `"olive"`, `"sand"`, or a CSS color | `"auto"`: the gray that matches the accent |
| `radius` | `"none"`, `"small"`, `"medium"`, `"large"`, `"full"` | `"medium"` |
| `scaling` | `"90%"`, `"95%"`, `"100%"`, `"105%"`, `"110%"` | `"100%"` |
| `appearance` | `"inherit"`, `"light"`, `"dark"` | `"inherit"`: the color mode of the app |
| `panel_background` | `"solid"`, `"translucent"` | `"translucent"` |
| `has_background` | `True`, `False` | `True` |
| `look` | `"radix"`, `"ui-sdk"`, `"none"`: see [Looks](#looks) | `"radix"` |
| `slots` | the style of each [slot](/docs/rx-ui/styling/#slots) on every page | `{}` |
| `background` | the page's background: a CSS color, or a light and a dark one | `None`: Radix Themes' |
| `fonts` | the families of `"body"`, `"heading"` and `"code"` | `{}` |
| `tokens` | custom properties to set on every page, such as `{"--radius-2": "2px"}` | `{}` |
| `shadows` | `"none"` takes every shadow away | `None` |

The options are typed as `Literal`s, so a type checker catches a value an
option does not take. At runtime the app stops where `rxconfig.py` is loaded:

```text
ThemeError: rx.ui.Theme: unknown accent_color "indgo". Did you mean "indigo"? The values are "tomato", "red", ...
```

The theme of the app is compiled ahead of time, so its options take literals
only. An `appearance` other than `"inherit"` pins every page to that appearance,
and is the color mode the app starts in, over `default_color_mode`, unless the
theme of Radix Themes names an appearance of its own.

`UIPlugin(theme=...)` takes an `rx.ui.Theme`. The theme of Radix Themes,
`rx.theme(...)`, goes to `App(theme=...)` or `rx.plugins.RadixThemesPlugin`, and
themes the `rx` components only.

## A Design of Your Own

The options above name what Radix Themes has. A brand has a color, a page and
fonts of its own, which the theme takes too:

```python
rx.plugins.UIPlugin(
    theme=rx.ui.Theme(
        accent_color="#D9480F",
        gray_color="auto",
        background=("#F5F1E8", "#14161A"),
        fonts={"heading": "Fraunces", "body": "Inter", "code": "JetBrains Mono"},
        tokens={"--radius-2": "2px", "--space-4": "20px"},
        shadows="none",
    ),
)
```

- **`accent_color`** and **`gray_color`** take any opaque CSS color known while
  the app compiles: a hex color, a named color, or `rgb()`, `hsl()`, `oklch()`
  or `oklab()`. The scale is made as Radix makes a
  [custom palette](https://www.radix-ui.com/colors/custom): the two scales of
  Radix Themes closest to the color are mixed, given its hue and chroma, and
  eased from the background; the color itself is step 9, and
  `--accent-contrast` is white, or a dark tint of the color where white text
  would be hard to read. The twelve steps, the translucent ones and the surface
  are made for the light and the dark appearance, in Python while the app
  compiles: every build makes the same scale, and no script runs in the
  browser. `gray_color="auto"` is the gray of the accent closest to the color.
- **`background`** is the page's background, `--color-background`: one color
  for both appearances, or `(light, dark)`, which `"light-dark(light, dark)"`
  writes too. The scales of a color of your own are made against it.
- **`fonts`** sets `--default-font-family` (`"body"`),
  `--heading-font-family` and `--code-font-family`.
- **`tokens`** sets any custom property, after the rest, so it wins.
- **`shadows="none"`** sets every `--shadow-*` token to `0 0 #0000`, a shadow
  that draws nothing: see [A shadow token is one layer of a
  list](#a-shadow-token-is-one-layer-of-a-list).

All of them are custom properties of the element around the app, so what is
shown over the page inherits them: a menu, a select, a dialog or a toast is in
the top layer, but still inside that element. They apply under every
[look](#looks): under `"ui-sdk"` they set UI SDK's tokens as well
(`--ui-primary` and the rest from the scales, `--ui-background`,
`--ui-font-sans`, `--ui-font-mono`, `--ui-shadow`), and under `"none"` they are
there for the app's own styles. A theme inside a page, `rx.ui.theme(...)`,
takes the names of the scales only.

## Looks

The components have a look of Radix Themes by default. The theme of the app
can choose another look for every component:

```python
# rxconfig.py
import reflex as rx

config = rx.Config(
    app_name="shop",
    plugins=[
        rx.plugins.UIPlugin(
            theme=rx.ui.Theme(look="ui-sdk", accent_color="indigo", radius="large"),
        ),
    ],
)
```

- `look="radix"`, the default, is the look of Radix Themes.
- `look="ui-sdk"` is [UI SDK](https://ui-sdk.dev)'s own look, its stylesheet
  `@ui-sdk/core/web.css`. The options of the theme set UI SDK's tokens:
  `accent_color` is `--ui-primary`, `gray_color` the background, text, border
  and muted colors, `radius` is `--ui-radius`, and `scaling` multiplies
  `--ui-spacing` and `--ui-font-size`. Dark mode follows the color mode of the
  app, as under Radix's look. A `color_scheme` or a `radius` given to one
  component sets the same tokens on it.
- `look="none"` gives the components no look at all, for a design of the
  app's own: a component keeps what it does and its layout, and nothing else.

Under another look than Radix's, every element says what it is for a
stylesheet to select it by: its `data-slot`, such as `button`, `input` or
`segmented-control`, as UI SDK names its parts, and its `variant`, `size` and
`color_scheme` as `data-variant`, `data-size` and `data-accent-color`. The
state of a part is in its attributes too, such as `data-open`,
`data-highlighted` or `data-checked` for a part of UI SDK, and `:checked` for a
native control.

Under `look="none"` that is all a component has, popups included: a dialog's
content, a select's list, a menu and a popover are placed in the top layer
by UI SDK, and have no background, border, shadow or padding until the app
gives them some. Style them from a stylesheet of the app by their
`data-slot`, such as `[data-slot="dialog-content"]`,
`[data-slot="select-content"]` or `[data-slot="menu-item"]`, and their state,
such as `[data-open]`, `[data-highlighted]`, `[data-selected]` or
`[data-pressed]`. The [agent docs](/rx-ui/agent-docs/) list each part's slot and
state attributes. The components' own rules are in the `reflex-ui` cascade
layer, so a rule of an unlayered stylesheet of the app wins over them
whatever its specificity: see [Beyond a Style
Dict](/rx-ui/styling/#beyond-a-style-dict).

A slider takes CSS written from UI SDK's docs on its
`[data-slot="slider-track"]`, `[data-slot="slider-indicator"]` and
`[data-slot="slider-thumb"]` as written, with one difference: the box a thumb
is placed in is not the track. It is a span inside
`[data-slot="slider-control"]`, positioned absolutely, with
`pointer-events: none`, so a thumb moves along that span and the track keeps
its `overflow: hidden` without clipping it. Under `look="none"` and
`"ui-sdk"` the span covers the control (`inset: 0`); under Radix's look it is
inset by half a thumb at each end, `calc(var(--slider-thumb-size) / 2)`, which
keeps each thumb on the track while the indicator fills it.

A look costs nothing to an app that does not use it: under `"ui-sdk"` or
`"none"` no scale of Radix Themes is loaded, and under `"radix"` or `"none"`
no stylesheet of UI SDK. The look is the app's: a theme inside a page takes
it, and `rx.ui.theme(look=...)` is an error.

## Theming Part of a Page

`rx.ui.theme` applies a theme to what it wraps. It takes the same options, each
one optional: what it leaves out is inherited from the theme around it.

```python demo
rx.ui.flex(
    rx.ui.theme(
        rx.ui.button("Ruby, full radius"),
        accent_color="ruby",
        radius="full",
    ),
    rx.ui.theme(
        rx.ui.card(rx.ui.text("A dark card"), style={"padding": "12px"}),
        appearance="dark",
    ),
    spacing="3",
    align="center",
)
```

```python test
def test_ui_theming_nested_themes(demo):
    button = demo.get_by_role("button", name="Ruby, full radius")
    expect(button).to_have_css("border-radius", "9999px")
    expect(button).to_have_css("background-color", "rgb(229, 70, 102)")
    card_text = demo.get_by_role("paragraph")
    expect(card_text).to_have_text("A dark card")
    expect(card_text).to_have_css("color", "rgb(238, 238, 238)")
```

- An accent keeps the gray around it, and `gray_color="auto"` with an accent
  is the gray that matches it.
- A nested theme takes the theme of the app to be what is around it: inside
  another nested theme, give both `accent_color` and `gray_color`.
- A theme with an `appearance` paints its own background, unless
  `has_background=False`. Tailwind and Radix Themes components inside it
  follow the appearance too. Beside Radix Themes, give such a theme its
  `gray_color` as well.
- An option bound to state imports every theme it could name and picks one in
  the browser. For `accent_color` that is all 26 scales: about 21 kB of gzipped
  CSS, where the theme of the app is 4.6 kB.
- A theme held in state is a compile error: its code never reaches StyleX.

```python demo exec
class UIThemeState(rx.State):
    accent: str = "violet"

    @rx.event
    def set_accent(self, accent: str):
        self.accent = accent


def ui_theme_switcher():
    return rx.ui.theme(
        rx.ui.flex(
            *[
                rx.ui.button(
                    color, variant="soft", on_click=UIThemeState.set_accent(color)
                )
                for color in ["violet", "jade", "amber", "crimson"]
            ],
            rx.ui.badge(UIThemeState.accent, variant="solid"),
            spacing="2",
            align="center",
            wrap="wrap",
        ),
        accent_color=UIThemeState.accent,
    )
```

```python test
def test_ui_theming_accent_bound_to_state(demo):
    badge = demo.get_by_text("violet", exact=True).last
    buttons = demo.get_by_role("button")
    expect(buttons).to_have_text(["violet", "jade", "amber", "crimson"])
    expect(badge).to_have_css("background-color", "rgb(110, 86, 207)")
    demo.get_by_role("button", name="jade").click()
    badge = demo.get_by_text("jade", exact=True).last
    expect(badge).to_have_css("background-color", "rgb(41, 163, 131)")
```

### `color_scheme`

A component with a `color_scheme` prop applies that accent to itself, as in
`rx`. A literal color imports one accent; one bound to state imports all 26.

```python demo
rx.ui.flex(
    rx.ui.badge("Indigo", color_scheme="indigo"),
    rx.ui.badge("Cyan", color_scheme="cyan"),
    rx.ui.badge("Orange", color_scheme="orange"),
    rx.ui.badge("Gray", color_scheme="gray"),
    spacing="2",
)
```

```python test
def test_ui_theming_color_scheme(demo):
    badges = demo.locator("span")
    expect(badges).to_have_text(["Indigo", "Cyan", "Orange", "Gray"])
    for index, color in enumerate([
        "rgba(0, 43, 183, 0.773)",
        "rgba(0, 116, 145, 0.937)",
        "rgb(204, 78, 0)",
        "rgba(4, 0, 17, 0.61)",
    ]):
        expect(badges.nth(index)).to_have_css("color", color)
```

## Color Mode

The color mode is the app's own, as for `rx` components. `rx.ui.color_mode`
has the controls of `rx.color_mode`: `rx.ui.color_mode.icon`,
`rx.ui.color_mode.button` and `rx.ui.color_mode.switch`. They are documented on
the [Theme](/library/other/theme/ui/) page with `rx.ui.theme_panel`, a panel
that edits the theme of the page while you design it.

Under UI SDK's look, the components follow the color mode too: UI SDK's
stylesheet and the tokens of the theme are written with `light-dark()`,
which the color mode of the page chooses between. UI SDK's own color scheme,
the `data-color-scheme` its preferences put on the page, is kept by the color
mode: there is one choice of light or dark in the app, Reflex's.

## Tokens

`rx.ui.tokens` names every design token. A token is the `var()` of a custom
property, as a plain `str`, so it goes wherever a CSS value does: in the
`style` of any component, in a keyword style, or in an f-string.

```python
tokens = rx.ui.tokens

tokens.space[4]  # "var(--space-4)", steps 1 to 9
tokens.radius[3]  # steps 1 to 6, and .full, .thumb, .factor
tokens.shadow[3]  # steps 1 to 6
tokens.font_size[2]  # steps 1 to 9, as line_height and letter_spacing
tokens.font_weight.bold  # light, regular, medium, bold
tokens.accent[9]  # steps 1 to 12 of the accent of the theme
tokens.accent.a[3]  # its translucent steps
tokens.accent.contrast  # and .surface, .indicator, .track
tokens.gray[11]  # the gray of the theme, like the accent
tokens.focus[8]  # the focus ring, and tokens.focus.a
tokens.color.panel  # background, overlay, surface, panel_solid, ...
tokens.cursor.button  # checkbox, disabled, link, menu_item, radio, ...
tokens.scale("ruby")[9]  # a scale by name, whatever the theme
tokens.black.a[6]  # and tokens.white.a
tokens.default.font_family  # and heading, code, strong, em, quote, tab
tokens.scaling  # "var(--scaling)"
```

A step or a name that does not exist is an error to a type checker, and a
`TokenError` that lists what exists:

```text
TokenError: rx.ui.tokens.space has no step 10. Its steps are 1 to 9.
```

The space, radius, typography, shadow and `--color-*` tokens, the accent, the
gray and the focus colors are defined wherever a theme is, which in an app with
`UIPlugin` is everywhere. A cursor, a white, and a scale named with
`tokens.scale` or `rx.color` are defined by a module that the page imports only
when a style uses them.

### A shadow token is one layer of a list

Components compose the shadow tokens into lists of shadows: a radio button
draws its ring and then `var(--shadow-1)`. `none` is no layer of a list, so a
shadow token set to `none` would void the whole list, ring and all. To take a
shadow away, set its token to a shadow that draws nothing, `0 0 #0000`. An
rx.ui style that sets a shadow token to `"none"` is compiled to that value; a
stylesheet of your own is not.

```python
rx.ui.theme(content, style={"--shadow-1": "none"})  # compiled to "0 0 #0000"
```

```python demo
rx.ui.grid(
    *[
        rx.ui.box(
            f"accent {step}",
            style={
                "padding": rx.ui.tokens.space[2],
                "font_size": rx.ui.tokens.font_size[1],
                "border_radius": rx.ui.tokens.radius[2],
                "background_color": rx.ui.tokens.accent[step],
                "color": rx.ui.tokens.gray[12]
                if step < 9
                else rx.ui.tokens.accent.contrast,
            },
        )
        for step in range(1, 13)
    ],
    columns="6",
    spacing="2",
)
```

```python test
def test_ui_theming_accent_scale_tokens(demo):
    boxes = demo.get_by_text(re.compile(r"^accent \d+$"))
    expect(boxes).to_have_text([f"accent {step}" for step in range(1, 13)])
    expect(boxes.first).to_have_css("background-color", "rgb(253, 252, 254)")
    expect(boxes.nth(8)).to_have_css("background-color", "rgb(110, 86, 207)")
    expect(boxes.nth(8)).to_have_css("color", "rgb(255, 255, 255)")
```

A color token is one `light-dark()` value, so it follows the appearance without
a second rule. In the browser, `getPropertyValue("--accent-9")` returns the
pair, and the computed `color` of an element the one in use.
