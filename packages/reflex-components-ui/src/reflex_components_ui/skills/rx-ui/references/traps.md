# Traps

Each of these has cost an agent time. Check your page against them.

## Event names differ between components

`rx.ui.switch`, `rx.ui.checkbox`, `rx.ui.select`, `rx.ui.radio_group`,
`rx.ui.segmented_control`, `rx.ui.tabs` and the inputs take `on_change`.
`rx.ui.checkbox_group`, `rx.ui.checkbox_cards`, `rx.ui.radio_cards` and
`rx.ui.accordion` take `on_value_change`. An unknown event name is an error
at compile time, but the right name and payload are on the component's page,
under Events: read it rather than guess.

## A part that renders no element drops what you give it

The root of a select, dialog, alert dialog, drawer, popover, menu and hover
card holds state and renders no element. `aria_label`, `class_name`,
`style`, `custom_attrs` and DOM events such as `on_click` given to it reach
no element.

- In a composed select, dialog or menu, give them to the trigger or the
  content, not the root: `rx.ui.select.trigger(aria_label="Plan")`.
- A shortcut may route them for you: `rx.ui.select([...], aria_label="Plan")`
  hands them to its trigger. Don't assume it for another component.
- Each page's "Attributes" line says where each of `aria_label`, `id`,
  `class_name`, `style` and `on_click` lands.

## An unknown keyword is a CSS property

A keyword argument that isn't a prop or an event is read as a style, so a
misspelled prop or an HTML attribute a component doesn't take fails as
`StyleError: unknown CSS property "title"`. Pass an attribute through
`custom_attrs={"title": "..."}`, or check the prop's name on the page. A
prop of other components says so instead:
`StyleError: rx.ui.text.kbd: no prop "truncate", and no CSS property of that
name. rx.ui.blockquote, rx.ui.code, rx.ui.heading and 10 others take it.`

## A shadow token set to `none` in your own CSS

Components compose shadow tokens into lists (a radio button's ring, then
`var(--shadow-1)`), and `none` is no layer of a list: the whole list is
dropped. An rx.ui style compiles `"--shadow-1": "none"` to `0 0 #0000`; in a
stylesheet of your own, write `0 0 #0000` yourself.

## Two breakpoint scales

`size=rx.breakpoints(md="3")` (a prop) switches at Radix's 1024px;
`padding=rx.breakpoints(md="24px")` (a style) at the app's 62em (992px). See
[styling.md](styling.md#5-two-breakpoint-scales). Use one kind for one
layout.

## A color scale used only outside rx.ui is never defined

`rx.ui.tokens.accent` and `rx.ui.tokens.gray` are defined on every page. A
scale by name, `rx.ui.tokens.scale("ruby")[9]` or `rx.color("ruby", 9)`, is
`var(--ruby-9)`, and its CSS is imported only by an rx.ui style that uses it.
Given only to a chart (`rx.recharts.line(stroke=rx.color("ruby", 9))`) or to
another non-rx.ui component, it is undefined, and the line has no color.

- Use `rx.ui.tokens.accent[9]` or `rx.ui.tokens.gray[9]`, which are always
  defined, or
- also use the scale in an rx.ui style on the same page, such as the swatch of
  the chart's legend: `rx.ui.box(background_color=rx.ui.tokens.scale("ruby")[9], ...)`.

## Lengths need a unit

`rx.ui.flex(gap="3")` and `width="100"` are errors, where `rx` silently
dropped them. Use `spacing="3"` (the prop), `gap=rx.ui.tokens.space[3]`, or
`gap="12px"`. Radix's `p`, `px`, `m`, `mt`... are errors too, except on
`rx.ui.inset` and the cells of `rx.ui.table`.

## A trigger renders as its one child

`rx.ui.tooltip`, `rx.ui.dialog.trigger`, `rx.ui.popover.trigger`,
`rx.ui.hover_card.trigger` and the menu triggers take exactly one element
child, such as `rx.ui.button(...)`, and render as it. Text or two children is
an error.

## Controlled without its event never changes

`rx.ui.switch(checked=State.on)` without `on_change` shows `State.on` and
ignores clicks. Pass the event, or use `default_checked`.

## `as_child` and `as_` are compile-time

`as_child` and `as_` take literals. To switch elements on state, use
`rx.cond` around two components.

## A component held in state

A component created in an event handler and kept in a state var never
reaches the compiler, so its compiled styles don't exist. Render components
in the page and drive them with state, `rx.cond` and `rx.foreach`.

## Both `rx` and `rx.ui` on one page

They mix, but their themes are separate: `rx.theme(...)` themes `rx`
components, `UIPlugin(theme=rx.ui.Theme(...))` themes `rx.ui`. Give both the
same accent and radius, or move the page to `rx.ui` entirely.
