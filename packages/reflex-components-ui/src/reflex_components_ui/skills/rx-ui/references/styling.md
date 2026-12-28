# Style it

Every style compiles to static CSS while the app compiles. Reach for these in
order, and stop at the first that does the job.

## 1. Props

Most components take some of `size` (`"1"` to `"3"` or `"4"`, as the page's
type says), `variant`, `color_scheme`, `radius` and `high_contrast`. Layout
components take `spacing`, `align`, `justify`, `direction`, `wrap` and
`columns`. Their values are the steps of the theme:

```python
rx.ui.button("Delete", color_scheme="red", variant="soft", size="2")
rx.ui.flex(
    rx.ui.text("Total"),
    rx.ui.badge("Paid"),
    spacing="3",
    align="center",
    justify="between",
)
```

`color_scheme` takes an accent (`AccentColor` in the page's types: "tomato",
"red", ... "gray"). A literal imports one color scale; a state var imports
all 26.

## 2. Tokens

`rx.ui.tokens` names each design token as the `var()` of its custom property,
a plain `str` that goes wherever a CSS value does:

```python
tokens = rx.ui.tokens

tokens.space[4]  # steps 1 to 9
tokens.radius[3]  # steps 1 to 6, and .full
tokens.shadow[3]  # steps 1 to 6
tokens.font_size[2]  # steps 1 to 9, also line_height, letter_spacing
tokens.font_weight.bold  # light, regular, medium, bold
tokens.accent[9]  # steps 1 to 12 of the accent, .a[n] translucent, .contrast
tokens.gray[11]  # the theme's gray, like the accent
tokens.color.panel  # background, overlay, surface, panel_solid, ...
tokens.scale("ruby")[9]  # a scale by name: see the trap below
```

A wrong step is an error naming the steps that exist. Prefer `accent` and
`gray`: they follow the theme, a nested `rx.ui.theme` and `color_scheme`.

A brand's design goes on the app's theme, not on each component:

```python
rx.ui.Theme(
    accent_color="#D9480F",  # any opaque CSS color: its scale, with it at step 9
    background=("#F5F1E8", "#14161A"),  # light, dark
    fonts={"heading": "Fraunces", "body": "Inter", "code": "JetBrains Mono"},
    tokens={"--radius-2": "2px"},  # any custom property, on every page
    shadows="none",
)
```

Menus, selects, dialogs and toasts inherit all of it. Write `0 0 #0000`, not
`none`, for a shadow token in a stylesheet of your own.

## 3. Keyword styles and `style`

Any keyword that isn't a prop or an event is a CSS property in snake_case;
`style={...}` takes the same, or a list merged in order. Your style wins over
the component's own:

```python
rx.ui.box(
    "Hover me",
    padding=rx.ui.tokens.space[3],
    border_radius=rx.ui.tokens.radius[3],
    background_color=rx.ui.tokens.accent[3],
    _hover={"background_color": rx.ui.tokens.accent[4]},
)
```

`style` is typed (`StyleProps`): a type checker flags a misspelled property or
a keyword a property doesn't take, and the compile raises a `StyleError` that
names the component and suggests the right name. A custom property or an
`@media` block goes through `unchecked`:

```python
from reflex_components_ui.style import unchecked

rx.ui.box(style=unchecked({"--gap": "8px", "gap": "var(--gap)"}))
```

## 4. State selectors

A block keyed by a condition applies under it, on the element itself:

- a pseudo-class: `_hover`, `":hover"`, `":focus-visible"`, `":checked"`,
  `":disabled"`;
- a state attribute: `"[data-open]"`, `"[data-highlighted]"`,
  `"[data-disabled]"`, `"[data-side='top']"`;
- a query: `"@media (prefers-reduced-motion: no-preference)"`.

Put it on the part that has the state. The page's "Styling hooks" for each
part list the state attributes UI SDK sets on it, with what each means, and
the conditions rx.ui's own styles use. A trigger has `data-open` while its
popup is open; an item has `data-highlighted` under the pointer or keyboard:

```python
rx.ui.select.root(
    rx.ui.select.trigger(
        aria_label="Plan",
        style={"[data-open]": {"border_color": rx.ui.tokens.accent[8]}},
    ),
    rx.ui.select.content(rx.ui.select.item("Pro", value="pro")),
)
```

Selectors that reach another element, such as `"& > div"` or
`"[data-open] &"`, are an error: style the other component directly, or write
the rule in a stylesheet (section 8).

For global CSS (a stylesheet of your own), a part of UI SDK has a
`data-slot`, such as `[data-slot="select-trigger"]`, listed on its page.

## 5. Two breakpoint scales

A value per breakpoint, `rx.breakpoints(initial=..., sm=..., md=...)` or a
list, means a different width depending on where it goes:

| Where the value goes                         | Breakpoints                      | `xs` / `sm` / `md` / `lg` / `xl`   |
| -------------------------------------------- | -------------------------------- | ---------------------------------- |
| A prop: `size`, `spacing`, `columns`, `direction`, `variant`... | Radix Themes' | 520 / 768 / 1024 / 1280 / 1640px |
| A style: a keyword style or a key of `style` | the app's (`rx.Config`)          | 30em / 48em / 62em / 80em / 96em (480 / 768 / 992 / 1280 / 1536px) |

