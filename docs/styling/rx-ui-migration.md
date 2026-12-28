# Migrating to rx.ui

`rx.ui` has the components of `rx` that are built on Radix Themes, with the
same props and a static stylesheet compiled in the app's own build. A
component with behaviour, such as a menu, a dialog or a select, renders the
parts of [UI SDK](https://ui-sdk.dev); the others are plain HTML elements, and
the form controls among them work before JavaScript has run. Moving an app is
one command, plus the short list of items the command reports.

## What changes

- `rx.text(...)` becomes `rx.ui.text(...)`, and the same for every component
  `rx.ui` has, namespace members such as `rx.select.root` and aliases such as
  `rx.input` included. `rx.el`, `rx.icon`, `rx.foreach`, `rx.cond` and the
  other components that are not Radix's stay as they are.
- The theme moves from `RadixThemesPlugin(theme=rx.theme(...))` (or the older
  `rx.App(theme=rx.theme(...))`) to `rx.plugins.UIPlugin(theme=rx.ui.Theme(...))`
  in `rxconfig.py`. `rx.ui` components need `UIPlugin`, which compiles their
  styles with [StyleX](https://stylexjs.com) in the app's own build.
- `RadixThemesPlugin` goes once no Radix component is left, and the Radix
  Themes stylesheet goes with it.
- Styles are compiled ahead of time. A style `rx.ui` cannot compile, such as a
  nested selector, is an error where the component is created, with the
  style to use instead.

`rx.ui` comes with the `ui` extra:

```bash
pip install 'reflex[ui]'
```

## The command

Run it from the root of the app, the directory that holds `rxconfig.py`:

```bash
python -m reflex_components_ui.migrate .
# or, in a uv project
uv run python -m reflex_components_ui.migrate .
```

| Option | What it does |
| --- | --- |
| `--check` | Changes nothing: reports, and exits with 1 when a file would change. |
| `--diff` | Prints the changes as a unified diff. |
| `--fix-spacing` | Also rewrites the margin and padding props of Radix (see `spacing` below). |

The files are parsed and edited where a change is needed; the rest of a file,
comments and formatting included, is kept as it is. An edit that adds code,
such as the plugin in `rxconfig.py`, is not formatted, so run your formatter
afterwards. Run it on a directory without `rxconfig.py`, or on single files, to
migrate part of an app: `rxconfig.py` is then left alone.

Each item of the report is a line `path:line:column: [kind] message`. A style
is checked by building the `rx.ui` component from the values written in the
call, so the message of a `style` or `spacing` item is the error `rx.ui` itself
raises.

## The reported items

| Kind | What it is | What to do |
| --- | --- | --- |
| `spacing` | A margin or padding prop of Radix (`m`, `mx`, `my`, `mt`, `mr`, `mb`, `ml`, `p`, `px`, `py`, `pt`, `pr`, `pb`, `pl`) given to a component that does not declare it, as a keyword or a style key. `rx` passes it on as a CSS key, which the browser ignores, so the page has no such spacing today. `rx.ui` refuses it. | Remove it to keep the page as it is, or write the style the message names, such as `padding_top="var(--space-2)"` for `pt="2"` and `margin_x="calc(-1 * var(--space-3))"` for `mx="-3"`. `--fix-spacing` writes it for string values. Either way, the page gains spacing it never had. `rx.ui.inset`, `rx.ui.table.cell` and `rx.ui.table.row_header_cell` declare these props and keep them. |
| `style` | A style `rx.ui` cannot compile: a nested selector such as `"& > div"`, a `background` or `border` that is more than one color, image or set of parts, the `animation` shorthand, a property that does not exist (rx passes those on), `rx.container(stack_children_full_width=True)`, or a `background` bound to state. | Do what the message says: style the child component itself, set the longhands (`background_color`, `background_image`, `animation_name` with `keyframes(...)`, ...), fix the name, give the stacks `width="100%"`. A `background=State.color` becomes `background_color=State.color` when it holds a color. |
| `state` | A component built in a state (a field or a computed var holding a component) whose styles have conditions, such as the hover of a button. A component held in state is rendered in the browser, where no compiled style applies, so `rx.ui` refuses it. The call is left on `rx`. | Render the component in the page and show it with `rx.cond`, or keep it on `rx`. |
| `unit` | A length written as a number without a unit, such as `padding="4"` or `gap="3"` on a component that does not take a step of the spacing scale there. It is not valid CSS, so the browser drops it from `rx`; `rx.ui` compiles it to pixels. | Remove it to keep the page as it is, or give it a unit. `spacing="3"` on a stack or a flex is a step of the scale in both. |
| `important` | A style value with `!important`, there to beat the styles of Radix Themes. | Remove it: `rx.ui` merges the style of an element over the component's own. |
| `radix-class` | A class name of Radix Themes (`rt-...`) in a Python string or in a stylesheet. No `rx.ui` component carries those classes. | Style the component through its props and `style`, or give it a `class_name` of your own. |
| `prop` | A prop whose effect changes: `html_for` and `form` on `rx.text` and `rx.text.span` now render (a label names its control); `type` and `scroll_hide_delay` of `rx.scroll_area` and `orientation` and `loop` of `rx.checkbox_group` and `rx.checkbox_cards` have no effect; `position="item-aligned"` of a select is placed as `"popper"`. | Nothing, unless the page relied on the old behaviour. |
| `theme` | An option of `rx.theme` that `rx.ui.Theme` does not take (children, `style`, ...), left out of the theme of `UIPlugin`; or a theme that is not an `rx.theme(...)` call. | Render the child in a page, or wrap the page in `rx.ui.theme(...)`. |
| `config` | What `rxconfig.py` could not take: no `rx.Config(...)` call, `plugins` that is not a list, or `RadixThemesPlugin` kept because Radix components remain, with where each of them is. | Add `rx.plugins.UIPlugin()` yourself, or migrate the components listed and run the command again. |
| `kept` | A Radix component the command does not migrate: imported from `reflex_components_radix`, reached as `rx.radix...`, a member `rx.ui` lacks, or an import of a component that a state keeps on `rx`. Each keeps `RadixThemesPlugin`. | Use the `rx.ui` component, or keep both systems (see below). |
| `unresolved` | Code the command cannot follow: the `reflex` module passed on as a value (`page(rx)`), a function whose parameter or local has the name of the `reflex` module or of a component imported from it, `from reflex import *`, props passed with `**`, or a `style` named by a variable that is not a dict assigned once at the top of a module of the app. | Check those calls for the items above by hand. |
| `skipped` | A file that does not parse. | Fix it and run the command again. |

## Keeping both systems on one page

Nothing forces a whole app to move at once:

- The two systems render side by side on a page. The theme of `UIPlugin` is
  applied inside the one of Radix Themes, so an `rx.ui` component inside an
  `rx` one, or the reverse, takes the theme of `UIPlugin`. The rules of the
  Radix stylesheet that style components select its `rt-*` classes, which
  `rx.ui` components do not carry.
- Keep `RadixThemesPlugin` in `plugins` beside `UIPlugin` while any `rx`
  component remains: the command does that, and lists what keeps it. Give
  both plugins the same theme so the two systems look alike.
- Migrate a page at a time by running the command on its files, then on the
  root once the last page is done, which removes `RadixThemesPlugin`.
- The two stylesheets differ in the cascade: the styles of `rx.ui` are in the
  cascade layer `reflex-ui`, which unlayered CSS beats, Radix Themes and an
  app stylesheet included.

## What it gains

Measured on the kitchen sink of the Reflex benchmarks, a settings page with 44
of the components (`examples/pages`, `uv run reflex-bench run --suite pages`).
Written on `rx` and migrated by the command, it is the same app as the one
written on `rx.ui`: the compiled page differs in nothing but the names of the
app and of its state.

| | `rx` | `rx.ui` |
| --- | --- | --- |
| JavaScript, gzipped | 240.7 kB | 269.2 kB |
| CSS, gzipped | 82.4 kB | 22.7 kB |
| Everything the page loads, gzipped | 335.6 kB | 308.5 kB |
| Scripts that contain Emotion | 4 | 0 |
| Lighthouse mobile score, simulated throttling | 0.97 | 1.00 |
| Largest contentful paint, simulated | 1.21 s | 0.91 s |
| Total blocking time, simulated | 182 ms | 13 ms |
| Lighthouse mobile score, DevTools throttling | 0.86 | 1.00 |
| Largest contentful paint, DevTools | 1.80 s | 1.47 s |
| Total blocking time, DevTools | 487 ms | 64 ms |
| Layout shift | 0 | 0 |

The sizes are of one production build each. The page of `rx.ui` loads more
JavaScript than the one of `rx`, the parts of UI SDK its menus, dialogs,
select and other components with behaviour render, and far less CSS. The
Lighthouse figures, the median of five audits on a shared 4-core virtual
machine, were taken before the behaviour of `rx.ui` moved to UI SDK, when its
page loaded 171.1 kB of JavaScript.

The page looks the same except where the `rx` page does not do what its code
asks, which `rx.ui` does:

- `rx.flex(gap="3")`, `rx.grid(gap="6")` and `rx.center(padding="4")` give
  lengths without a unit, which the browser drops from `rx`; `rx.ui` makes
  them pixels. The command reports each as a `unit` item.
- `rx.scroll_area(..., style={"height": "160px"})` grows with its content in
  `rx`, which squeezes the card above it in the same stack and cuts its text;
  `rx.ui.scroll_area` is 160px tall and scrolls.
- `rx.center` leaves its children at the start here; `rx.ui.center` centers
  them.
