---
name: rx-ui
description: Builds Reflex interfaces in Python with rx.ui, the compiled components of reflex-components-ui. Covers choosing the component for each job, the Python API (namespaces, parts, props, events and their payloads), state, styling with tokens, props, keyword and typed styles, state selectors and the two breakpoint scales, naming every control, the traps that cost time, and testing with Playwright by role and name. Use whenever a Reflex project imports rx.ui, has reflex-components-ui or reflex[ui] installed, has UIPlugin in rxconfig.py, or the user mentions rx.ui.
---

# Build with rx.ui

`rx.ui` is a set of Reflex components. Each takes the props of the `rx`
component of the same name, so `rx.button(...)` becomes `rx.ui.button(...)`.
Its styles compile to static CSS while the app compiles, and a component with
behaviour (select, menu, dialog, popover, tooltip, tabs, accordion, slider)
renders the parts of UI SDK, which handle keyboard, focus and ARIA. You write
Python only.

## Read first

The docs of the installed version ship in the package, as Markdown:

- Run `python -m reflex_components_ui.agents docs` (with the project's runner,
  such as `uv run`) to print their directory. `llms.txt` there is the index:
  read it first. It has the conventions and the list of components.
- Then read only the pages of the components you use, such as
  `components/select.md`. Each lists the parts and what each renders, where
  `aria_label`, `id`, `class_name`, `style` and `on_click` end up, every prop,
  every event with the arguments its handler receives, and the attributes to
  style each state by.
- Don't read the package's source to learn the API: the pages are generated
  from it. When a page doesn't answer, compile a small page and look (see
  [references/testing.md](references/testing.md)).

If the project doesn't have rx.ui yet: install `reflex[ui]` with the
project's package manager and add `rx.plugins.UIPlugin()` to `plugins` in
`rxconfig.py`. A compile stops without the plugin.

## Pick your path

1. **Build an interface**, like a dashboard, a settings page or a form: read
   [references/build-interface.md](references/build-interface.md). It has
   the table of which component does which job.
2. **Wire state and events**: [references/state-and-events.md](references/state-and-events.md).
3. **Style it**: [references/styling.md](references/styling.md).
4. **Build a component rx.ui doesn't ship**, like a knob, a stepper or a
   rating of your own: [references/new-components.md](references/new-components.md).

Every path ends the same way:

5. **Name every control**: [references/accessibility.md](references/accessibility.md).
6. **Check the traps**: [references/traps.md](references/traps.md).
7. **Test it**: [references/testing.md](references/testing.md).

## Rules

- **Use `rx.ui` for every component it ships.** Don't mix in `rx.select`,
  `rx.dialog` or a hand-built `rx.el.div(role="listbox")` for a job an rx.ui
  component does: see the table in build-interface.md. `rx.el` elements are
  fine for plain markup; `rx.ui.box`, `rx.ui.flex` and `rx.ui.text` are their
  styled counterparts.
- **A new component is built in Python, from UI SDK's primitives.** In this
  order: render a primitive UI SDK already has with parts of your own
  (`rx.ui.primitives.slider.create_parts(...)`); else define one from UI
  SDK's behaviours (`rx.ui.define_primitive`, `rx.ui.slot`,
  `rx.ui.core.create_roving_focus`...); and only for logic that reads better
  in JavaScript, a module of your own (`rx.ui.js.module("js/knob.js")`), used
  by the primitive. Never a React component or a `role=` element written by
  hand for keys, focus, drag or ARIA that UI SDK has.
- **Icons are `rx.icon`.** `rx.icon("plus")` (Lucide) is rx.ui's icon set, and
  goes in any rx.ui component: `rx.ui.button(rx.icon("plus"), "Add")`. "Use
  rx.ui" never means "avoid `rx.icon`", `rx.cond`, `rx.foreach` or `rx.el`.
  Never draw an icon as hand-written SVG.
- **Parts nest as the page's Parts table says.** A namespace such as
  `rx.ui.select` has parts (`.root`, `.trigger`, `.content`, `.item`);
  calling the namespace builds the usual composition. Use the parts when you
  need what the shortcut doesn't pass on, such as a name on the trigger.
- **Events are named per component.** `on_change` on a switch, a select or a
  radio group, `on_value_change` on a checkbox group or radio cards. Read the
  Events table of the page; the handler takes the arguments it lists, or
  fewer.
- **Default or controlled.** `default_value`, `default_checked` or
  `default_open` to start; `value`, `checked` or `open` bound to a state var,
  plus the event that updates it, to control.
- **Name every control** with a visible label or `aria_label`, on the part
  that renders the control. A part that renders no element drops it.
- **Style with props first**: `size`, `variant`, `color_scheme`, `radius`,
  `high_contrast`, then layout props (`spacing`, `align`, `justify`,
  `direction`, `columns`), then keyword styles or `style={...}` with
  `rx.ui.tokens`. Never put a state in an inline style; select it with a
  condition key such as `"[data-open]"`.
- **Lengths need units.** `gap="3"` is an error; write `spacing="3"`,
  `gap=rx.ui.tokens.space[3]` or `gap="12px"`.
- **Key lists by a stable value.** In `rx.foreach`, render from a list of
  dicts or ids, not from positions you compute.

## When you're done

1. **Compile.** `reflex compile` (or `uv run reflex compile`) raises every
   `StyleError` and prop error at once. Fix them all.
2. **Write and run the tests** in testing.md: every control by role and name,
   every handler you wired.
3. **Check every value per breakpoint.** `md` is 1024px in a prop
   (`columns=rx.breakpoints(md="3")`) and 62em, 992px, in a style
   (`padding=rx.breakpoints(md="24px")`): see the table in
   [references/styling.md](references/styling.md#5-two-breakpoint-scales).
4. **Report** each command you ran with its exit code, and anything the docs
   got wrong or left out.