So `rx.ui.grid(columns=rx.breakpoints(initial="1", md="3"))` switches at
1024px, and `rx.ui.grid(grid_template_columns=rx.breakpoints(initial="1fr",
md="1fr 1fr 1fr"))` at 992px. Don't mix the two for one layout: use the prop
when there is one, and the style otherwise.

## 6. Values bound to state

A state var as a style value, `width=State.width`, compiles to a custom
property the element sets. A prop bound to state, `variant=State.kind`,
compiles every value it can take. A whole `style=State.style_dict` becomes an
inline style without conditions or breakpoints: avoid it.

## 7. A custom brand

When the design has a brand color, fonts and a look of its own, set them once
on the theme of the app in `rxconfig.py`, not on each component. A brand
blue, IBM Plex, square corners and flat surfaces:

```python
config = rx.Config(
    app_name="brand",
    plugins=[
        rx.plugins.UIPlugin(
            theme=rx.ui.Theme(
                accent_color="#0f62fe",
                gray_color="auto",
                background=("#ffffff", "#161616"),
                fonts={
                    "heading": "IBM Plex Sans",
                    "body": "IBM Plex Sans",
                    "code": "IBM Plex Mono",
                },
                radius="none",
                shadows="none",
                panel_background="solid",
            ),
        ),
    ],
)
```

- `accent_color` and `gray_color` take any opaque CSS color: hex, a named
  color, `rgb()`, `hsl()`, `oklch()`. rx.ui makes the twelve steps from it
  while the app compiles, for light and dark: the color is step 9,
  `tokens.accent[9]`, and `tokens.accent.contrast` is the text that reads on
  it. `gray_color="auto"` picks the gray closest to the accent.
- `background` is the page: one color, or `(light, dark)`.
- `fonts` names the families of `"body"`, `"heading"` and `"code"`. It only
  names them: load the fonts too, with
  `rx.App(stylesheets=["https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono&display=swap"])`.
- `radius="none"` squares every corner, `shadows="none"` flattens every
  surface, and `panel_background="solid"` makes cards and popups opaque.
- `tokens={"--space-4": "20px"}` sets any custom property, after the rest.
  Reach for it last.

Then build with props and tokens as usual. Don't set colors, fonts, corners or
shadows on components to get the brand: the theme already gives every
component, and every `tokens.*` value, the brand.

## 8. Beyond a style dict

A `style` dict, or keyword styles, style one element under conditions on that
element: pseudo-elements (`"::before"`, `"::placeholder"`), its
pseudo-classes (`":nth-child(2)"`, `":has(> img)"`), its state attributes
(`"[data-open]"`), `@media` and `@container`, and several background layers
through `background_image` and the other longhands. It cannot reach another
element: no child (`"& > div"`) and no parent's state (`"[data-open] &"`,
"the title while the card is hovered"). For those, give the elements a
`class_name` and write the rule in a stylesheet of the app,
`rx.App(stylesheets=["/styles.css"])` with the file in `assets/`:

```python
rx.ui.card(
    rx.ui.heading("Night Drive", class_name="track-title"),
    class_name="track-card",
)
```

```css
.track-card:hover .track-title {
  color: var(--accent-11);
}
```

rx.ui's own rules are in the `reflex-ui` cascade layer and the app's
stylesheet in none, so the app's rule wins whatever the specificity: never
`!important`. In CSS, a token is its custom property: `var(--accent-11)`.

## 9. A design of the app's own: `look="none"`

`rx.ui.Theme(look="none")` gives every component no look at all, popups
included: a dialog's content, a select's list and a menu have no background,
border, shadow or padding until the app's stylesheet gives them some. Style
each part from the stylesheet by its `data-slot`
(`[data-slot="dialog-content"]`, `[data-slot="select-content"]`,
`[data-slot="menu-item"]`) and state (`[data-open]`, `[data-highlighted]`,
`[data-selected]`, `[data-pressed]`); each component's page lists them under
"Styling hooks". Choose it only when the design is the app's own from scratch:
a brand on top of the default look is the recipe above.

Every input keeps `data-size` and `data-variant` under `look="none"`, so a
stylesheet can select `[data-slot="button"][data-variant="soft"]`. A slider
takes CSS on `[data-slot="slider-track"]`, `[data-slot="slider-indicator"]` and
`[data-slot="slider-thumb"]` as UI SDK's docs write it, but its thumbs are
placed in a span inside `[data-slot="slider-control"]`, not in the track:
don't move them into the track, whose `overflow: hidden` would clip them.

## What raises an error

- Lengths without a unit: `gap="3"`, `width="100"`. Use `spacing="3"`, a token
  or `"12px"`.
- Radix's spacing shorthands as CSS: `p`, `px`, `m`, `mt`... on a component
  that doesn't declare them. Use `padding=rx.ui.tokens.space[2]`.
- The `animation` shorthand: set `animation_name` with
  `reflex_components_ui.style.keyframes({...})` and the longhands.
- `background` with layers or bound to state: use `background_color`,
  `background_image` and the other longhands.
- Selectors that reach another element: see section 8.

## Tailwind

With `rx.plugins.TailwindV4Plugin()`, a utility in `class_name` beats the
component's styles. Use it for one-off layout if the project already uses
Tailwind; otherwise stay with props and tokens.
