---
title: "Styling rx.ui Components"
meta_description: "How rx.ui styles compile to static CSS: typed style, hover and condition blocks, responsive values, tokens, state-bound values and their cost, cascade layers and Tailwind."
---

```python exec
import reflex as rx
from reflex_docs.docgen_pipeline import render_markdown
from reflex_docs.pages.docs.ui_differences import shared_differences_markdown
```

# Styling

An `rx.ui` component takes styles the way an `rx` component does: keyword
arguments, `style`, and `class_name`. The difference is when they are turned
into CSS. `rx.ui` compiles every style while your app compiles, so the browser
receives static class names and a stylesheet, and no style is computed at
runtime.

## How Styles Compile

Each component has a table of styles: a base, then the styles each value of a
prop such as `variant` or `size` selects. Reflex merges them in Python, in this
order, the last one winning a property:

1. the component's base styles,
2. the styles of its props (`variant`, `size`, `color_scheme`, ...),
3. layout props such as `spacing`, `columns` and `direction`, where the component takes them,
4. the style the app's theme gives the element's [slot](#slots),
5. the styles of its slot given by the elements around it, the nearest last,
6. the keyword styles and `style` you pass.

Your style is always last, so it wins over the component's own. The merged
style is emitted as a StyleX declaration in the module that renders the
element:

```python
rx.ui.box("hello", style={"top": "4px"})
```

```js
const sx_3debd41bb2 = stylex.create({ s: {"boxSizing": "border-box", "display": "block", "top": "4px"} });
const sx_3debd41bb2_c = stylex.props(sx_3debd41bb2.s).className;

jsx("div",{className:sx_3debd41bb2_c},"hello")
```

StyleX folds the class name into a string during the build and adds the rules
to the app's stylesheet. No page ships the StyleX runtime. Elements with equal
styles share one declaration and one class string.

`style` may also be a list of styles, each merged over the ones before it.

## Typed `style`

`style` is typed as `StyleProps`: every CSS property under its snake_case name,
with the keywords it takes. A type checker flags a misspelled property or a
keyword a property does not take. At compile time the same mistakes raise a
`StyleError` that names the component:

```python
rx.ui.card(style={"paddng": "1em"})
```

```text
StyleError: rx.ui.card: unknown CSS property "paddng". Did you mean "padding"?
```

A style that holds something a `TypedDict` cannot express, such as a custom
property or a condition like `"@media (pointer: coarse)"`, can be wrapped in
`unchecked` so the type checker lets it pass. It is still checked when it
compiles:

```python
from reflex_components_ui.style import unchecked

rx.ui.box(style=unchecked({"--gap": "8px", "gap": "var(--gap)"}))
```

## Hover and Other Conditions

A block under `_hover`, a pseudo-class such as `":focus-visible"`, an attribute
selector such as `"[data-state=open]"` or an `"@media ..."` query applies its
properties under that condition. Each property inside becomes a conditional
value of that property: no nested selector is generated.

```python demo
rx.ui.box(
    "Hover me",
    style={
        "padding": "12px 16px",
        "border_radius": "8px",
        "background_color": rx.ui.tokens.accent[3],
        "_hover": {"background_color": rx.ui.tokens.accent[5]},
        "@media (prefers-reduced-motion: no-preference)": {
            "transition": "background-color 150ms",
        },
    },
)
```

```python test
def test_ui_styling_hover_condition(demo):
    box = demo.get_by_text("Hover me", exact=True)
    expect(box).to_have_css("padding", "12px 16px")
    expect(box).to_have_css("border-radius", "8px")
    expect(box).to_have_css("background-color", "rgb(244, 240, 254)")
    expect(box).to_have_css("transition-property", "background-color")
    box.hover()
    expect(box).to_have_css("background-color", "rgb(225, 217, 255)")
```

A style that sets a property only under a condition keeps the earlier value
everywhere else. One that sets it outright replaces the earlier conditions too.

## Slots

Every element of `rx.ui` has a slot: the `data-slot` UI SDK renders on it,
such as `select-item` or `tabs-tab`, or else the name you create it by, in
kebab case, such as `button` or `data-list-item`. An inner part is named after
its component, such as `slider-thumb`. `slots` styles the elements inside a
component by their slot, so a parent styles the parts it renders without a
nested selector, each in the states it has:

```python demo
rx.ui.flex(
    rx.ui.select(["Apple", "Grape", "Pear"], default_value="Apple"),
    rx.ui.button("Order"),
    gap="12px",
    slots={
        "select-content": {"min_width": rx.ui.select.vars.anchor_width},
        "select-item": {
            "background_color": {
                "[data-highlighted]": rx.ui.tokens.accent[4],
            },
            "color": {"[data-highlighted]": rx.ui.tokens.accent[12]},
        },
        "button": {"border_radius": "999px"},
    },
)
```

```python test
def test_ui_styling_slots_style_parts(demo, page):
    trigger = demo.get_by_role("combobox")
    expect(trigger).to_have_text("Apple")
    expect(demo.get_by_role("button", name="Order")).to_have_css(
        "border-radius", "999px"
    )
    trigger.click()
    listbox = page.get_by_role("listbox")
    expect(listbox.get_by_role("option")).to_have_text(["Apple", "Grape", "Pear"])
    grape = listbox.get_by_role("option", name="Grape")
    grape.hover()
    expect(grape).to_have_attribute("data-highlighted", "")
    expect(grape).to_have_css("background-color", "rgb(235, 228, 255)")
    # The list is at least as wide as the trigger it is anchored to.
    expect(page.locator('[data-slot="select-content"]')).to_have_css(
        "min-width", trigger.evaluate("el => getComputedStyle(el).width")
    )
    grape.click()
    expect(trigger).to_have_text("Grape")
```

Every `rx.ui` component takes `slots`: `rx.ui.theme`, to style part of a
page, and the theme of the app, to style every page:

```python
# rxconfig.py
rx.plugins.UIPlugin(
    theme=rx.ui.Theme(slots={"card": {"box_shadow": "none"}}),
)
```

The theme of the app gives the slot `theme` to the element around every
page, as to each `rx.ui.theme` in a page.

A slot's style goes over the component's look and under the element's own
style. The slots of an element nearer to it win over those further out, which
win over the app's. A slot that no element has raises a `StyleError` where the
slots are given, `rx.ui.Theme(...)` in `rxconfig.py` included, and names the
slot of an element you named as you create it:

```text
StyleError: rx.ui.box: no element has the slot "tabs-trigger". rx.ui.tabs.trigger has the slot "tabs-tab".
```

The slots are applied while the page compiles, to the elements inside the
component as you created them: an element passed to two components with
`slots` takes the styles of both.

### CSS Variables of UI SDK

UI SDK sets CSS variables on the parts it places and measures, such as the
width of the trigger a popup opens from. A component built on UI SDK names
them under `vars`, as values of a style: `rx.ui.popover.vars.anchor_width` is
`"var(--anchor-width)"`. They are the variables UI SDK documents for the
component, such as `rx.ui.tabs.vars.active_tab_left` and
`rx.ui.select.vars.available_height`.

## Responsive Values

A list or `rx.breakpoints(...)` as the value of a style property compiles to
media queries on the app's breakpoints, as it does for `rx` components:

```python demo
rx.ui.box(
    "Resize the window",
    style={
        "padding": "12px",
        "color": "white",
        "background_color": rx.breakpoints(initial="tomato", sm="teal", lg="indigo"),
    },
)
```

```python test
def test_ui_styling_value_per_breakpoint(demo, page):
    box = demo.get_by_text("Resize the window", exact=True)
    expect(box).to_have_css("color", "rgb(255, 255, 255)")
    for width, color in [
        (1280, "rgb(75, 0, 130)"),
        (800, "rgb(0, 128, 128)"),
        (400, "rgb(255, 99, 71)"),
    ]:
        page.set_viewport_size({"width": width, "height": 720})
        expect(box).to_have_css("background-color", color)
```

A prop given per breakpoint, such as `size=rx.breakpoints(initial="1", md="3")`,
uses the breakpoints of Radix Themes, as `rx` components do: 520, 768, 1024,
1280 and 1640px for `xs` to `xl`.

```python demo
rx.ui.button("Responsive size", size=rx.breakpoints(initial="1", sm="2", md="3"))
```

```python test
def test_ui_styling_prop_per_radix_breakpoint(demo, page):
    button = demo.get_by_role("button", name="Responsive size")
    for width, height in [(1280, "40px"), (900, "32px"), (600, "24px")]:
        page.set_viewport_size({"width": width, "height": 720})
        expect(button).to_have_css("height", height)
```

## Tokens

`rx.ui.tokens` names every design token of the theme as the `var()` of its
custom property, so a token goes wherever a CSS value does:

```python demo
rx.ui.box(
    "Tokens",
    style={
        "padding": f"{rx.ui.tokens.space[2]} {rx.ui.tokens.space[4]}",
        "border_radius": rx.ui.tokens.radius[3],
        "color": rx.ui.tokens.accent.contrast,
        "background_color": rx.ui.tokens.accent[9],
        "box_shadow": rx.ui.tokens.shadow[3],
    },
)
```

```python test
def test_ui_styling_tokens(demo):
    box = demo.get_by_text("Tokens", exact=True)
    expect(box).to_have_css("padding", "8px 16px")
    expect(box).to_have_css("border-radius", "9px")
    expect(box).to_have_css("color", "rgb(255, 255, 255)")
    expect(box).to_have_css("background-color", "rgb(110, 86, 207)")
```

A token follows the theme around the element, so a style written with
`tokens.accent[9]` takes the accent of a nested `rx.ui.theme` or of the
component's `color_scheme`. `rx.color("ruby", 9)` and `tokens.scale("ruby")[9]`
name a fixed scale instead, and import only that scale's CSS. The
[Theming and Tokens](/rx-ui/theming/#tokens) page lists every token.

## Values Bound to State

Styles that depend on state stay compiled. What each kind costs:

```md definition
# A state Var as a style value
`rx.ui.box(width=State.width)` declares `width: var(--v0)` in the compiled
style and sets `--v0` in the element's inline style. The browser recomputes the
style of each element whose custom property changes. A number gets `px`
unless the property takes bare numbers.

# A prop bound to state
`rx.ui.button(variant=State.kind)` compiles one style for each value the prop
takes and indexes them by the state value. Each value carries the whole value
of the properties it sets, so it replaces the others rather than overriding
them. A value outside the prop's type gets the style of the button without
the prop.

# `color_scheme` bound to state
Imports all 26 accent scales, about 21 kB of gzipped CSS, and picks one in the
browser. A literal `color_scheme` imports one.

# A whole style dict from state
`style=State.style_dict` becomes the inline `style` of the element, as on an
`rx` component. Conditions such as `_hover` and responsive values are not
available in it.
```

```python demo exec
class UIStyleState(rx.State):
    width: int = 120
    variant: str = "soft"

    @rx.event
    def grow(self):
        self.width = self.width + 40 if self.width < 320 else 120

    @rx.event
    def cycle(self):
        order = ["solid", "soft", "surface", "outline"]
        self.variant = order[(order.index(self.variant) + 1) % len(order)]


def ui_state_styles():
    return rx.ui.flex(
        rx.ui.button(
            "Grow", on_click=UIStyleState.grow, style={"width": UIStyleState.width}
        ),
        rx.ui.button(
            f"Variant: {UIStyleState.variant}",
            variant=UIStyleState.variant,
            on_click=UIStyleState.cycle,
        ),
        spacing="3",
        align="center",
    )
```

```python test
def test_ui_styling_values_bound_to_state(demo):
    grow = demo.get_by_role("button", name="Grow")
    expect(grow).to_have_css("width", "120px")
    grow.click()
    expect(grow).to_have_css("width", "160px")
    variant = demo.get_by_role("button", name=re.compile("^Variant: "))
    expect(variant).to_have_text("Variant: soft")
    for name in ["surface", "outline", "solid", "soft"]:
        variant.click()
        expect(variant).to_have_text(f"Variant: {name}")
    expect(variant).to_have_css("background-color", "rgba(67, 0, 255, 0.106)")
    variant.click()
    expect(variant).to_have_text("Variant: surface")
    expect(variant).to_have_css(
        "box-shadow", "rgba(43, 0, 208, 0.4) 0px 0px 0px 1px inset"
    )
```

A thousand rows bound to one value that changes cost a little more than they
do with an `rx` component, which swaps one class: about 14.7 ms against
12.7 ms. Rows bound to values of their own cost less.

A whole-style `Var` always wins over a keyword style given beside it: it is an
inline style, and the keyword style is a class. Several of them in a `style`
list are spread in order, each over the ones before it.

## What Is Not Supported

These raise a `StyleError` where the component is created, with the
replacement in the message.

```md definition
# Nested selectors
`{"& > div": {...}}` and other selectors that reach another element. Style the
child component directly, or keep the `rx` component for that element. A
condition on the element itself, such as `_hover` or `"[data-state=open]"`, is
supported.

# The `animation` shorthand
Set `animation_name` and the other longhands. The frames are declared with
`keyframes`, in a style table or in the `style` of an element.

# `background` with more than a color or an image
`background` is split into its longhands at compile time, so a value with
several layers or positions, or one bound to state, must name the longhands:
`background_color`, `background_image`, `background_position`, ...

# Lengths without a unit
`gap="3"` or `width="100"` as a style. `rx` passes the number on to CSS, where
the browser drops it, so `rx.flex(gap="3")` has no gap. `rx.ui` refuses it: write
`gap="3px"`, the step of the space scale `gap=rx.ui.tokens.space[3]`, or the
prop Radix declares for it, `spacing="3"`. Zero, and the properties that take a
plain number such as `line_height`, `opacity`, `z_index` and `flex`, are fine.

# Spacing shorthands of Radix Themes as CSS keys
`m`, `mx`, `my`, `mt`, `mr`, `mb`, `ml`, `p`, `px`, `py`, `pt`, `pr`, `pb` and
`pl` on a component that does not declare them. `rx` passes them on as CSS keys,
which the browser ignores, so `rx.box(pt="2")` has no padding. `rx.ui` refuses
them and names the style that sets the spacing Radix means. `rx.ui.inset` and
the cells of `rx.ui.table` declare them and take them as Radix does.
```

```python
from reflex_components_ui.style import keyframes

rx.ui.box(
    style={
        "animation_name": keyframes({"from": {"opacity": 0}, "to": {"opacity": 1}}),
        "animation_duration": "800ms",
        "animation_iteration_count": "infinite",
    },
)
```

```text
rx.ui.box(pt="2")
StyleError: rx.ui.box: "pt" is not a CSS property, and rx.box ignores it too. Use padding_top="var(--space-2)" (or rx.ui.tokens.space[2]) for the spacing Radix's pt="2" means.
```

The parity allowlist records the difference every component shares:

```python eval notest
rx.box(render_markdown(shared_differences_markdown()))
```

## Beyond a Style Dict

A `style` dict styles one element, under conditions on that element. That
covers more than hover:

```md definition
# Pseudo-elements
`"::before"`, `"::after"`, `"::placeholder"`, `"::selection"`, and the same
after a condition, such as `":hover::after"`.

# Pseudo-classes of the element
`":nth-child(2)"`, `":first-child"`, `":has(> img)"`, `":focus-within"`, and
any state attribute the element has, such as `"[data-open]"`.

# Queries
`"@media (...)"` and `"@container (...)"`, and values per breakpoint.

# Several background layers
`background_image`, `background_size`, `background_position` and
`background_repeat` with comma-separated layers. The `background` shorthand
takes one layer only.
```

What a dict cannot say is a rule that reaches from one element to another:
a child (`"& > div"`), or the state of a parent (`"[data-open] &"`, "the title
of a card while the card is hovered"). Write those in a stylesheet of the
app, and give the elements a `class_name`:

```python
rx.ui.card(
    rx.ui.heading("Night Drive", class_name="track-title"),
    class_name="track-card",
)
```

```css
/* assets/styles.css, given to rx.App(stylesheets=["/styles.css"]) */
.track-card:hover .track-title {
  color: var(--accent-11);
}
[data-slot="accordion-trigger"][data-open] > .chevron {
  rotate: 180deg;
}
```

The rules of `rx.ui` are in the `reflex-ui` cascade layer, and a stylesheet of
the app is in none, so its rules win over the components' own whatever their
specificity, without `!important` (see
[Cascade Layers](#cascade-layers-and-tailwind)). A token is a custom property,
so `var(--accent-11)` in a stylesheet follows the theme as `tokens.accent[11]`
does in a style.

## Cascade Layers and Tailwind

`UIPlugin` declares the order of the cascade layers once:

1. the resets: Reflex's and Tailwind's `theme` and `base` layers,
2. `reflex-ui`: the styles of the `rx.ui` components, merged with your `style`,
3. Tailwind's `components` and `utilities` layers.

CSS that is in no layer, such as your own stylesheets, Emotion styles and Radix
Themes, beats all of them.

With Tailwind v4 (`rx.plugins.TailwindV4Plugin()`), which emits its layers
natively, a utility class in `class_name` beats the component's styles:

```python demo
rx.ui.button("Tailwind wins", class_name="rounded-none bg-[var(--grass-9)]")
```

```python test
def test_ui_styling_tailwind_class_wins(demo):
    button = demo.get_by_role("button", name="Tailwind wins")
    expect(button).to_have_css("border-radius", "0px")
    expect(button).to_have_css("background-color", "rgb(70, 167, 88)")
```

Tailwind v3 does not use native cascade layers: its CSS is unlayered, so it
wins over every `rx.ui` style, including the component's own base styles. The
element's own `class_name` is joined to its compiled classes either way.

## Dynamic Components

`rx.ui` styles are compiled by StyleX in the build, from the modules the
compiler writes. A component created in an event handler and held in state is
serialized to the browser and never reaches StyleX, so:

- its literal styles fall back to an inline `style`,
- anything conditional or bound to state, which includes the styles of most
  buttons and form controls, raises a `StyleError` that says to render the
  component in a page.

Render the component in the page and drive it with state instead:
`rx.cond`, `rx.foreach` and props bound to state are compiled as usual.
