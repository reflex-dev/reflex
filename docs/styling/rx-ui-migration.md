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

## Known differences in behaviour

Everything that intentionally differs between an `rx` component and its `rx.ui`
counterpart, kept in sync with the parity checks of `rx.ui`:

<!-- differences: generated by `uv run python scripts/ui_parity.py differences` -->
### every component

- style `m`, `mx`, `my`, `mt`, `mr`, `mb`, `ml`, `p`, `px`, `py`, `pt`, `pr`, `pb`, `pl`: Where Radix does not declare them, the rx components pass the margin and padding props of Radix Themes on as CSS keys, which the browser ignores: rx.box(pt="2") has no padding. rx.ui refuses them and names the style that sets the spacing Radix means, such as padding_top="var(--space-2)". The components that declare them, rx.ui.inset and the cells of rx.ui.table, take them as Radix does.
- style `length without a unit`: rx passes a length written as a number without a unit, such as gap="3", on to CSS, where the browser drops it: rx.flex(gap="3") has no gap. rx.ui refuses it and names the spellings that work, gap="3px" or the step of the spacing scale gap="var(--space-3)". Zero, the properties that take a plain number (line_height, opacity, z_index, flex) and the props Radix declares, such as spacing, take one as before.

### accordion

- behaviour, `rx.ui`, "opens and closes an item with JavaScript disabled": rx.accordion and rx.ui.accordion are opened by JavaScript: until the page has hydrated, a press on a header does nothing.
- behaviour, `rx.ui`, "the arrow keys, Home and End move between the headers": Tab and Shift+Tab move between the headers of rx.ui.accordion, and Enter and Space open and close an item: UI SDK gives the headers no arrow keys, which the accordion pattern of ARIA leaves optional. rx.accordion also moves between its headers with the arrow keys, Home and End, and `orientation` says which arrow keys do.
- behaviour, `rx`, "opens and closes an item with JavaScript disabled": rx.accordion and rx.ui.accordion are opened by JavaScript: until the page has hydrated, a press on a header does nothing.
- behaviour, `rx.ui`, "Tab stops on every header, and not on a disabled one": UI SDK keeps the header of a disabled item of rx.ui.accordion focusable, and says it is disabled with `aria-disabled`, so that a screen reader finds it: Tab stops on it, and pressing it opens nothing. rx.accordion disables the button of the header, which Tab passes.

### alert_dialog

- behaviour, `rx`, "what it holds is in the server render": rx.alert_dialog and rx.ui.alert_dialog are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the alert dialog holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx`, "opens and closes with JavaScript disabled": rx.alert_dialog and rx.ui.alert_dialog are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the alert dialog holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "what it holds is in the server render": rx.alert_dialog and rx.ui.alert_dialog are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the alert dialog holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "opens and closes with JavaScript disabled": rx.alert_dialog and rx.ui.alert_dialog are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the alert dialog holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "has the role, the name and the description of an alert dialog": The trigger of rx.ui.alert_dialog says that it opens a dialog (`aria-haspopup`) and names it while it is open (`aria-controls`), but not whether it is open: it has no `aria-expanded`, and says its state in `data-open` and `data-closed` rather than `data-state`. The trigger of rx.alert_dialog has `aria-expanded`.
- style, `pointer-events`: While it is open rx.alert_dialog takes the pointer off the rest of the page with a style on the body. rx.ui.alert_dialog makes the page behind it inert instead, which takes the pointer, the keyboard and assistive technology off it without a style.
- style, `position`, `margin-top`, `margin-right`, `margin-bottom`, `margin-left`, `max-height`: The panel of rx.ui.alert_dialog is the dialog itself, in the top layer: fixed, centred by its margins in the room the overlay of Radix Themes leaves around it, and no taller than that room, so a tall panel scrolls inside itself. The panel of rx.alert_dialog sits in an overlay that scrolls. The panel is drawn on the same pixels.
- style, `height`: A panel of rx.ui.alert_dialog taller than the room the overlay of Radix Themes leaves around it is no taller than that room, and scrolls what it holds. rx.alert_dialog grows the panel and scrolls the overlay around it.

### alert_dialog.description

- prop `size`, `weight`, `align`, `trim`, `truncate`, `wrap`, `color_scheme`, `high_contrast`: rx.alert_dialog.description declares none of the props of text, so it passes them on as CSS keys, which the browser ignores. rx.ui.alert_dialog.description is text as in Radix Themes and takes them.

### alert_dialog.title

- prop `size`, `weight`, `align`, `trim`, `truncate`, `wrap`, `color_scheme`, `high_contrast`: rx.alert_dialog.title declares none of the props of a heading, so it passes them on as CSS keys, which the browser ignores. rx.ui.alert_dialog.title is a heading as in Radix Themes and takes them.

### avatar

- behaviour, `rx`, "the fallback is in the server render": rx.avatar renders its fallback and its image once JavaScript has run: the server sends an empty placeholder. rx.ui.avatar sends its fallback, so the page shows the avatar before it is hydrated.
- behaviour, `rx`, "shows a loaded image and the fallback without JavaScript": rx.avatar shows neither its image nor its fallback with JavaScript disabled. rx.ui.avatar shows its fallback; UI SDK shows the image in its place once the page has hydrated.
- behaviour, `rx.ui`, "shows a loaded image and the fallback without JavaScript": UI SDK keeps the image of rx.ui.avatar hidden until it has loaded, which it learns once the page has hydrated: with JavaScript disabled the avatar shows its fallback. rx.avatar shows neither.
- pixels, size-responsive-large@800: When the size of rx.avatar grows at a breakpoint from one of the four small sizes to a larger one, Radix Themes keeps the smaller letters the small size has for a fallback of two letters. rx.ui.avatar gives the two letters the size they have in an avatar of the larger size alone.
- style, `font-size`, `line-height`: When the size of rx.avatar grows at a breakpoint from one of the four small sizes to a larger one, Radix Themes keeps the smaller letters the small size has for a fallback of two letters. rx.ui.avatar gives the two letters the size they have in an avatar of the larger size alone.

### blockquote

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.blockquote passes them on as CSS keys, which the browser ignores; rx.ui.blockquote takes them as Radix does.

### button

- prop `focusable_when_disabled`, `pending_announcement`: UI SDK's button adds them: focusable_when_disabled keeps a disabled button in the order of Tab with aria-disabled, so it can hold the focus and host a tooltip that says why, and pending_announcement is what a screen reader hears while a handler that returns a Promise runs. rx.button has neither.
- behaviour, `rx.ui`, "is a button with its text in the server render": UI SDK's button says it is disabled with the presence attribute data-disabled="", where rx.button writes data-disabled="true". The styles of rx.ui.button select the attribute, whatever its value.
- a11y, disabled-true_holds-link: A disabled rx.button rendered as a link stays an active link that navigates. rx.ui.button renders UI SDK's button, which marks a disabled link aria-disabled and keeps it from navigating.

### checkbox

- behaviour, `rx`, "is checked by a click with JavaScript disabled": rx.checkbox is a button that JavaScript turns into a checkbox: until it has run, a click does nothing. rx.ui.checkbox is a native input, which is checked by a click on it or on its label with or without JavaScript.
- behaviour, `rx.ui`, "Enter on a checkbox does not submit its form": rx.ui.checkbox is a native input, and the browser submits a form when Enter is pressed in one of its inputs, a checkbox included. rx.checkbox swallows the key. Space toggles both, and Enter toggles neither.
- a11y, *: A checked rx.checkbox holds its check as an image without a name, which a screen reader may announce inside the checkbox. rx.ui.checkbox is one native input: its check is drawn by its styles and is nothing to the accessibility tree, which has the role, the name and the state of the checkbox alone.
- style, `background-color`, `vertical-align`, `overflow-x`, `overflow-y`: The check of rx.checkbox is an icon, an svg element drawn in its color. The check of rx.ui.checkbox is drawn by the checkbox itself: a box of the size and the color of the icon, cut to its shape by a mask. It paints the same.

### checkbox_cards

- behaviour, `rx`, "checks its cards with JavaScript disabled": The checkboxes of rx.checkbox_cards are buttons that JavaScript turns into checkboxes: until it has run, a click does nothing. The checkbox of a card of rx.ui.checkbox_cards is a native input, which a click on the card checks with or without JavaScript.
- behaviour, `rx.ui`, "Tab stops once in each group": The cards of rx.ui.checkbox_cards hold native checkboxes, and Tab stops on each of them, as it does on every checkbox of a page. rx.checkbox_cards takes one stop for the whole group and moves through it with the arrow keys.
- behaviour, `rx.ui`, "the arrow keys move through a group": The browser does not move between checkboxes with the arrow keys: in rx.ui.checkbox_cards Tab and Shift+Tab do, and `orientation`, `loop` and the direction of `dir` for the arrow keys have nothing to say. rx.checkbox_cards moves the focus with the arrow keys.
- behaviour, `rx`, "Tab reaches every card that is not disabled": rx.checkbox_cards takes one Tab stop for the whole group. In rx.ui.checkbox_cards every card is a stop, as native checkboxes are.
- behaviour, `rx.ui`, "hands over the checked values in the order they were checked in": `on_value_change` of rx.ui.checkbox_cards hands over the values of the checked cards in the order of the cards, whatever the order they were checked in: the group keeps no state of its own and reads its checkboxes. rx.checkbox_cards appends each value as it is checked.
- a11y, *: The checkbox of a checked card of rx.checkbox_cards holds its check as an image without a name. The checkbox of a card of rx.ui.checkbox_cards is one native input: its check is drawn by its styles and is nothing to the accessibility tree.
- style, `background-color`, `vertical-align`, `overflow-x`, `overflow-y`: The check of rx.checkbox_cards is an icon, an svg element drawn in its color. The check of rx.ui.checkbox_cards is drawn by the checkbox itself: a box of the size and the color of the icon, cut to its shape by a mask. It paints the same.

### checkbox_cards.root

- prop `aria_label`, `aria_labelledby`: rx.checkbox_cards.root renders aria_label and aria_labelledby as attributes without declaring them. rx.ui.checkbox_cards.root declares them, as the name of the group.

### checkbox_group

- behaviour, `rx`, "checks its items with JavaScript disabled": The items of rx.checkbox_group are buttons that JavaScript turns into checkboxes: until it has run, a click does nothing. The items of rx.ui.checkbox_group are native checkboxes, which a click checks with or without JavaScript.
- behaviour, `rx.ui`, "Tab stops once in each group": The items of rx.ui.checkbox_group are native checkboxes, and Tab stops on each of them, as it does on every checkbox of a page. rx.checkbox_group takes one stop for the whole group and moves through it with the arrow keys.
- behaviour, `rx.ui`, "the arrow keys move through a group": The browser does not move between checkboxes with the arrow keys: in rx.ui.checkbox_group Tab and Shift+Tab do, and `orientation`, `loop` and the direction of `dir` for the arrow keys have nothing to say. rx.checkbox_group moves the focus with the arrow keys.
- behaviour, `rx`, "Tab reaches every checkbox that is not disabled": rx.checkbox_group takes one Tab stop for the whole group. In rx.ui.checkbox_group every checkbox is a stop, as native checkboxes are.
- behaviour, `rx.ui`, "hands over the checked values in the order they were checked in": `on_value_change` of rx.ui.checkbox_group hands over the values of the checked items in the order of the items, whatever the order they were checked in: the group keeps no state of its own and reads its checkboxes. rx.checkbox_group appends each value as it is checked.
- a11y, *: A checked item of rx.checkbox_group holds its check as an image without a name. An item of rx.ui.checkbox_group is one native input: its check is drawn by its styles and is nothing to the accessibility tree.
- style, `background-color`, `vertical-align`, `overflow-x`, `overflow-y`: The check of rx.checkbox_group is an icon, an svg element drawn in its color. The check of rx.ui.checkbox_group is drawn by the checkbox itself: a box of the size and the color of the icon, cut to its shape by a mask. It paints the same.

### checkbox_group.root

- prop `aria_label`, `aria_labelledby`: rx.checkbox_group.root renders aria_label and aria_labelledby as attributes without declaring them. rx.ui.checkbox_group.root declares them, as the name of the group.

### code

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.code passes them on as CSS keys, which the browser ignores; rx.ui.code takes them as Radix does.

### color_mode

- a11y, *: rx.color_mode.button is an icon button without a name, which a screen reader announces as "button". rx.ui.color_mode.button names itself "Toggle color mode", or "Choose color mode" when it opens the menu of modes, and takes aria_label to name it otherwise.

### color_mode.button

- prop `focusable_when_disabled`, `pending_announcement`: UI SDK's button adds them: focusable_when_disabled keeps a disabled button in the order of Tab with aria-disabled, so it can hold the focus and host a tooltip that says why, and pending_announcement is what a screen reader hears while a handler that returns a Promise runs. rx.button has neither.

### color_mode.switch

- children `*children`: rx.color_mode.switch drops its children, as rx.switch does. rx.ui.color_mode.switch is a native input, which takes none, so it refuses them and names the label to put the text in.

### context_menu

- behaviour, `rx.ui`, "opens from the keyboard on its first item": The arrow keys of rx.ui.context_menu stop on a disabled item, as the menu pattern of ARIA asks: UI SDK keeps it focusable, so that it is announced, and a choice of it does nothing. The arrow keys of rx.context_menu skip it.
- style, `position`, `margin-top`, `margin-right`, `margin-bottom`, `margin-left`, `max-height`, `max-width`: Radix places a menu with a wrapper element it moves by a transform, and the menu inside it has no position, margins or bounds of its own; it is as tall as the room Radix measures. rx.ui.context_menu is placed itself, in the top layer: fixed, where UI SDK puts it beside the pointer, and no taller than the room UI SDK measures. It is drawn on the same pixels.
- style, `pointer-events`: While it is open rx.context_menu takes the pointer off the rest of the page with a style on the body, which what opens it inherits. rx.ui.context_menu sets no such style: a press outside the menu closes it. And the pointer passes through a disabled item of rx.ui.context_menu, which it does not highlight, where rx.context_menu hears the press and ignores it.
- pixels, *@keys: A context menu asked for from the keyboard, with Shift+F10 or the context-menu key, opens where rx.context_menu takes the browser's point for the key to be, the middle of the area. UI SDK opens the menu of rx.ui.context_menu beside the area instead, at its end and level with its top: the same menu, in another place.

### data_list

- style, `flex-direction`, `align-items`, `grid-template-columns`, `grid-column-start`, `width`: When the orientation of rx.data_list changes at a breakpoint, Radix Themes keeps what the orientation before it declared and the new one does not: the direction of a column on the grid of a horizontal list, and the columns and the baseline alignment of a grid on the items of a vertical one, whose labels and values are then as wide as their text. rx.ui.data_list gives each breakpoint the styles of its orientation alone, so a list that turns vertical is the vertical list: labels and values are as wide as the list. Nothing is drawn differently.

### dialog

- behaviour, `rx`, "what it holds is in the server render": rx.dialog and rx.ui.dialog are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what a dialog holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "what it holds is in the server render": rx.dialog and rx.ui.dialog are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what a dialog holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx`, "opens and closes with JavaScript disabled": rx.dialog and rx.ui.dialog are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what a dialog holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "opens and closes with JavaScript disabled": rx.dialog and rx.ui.dialog are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what a dialog holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "has the role, the name and the description of a dialog": The trigger of rx.ui.dialog says that it opens a dialog (`aria-haspopup`) and names the dialog while it is open (`aria-controls`), but not whether it is open: it has no `aria-expanded`, and says its state in `data-open` and `data-closed` rather than `data-state`. The trigger of rx.dialog has `aria-expanded`.
- behaviour, `rx.ui`, "the panel has the box of a dialog of the third size": The panel of rx.ui.dialog is the dialog itself, in the top layer: fixed, in the middle of the room the overlay of Radix Themes leaves around it, and no taller than that room, so a tall panel scrolls inside itself. The panel of rx.dialog sits in an overlay that scrolls. The panel is drawn on the same pixels.
- behaviour, `rx`, "the dark appearance of a theme around a dialog reaches its panel": rx.theme around part of a page does not take an appearance of its own: what is inside follows the color mode of the app, a dialog included. rx.ui.theme does, and a dialog declared inside a dark rx.ui.theme is dark: its panel, what it holds and what is drawn over the page behind it.
- style, `pointer-events`: While it is open rx.dialog takes the pointer off the rest of the page with a style on the body. rx.ui.dialog makes the page behind it inert instead, which takes the pointer, the keyboard and assistive technology off it without a style.
- style, `position`, `margin-top`, `margin-right`, `margin-bottom`, `margin-left`, `max-height`: The panel of rx.ui.dialog is the dialog itself, in the top layer: fixed, centred by its margins in the room the overlay of Radix Themes leaves around it, and no taller than that room, so a tall panel scrolls inside itself. The panel of rx.dialog sits in an overlay that scrolls. The panel is drawn on the same pixels.
- style, `height`: A panel of rx.ui.dialog taller than the room the overlay of Radix Themes leaves around it is no taller than that room, and scrolls what it holds. rx.dialog grows the panel and scrolls the overlay around it.

### dialog.description

- prop `size`, `weight`, `align`, `trim`, `truncate`, `wrap`, `color_scheme`, `high_contrast`: rx.dialog.description declares none of the props of text, so it passes them on as CSS keys, which the browser ignores. rx.ui.dialog.description is text as in Radix Themes and takes them.

### dialog.title

- prop `size`, `weight`, `align`, `trim`, `truncate`, `wrap`, `color_scheme`, `high_contrast`: rx.dialog.title declares none of the props of a heading, so it passes them on as CSS keys, which the browser ignores. rx.ui.dialog.title is a heading as in Radix Themes and takes them.

### drawer

- behaviour, `rx`, "what it holds is in the server render": rx.drawer and rx.ui.drawer are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the drawer holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx`, "opens and closes with JavaScript disabled": rx.drawer and rx.ui.drawer are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the drawer holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx`, "the focus moves into the drawer, and back to its trigger": rx.drawer leaves the focus on its trigger while the drawer is open, so the keyboard and a screen reader start behind it. rx.ui.drawer moves the focus to the first control inside it, and back to the trigger when it closes.
- behaviour, `rx`, "Tab does not reach the page behind an open drawer": With rx.drawer open, Tab goes on through the page behind it. rx.ui.drawer makes the page behind it inert while it is open, and Tab moves through the drawer alone.
- behaviour, `rx.ui`, "what it holds is in the server render": rx.drawer and rx.ui.drawer are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the drawer holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "opens and closes with JavaScript disabled": rx.drawer and rx.ui.drawer are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the drawer holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "has the role, the name and the description of a dialog": The trigger of rx.ui.drawer says that it opens a dialog (`aria-haspopup`) and names it while it is open (`aria-controls`), but not whether it is open: it has no `aria-expanded`, and says its state in `data-open` and `data-closed` rather than `data-state`. The trigger of rx.drawer has `aria-expanded`.
- behaviour, `rx.ui`, "a drawer that is not dismissible is closed by its state alone": A drawer of rx.ui that is not dismissible ignores Escape and a press outside, but its close button still closes it. The close button of rx.drawer does nothing either: only the state the drawer is bound to closes it.
- style, `pointer-events`: While it is open rx.drawer takes the pointer off the rest of the page with a style on the body. rx.ui.drawer makes the page behind it inert instead, which takes the pointer, the keyboard and assistive technology off it without a style.
- style, `color`, `border-top-color`, `border-right-color`, `border-bottom-color`, `border-left-color`, `outline-color`: The overlay of rx.drawer declared inside its portal is rendered at the end of the page, outside the theme, and takes the text color of the page there; the one of rx.ui.drawer stays inside the theme. An overlay holds no text, so nothing is drawn in either color.
- style, `position`, `min-width`, `min-height`: The panel of rx.ui.drawer is laid out by UI SDK in a viewport of its own that covers the page, at the edge it comes from, and slid with `translate`. The panel of rx.drawer is itself fixed at that edge. It is drawn on the same pixels.
- style, `flex-direction`, `max-height`, `box-shadow`, `border-top-left-radius`, `border-top-right-radius`, `border-bottom-left-radius`, `border-bottom-right-radius`: The content of rx.ui.drawer is a panel of the theme, as a dialog's is: a column with the panel's shadow, rounded by the theme's radius on the side away from the edge it comes from, and no taller than nearly the whole page. The content of rx.drawer has no look of its own: an app styles it. A style the app gives the content goes over the panel's.
- pixels, *@open: The panel of an open rx.ui.drawer has a shadow and rounded corners, which the unstyled content of rx.drawer has not.
- style, `opacity`: Where reduced motion is asked for, rx.ui.drawer and what is drawn over the page behind it fade in and out, where they would slide: UI SDK respects the setting. rx.drawer slides whatever the setting.

### dropdown_menu

- behaviour, `rx`, "opens with JavaScript disabled": rx.dropdown_menu and rx.ui.dropdown_menu are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing.
- behaviour, `rx`, "the dark appearance of a theme around a menu reaches it": rx.theme around part of a page does not take an appearance of its own: what is inside follows the color mode of the app, a menu included. rx.ui.theme does, and a menu declared inside a dark rx.ui.theme is dark.
- behaviour, `rx`, "Escape closes only the sub-menu, and a choice in it closes both": Escape in a sub-menu of rx.dropdown_menu closes the whole menu. Escape in a sub-menu of rx.ui.dropdown_menu closes only that sub-menu, giving the focus back to the item that opened it, as the WAI-ARIA menu pattern describes; a second Escape closes the menu.
- behaviour, `rx.ui`, "the arrows, Home, End and typing move through the items, past a disabled one": A disabled item of rx.ui.dropdown_menu can take the focus, as the ARIA pattern of menus asks: the arrow keys stop on it without choosing it, so a screen reader can say it is there. The arrow keys of rx.dropdown_menu pass a disabled item by.
- behaviour, `rx.ui`, "Tab does not leave an open menu": Tab closes an open rx.ui.dropdown_menu and moves the focus on from its trigger, as from any button. rx.dropdown_menu keeps the focus in the menu until it closes.
- behaviour, `rx.ui`, "opens with JavaScript disabled": rx.dropdown_menu and rx.ui.dropdown_menu are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing.
- style, `position`, `margin-top`, `margin-right`, `margin-bottom`, `margin-left`, `max-height`, `max-width`: Radix places a menu with a wrapper element it moves by a transform, and the menu inside it has no position, margins or bounds of its own; it is as tall as the room Radix measures. The menu of rx.ui.dropdown_menu is placed itself, in the top layer: fixed, where UI SDK puts it beside what opens it, and no taller than the room UI SDK measures. It is drawn on the same pixels.
- style, `pointer-events`: While it is open rx.dropdown_menu takes the pointer off the rest of the page with a style on the body, which what opens it inherits. rx.ui.dropdown_menu sets no such style: a press outside the menu closes it. And the pointer passes through a disabled item of rx.ui.dropdown_menu, which it does not highlight, where rx.dropdown_menu hears the press and ignores it.
- pixels, long-true@open: A menu taller than the room the viewport leaves scrolls. rx.dropdown_menu draws a scrollbar of its own over the items, always shown, and widens the menu by the room it takes. The menu of rx.ui.dropdown_menu scrolls natively: the browser draws the scrollbar, in the colors of Radix, and decides its shape and when it shows.
- style, `padding-right`, `width`: rx.dropdown_menu widens a menu that scrolls by the room its own scrollbar takes. The scrollbar of rx.ui.dropdown_menu is the browser's, which takes the room it needs itself.
- pixels in chromium, *side-left*: A menu of rx.ui.dropdown_menu on the left of its trigger is placed by its right edge on a whole pixel, so its text may fall between pixels, and is smoothed differently; rx.dropdown_menu places it by its left edge. The menu is in the same place, on the same pixels.

### form

- behaviour, `rx.ui`, "a message outside its field shows for the field it names": A message of rx.ui.form is an error of the field it is in, as UI SDK has it: one given a `name` outside the fields shows only when it is forced, with `force_match`. rx.form shows it with the reasons of the field it names.
- behaviour, `rx.ui`, "a change forgets the reason, and leaving the control reads it again": Once a submit finds a control of rx.ui.form invalid, UI SDK reads its validity again as its value changes, so its messages follow what is typed: typing into an empty email field says at once that it is not an email. rx.form hides the messages while the value changes, and reads the reason again when the control is left.

### form.label

- prop `name`: Radix's label marks itself valid or invalid by the field its `name` names, in place of the field around it. rx.ui.form.label is a native label that its field points at its control, and it marks no validity of its own, so a name would do nothing: it refuses one.

### form.validity_state

- prop `name`: Radix's validity state hands its children the validity of the field its `name` names, in place of the field around it. rx.ui.form.validity_state is a plain span that reads no validity, so a name would do nothing: it refuses one.

### heading

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.heading passes them on as CSS keys, which the browser ignores; rx.ui.heading takes them as Radix does.

### hover_card

- behaviour, `rx.ui`, "Tab does not reach the links inside it": rx.hover_card takes what is inside the card out of the order of Tab: a keyboard user sees the card and cannot reach its links. The card of rx.ui.hover_card comes right after its trigger, so Tab moves into it and through its links, and the card stays open while the focus is inside it.
- behaviour, `rx`, "the dark appearance of a theme around a hover card reaches it": rx.theme around part of a page does not take an appearance of its own: what is inside follows the color mode of the app, a hover card included. rx.ui.theme does, and a hover card declared inside a dark rx.ui.theme is dark.
- style, `position`, `margin-top`, `margin-right`, `margin-bottom`, `margin-left`, `max-height`, `max-width`: Radix places a hover card with a wrapper element it moves by a transform, and the card inside it is positioned relatively, with no margins and no bounds of its own. rx.ui.hover_card is placed itself, in the top layer: fixed, where UI SDK puts it beside its trigger, and no larger than the room UI SDK measures. It is drawn on the same pixels.
- style, `height`: A hover card taller than the page grows past the bottom of the page in rx.hover_card. rx.ui.hover_card is no taller than the room the viewport leaves, and scrolls what it holds.

### icon_button

- prop `focusable_when_disabled`, `pending_announcement`: UI SDK's button adds them: focusable_when_disabled keeps a disabled button in the order of Tab with aria-disabled, so it can hold the focus and host a tooltip that says why, and pending_announcement is what a screen reader hears while a handler that returns a Promise runs. rx.button has neither.
- behaviour, `rx.ui`, "is a button around an icon in the server render": UI SDK's button says it is disabled with the presence attribute data-disabled="", where rx.icon_button writes data-disabled="true". The styles of rx.ui.icon_button select the attribute, whatever its value.

### link

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.link passes them on as CSS keys, which the browser ignores; rx.ui.link takes them as Radix does.

### popover

- behaviour, `rx`, "what it holds is in the server render": rx.popover and rx.ui.popover are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the popover holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx`, "opens and closes with JavaScript disabled": rx.popover and rx.ui.popover are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the popover holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx`, "its trigger names the popover it opens by the id it is given": The trigger of rx.popover names its popover by an id rx.popover makes up, so giving the content an `id` breaks the link. The trigger of rx.ui.popover names its popover only while it is open (`aria-controls`), by the `id` the content is given.
- behaviour, `rx.ui`, "Tab stays inside an open popover": rx.ui.popover is not modal: Tab moves through what it holds and on to the page after its trigger, and the focus leaving it closes it. rx.popover keeps the focus inside until it closes.
- behaviour, `rx`, "the dark appearance of a theme around a popover reaches it": rx.theme around part of a page does not take an appearance of its own: what is inside follows the color mode of the app, a popover included. rx.ui.theme does, and a popover declared inside a dark rx.ui.theme is dark.
- behaviour, `rx.ui`, "what it holds is in the server render": rx.popover and rx.ui.popover are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the popover holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "opens and closes with JavaScript disabled": rx.popover and rx.ui.popover are opened by JavaScript: until the page has hydrated, a press on the trigger does nothing, and what the popover holds is rendered when it opens, so the page the server sends has only its trigger.
- behaviour, `rx.ui`, "is a dialog its trigger says it opens": The trigger of rx.ui.popover says its state in `data-open` and `data-closed`, and the trigger of rx.popover in `data-state`; both say whether the popover is open in `aria-expanded`.
- behaviour, `rx.ui`, "its trigger names the popover it opens by the id it is given": The trigger of rx.ui.popover names its popover only while it is open: UI SDK sets its `aria-controls` when the popover opens, and then it is the `id` the content is given. The trigger of rx.popover names it while it is closed too, by an id rx.popover makes up.
- style, `position`, `margin-top`, `margin-right`, `margin-bottom`, `margin-left`, `max-height`, `max-width`: Radix places a popover with a wrapper element it moves by a transform, and the popover inside it is positioned relatively, with no margins and no bounds of its own. rx.ui.popover is placed itself, in the top layer: fixed, where UI SDK puts it beside its trigger, and no taller than the room UI SDK measures. It is drawn on the same pixels.
- style, `height`: A popover taller than the page grows past the bottom of the page in rx.popover. rx.ui.popover is no taller than the room the viewport leaves, and scrolls what it holds.

### radio.root

- prop `aria_label`, `aria_labelledby`, `direction`, `spacing`: As for rx.ui.radio_group.root, which rx.ui.radio.root is.

### radio_cards

- behaviour, `rx`, "checks one card of a group with JavaScript disabled": The cards of rx.radio_cards are buttons that JavaScript turns into radio buttons: until it has run, a click does nothing. A card of rx.ui.radio_cards is a label around a native radio button, which the browser checks with or without JavaScript.
- behaviour, `rx.ui` in webkit, "the arrow keys go round at the ends of a group": The cards of rx.ui.radio_cards hold native radio buttons, which the arrow keys move through as the browser does it. Safari stops at the first and at the last card of a group, where the other browsers and rx.radio_cards go round to the other end. Every card is reached with the arrow keys in both.
- behaviour, `rx.ui`, "Enter on a card does not submit its form": The cards of rx.ui.radio_cards hold native inputs, and the browser submits a form when Enter is pressed in one of its inputs, a radio button included. rx.radio_cards swallows the key. Space and the arrow keys check a card in both.
- a11y, *: A card of rx.ui.radio_cards is a label around a native radio button: what the card holds names the radio button, as in rx.radio_cards, and is also text of the page, as the text of any label is. A card of rx.radio_cards is one button that holds its text.

### radio_cards.root

- prop `aria_label`, `aria_labelledby`: rx.radio_cards.root renders aria_label and aria_labelledby as attributes without declaring them. rx.ui.radio_cards.root declares them, as the name of the group.

### radio_group

- behaviour, `rx`, "checks one item of a group with JavaScript disabled": The items of rx.radio_group are buttons that JavaScript turns into radio buttons: until it has run, a click does nothing. The items of rx.ui.radio_group are native radio buttons that share a name, which the browser checks one at a time with or without JavaScript.
- behaviour, `rx.ui` in webkit, "Shift+Tab into a group with nothing checked stops on its first item": The items of rx.ui.radio_group are native radio buttons, and the browser decides where the focus enters a group in which none is checked. Safari enters it at the button nearest to where the focus comes from: the last one for Shift+Tab, where the other browsers and rx.radio_group enter at the first. The group is one stop either way, and the arrow keys reach every item.
- behaviour, `rx` in firefox, "Shift+Tab into a group with nothing checked stops on its first item": In Firefox, Shift+Tab from the checked item of rx.radio_group does not leave the group: the focus comes back to that item. The items of rx.ui.radio_group are native radio buttons, which Shift+Tab leaves in every browser.
- behaviour, `rx` in firefox, "Shift+Tab stops once in a group with nothing checked": In Firefox, Shift+Tab from the checked item of rx.radio_group does not leave the group: the focus comes back to that item. The items of rx.ui.radio_group are native radio buttons, which Shift+Tab leaves in every browser.
- behaviour, `rx.ui` in webkit, "the arrow keys go round at the ends of a group": The items of rx.ui.radio_group are native radio buttons, which the arrow keys move through as the browser does it. Safari stops at the first and at the last button of a group, where the other browsers and rx.radio_group go round to the other end. Every item is reached with the arrow keys in both.
- behaviour, `rx.ui`, "Enter on a radio button does not submit its form": The items of rx.ui.radio_group are native inputs, and the browser submits a form when Enter is pressed in one of its inputs, a radio button included. rx.radio_group swallows the key. Space and the arrow keys check an item in both.

### radio_group.root

- prop `aria_label`, `aria_labelledby`, `direction`, `spacing`: rx.radio_group.root renders aria_label and aria_labelledby as attributes without declaring them, and passes direction and spacing on as CSS keys, which the browser ignores. rx.ui.radio_group.root declares the names of the group, and lays its items out by direction and spacing, as rx.radio_group([...]) does.

### scroll_area

- behaviour, `rx`, "scrolls to its last line with JavaScript disabled": rx.scroll_area scrolls once JavaScript has run: until then its content is clipped. rx.ui.scroll_area scrolls natively, with or without JavaScript.
- behaviour, `rx` in webkit, "Tab reaches it and the keyboard scrolls it": Safari focuses no scrolling box of its own accord, so Tab passes rx.scroll_area by and the keyboard cannot scroll it there. rx.ui.scroll_area is a tab stop in every browser.
- style, `overflow-x`, `overflow-y`: rx.ui.scroll_area is itself the element that scrolls. rx.scroll_area is a clipped box around a viewport that scrolls and the scrollbars it draws.
- pixels, *type-always*: rx.ui.scroll_area scrolls natively and has the scrollbars of the browser, thin and in the grays of the theme, where rx.scroll_area draws scrollbars of its own with JavaScript. Their shape and where they show follow the browser and the system: they may take room beside the content or lie over it, and `type` "hover" and "scroll" and `scroll_hide_delay` are left to them.

### segmented_control

- behaviour, `rx`, "chooses an item with JavaScript disabled": The items of rx.segmented_control are buttons that JavaScript makes radio buttons: until the page has hydrated, a click does nothing. The items of rx.ui.segmented_control are labels around native radio buttons, which a click chooses before.
- behaviour, `rx.ui`, "the arrow keys, Home and End move the focus without choosing": The items of rx.ui.segmented_control are labels around native radio buttons, which the arrow keys move through and check as the browser does it; Home and End do nothing there. rx.segmented_control, a group of toggle buttons, moves the focus with the arrow keys without choosing, and goes to the first and the last item with Home and End. Space and a click choose an item in both.
- behaviour, `rx.ui`, "its items are in the server render": rx.segmented_control writes the text of each item twice, the second copy hidden from assistive technology; rx.ui.segmented_control writes it once, so it is found and read once.
- a11y, *: An item of rx.ui.segmented_control is a label around a native radio button: what the item holds names the radio button, as in rx.segmented_control, and is also text of the page, as the text of any label is. An item of rx.segmented_control is one button that holds its text.
- style, `position`, `min-width`, `display`, `width`, `white-space`, `overflow-x`, `overflow-y`, `margin-left`, `margin-right`, `opacity`, `letter-spacing`, `font-weight`, `(element)`: An item of rx.ui.segmented_control shrinks with its control, and writes its text once: a copy that is not seen nor read out, from data-text, gives the item the width of the medium text, as the medium copy of the item of rx.segmented_control does. Its radio button covers the item, to be pressed itself. It paints the same.
- pixels, *holds-many*: rx.segmented_control keeps the width of its items' text and overflows a narrow container; rx.ui.segmented_control fits it, its items sharing its width and ellipsizing their text.
- style, `transform`: rx.segmented_control keeps the width of its items' text and overflows a narrow container; rx.ui.segmented_control fits it, its items sharing its width and ellipsizing their text.

### segmented_control.root

- prop `name`: rx.segmented_control passes name on as a CSS key, which the browser ignores, and is no value of the form it is in. The items of rx.ui.segmented_control are native radio buttons: a control given a name is a value of its form under that name, as a radio group is, and one without a name is no value of its form.

### select

- behaviour, `rx`, "shows the chosen option in the server render": The trigger of rx.select is empty until JavaScript has found the text of the chosen option. UI SDK renders the text of the chosen option of rx.ui.select on the server, so the page the server sends shows it.
- behaviour, `rx`, "opens and closes its list with JavaScript disabled": rx.select and rx.ui.select are opened by JavaScript: until the page has hydrated, a click on the trigger does nothing.
- behaviour, `rx.ui`, "opens and closes its list with JavaScript disabled": rx.select and rx.ui.select are opened by JavaScript: until the page has hydrated, a click on the trigger does nothing.
- behaviour, `rx.ui`, "Tab stays in an open list": Tab closes the open list of rx.ui.select and moves the focus on from its trigger, as from any button. rx.select keeps the focus in the list until it closes.
- style, `pointer-events`: While its list is open rx.select takes the pointer off the rest of the page with a style on the body. rx.ui.select sets no such style: a click outside closes the list.
- pixels, long-true*: A list of rx.ui.select too long for the room it has scrolls natively, with the scrollbar of the browser, which may lie over the options and show only while they scroll. rx.select draws a scrollbar of its own with JavaScript, and leaves room for it beside the options.
- style, `width`, `height`: When the size of rx.select goes from "3" at one breakpoint to a smaller one at the next, Radix Themes keeps the larger icon size "3" has. The icon of rx.ui.select has the size of the select at each breakpoint, so the trigger is two pixels narrower there.
- pixels, size-responsive: When the size of rx.select goes from "3" at one breakpoint to a smaller one at the next, Radix Themes keeps the larger icon size "3" has. The icon of rx.ui.select has the size of the select at each breakpoint, so the trigger is two pixels narrower there.

### slider

- behaviour, `rx`, "moves with the keyboard with JavaScript disabled": rx.slider is drawn and moved by JavaScript: until it has run, its thumb takes no focus and no key. A thumb of rx.ui.slider holds a native range input, which the keyboard moves with or without JavaScript; the thumb and the filled part of the track follow it once the page has hydrated.
- behaviour, `rx`, "the thumb of a slider has the name the slider is given": An `aria_label` of rx.slider names the element around its thumb, so the thumb, which is what a screen reader lands on, has no name. rx.ui.slider gives the label to the thumb.
- behaviour, `rx.ui`, "a thumb can be moved past the one after it": A thumb of rx.ui.slider stops at the thumbs beside it, where a thumb of rx.slider passes them and the two change places. Home and End move the thumb that has the focus, where rx.slider moves the first and the last whichever has it.
- a11y, *: A thumb of rx.ui.slider holds a native range input, which says its value to the accessibility tree as every such input does. A thumb of rx.slider has its value in `aria-valuenow` alone.
- style, `width`: UI SDK gives the filled part of the track of rx.ui.slider a width, a share of the track, where rx.slider sets where it ends; the browser rounds the two to a 64th of a pixel apart, so the fill of rx.ui.slider may end a 64th of a pixel sooner.
- pixels, *size-1*: UI SDK centers a thumb of rx.ui.slider on its value with margins, where rx.slider moves its thumb by half its width. A thumb of size 1 is drawn 13 pixels wide, an odd number, and the two land half a pixel apart: the edge of the thumb is anti-aliased otherwise.
- pixels, *size-3*: UI SDK centers a thumb of rx.ui.slider on its value with margins, where rx.slider moves its thumb by half its width. A thumb of size 3 is drawn 19 pixels wide, an odd number, and the two land half a pixel apart: the edge of the thumb is anti-aliased otherwise.
- pixels, size-responsive*: UI SDK centers a thumb of rx.ui.slider on its value with margins, where rx.slider moves its thumb by half its width. The responsive slider is of size 1 or 3 at these widths, whose thumbs are an odd number of pixels wide, and the two land half a pixel apart: the edge of the thumb is anti-aliased otherwise.

### switch

- children `*children`: rx.switch("Sync settings") renders a switch without its text: the button of Radix drops its children. rx.ui.switch is a native input, which takes none, so it refuses them and names the label to put the text in: rx.ui.text(rx.ui.flex(rx.ui.switch(), "Sync settings", spacing="2"), as_="label").
- behaviour, `rx`, "is turned on by a click with JavaScript disabled": rx.switch is a button that JavaScript turns into a switch: until it has run, a click does nothing. rx.ui.switch is a native checkbox with the role of a switch, which a click on it or on its label turns on and off with or without JavaScript.
- behaviour, `rx.ui`, "Enter toggles it": rx.ui.switch is a native checkbox, which the browser toggles on Space and not on Enter. rx.switch is a button, which both keys press.
- behaviour, `rx.ui`, "Enter on a switch does not submit its form": rx.ui.switch is a native input, and the browser submits a form when Enter is pressed in one of its inputs. rx.switch toggles on that key instead.

### tabs

- behaviour, `rx`, "a trigger and a panel given ids of their own name each other": A trigger of rx.tabs names its panel, and the panel its trigger, by an id rx.tabs makes up, so giving either an `id` breaks the link and a screen reader no longer says which tab a panel belongs to. rx.ui.tabs names each by the id it was given.
- behaviour, `rx.ui`, "the arrow keys, Home and End select the tabs that can be, around the ends": A disabled tab of rx.ui can take the focus, as the ARIA pattern of tabs asks: the arrow keys stop on it without selecting it, so a screen reader can say it is there. The arrow keys of rx.tabs pass a disabled tab by.
- behaviour, `rx.ui`, "tabs without a value show no panel until a tab is selected": Tabs of rx.ui with no value, or a value that names no tab, select their first tab that is not disabled and show its panel. rx.tabs selects none until a tab is pressed.
- behaviour, `rx.ui`, "shows the panel it starts with, with JavaScript disabled": Tabs of rx.ui with no value, or a value that names no tab, select their first tab that is not disabled and show its panel, in the page the server sends too. rx.tabs selects none until a tab is pressed.
- behaviour, `rx` in firefox, "Tab stops on the selected trigger, then on its panel": In Firefox, Shift+Tab from the selected tab of rx.tabs leaves the focus on that tab, where the roving focus of Radix gives it back; in Chromium and WebKit it goes back to the panel before. rx.ui.tabs goes back to the panel before in every engine.
- pixels, default-value-none: Tabs of rx.ui with no value, or a value that names no tab, select their first tab that is not disabled and show its panel. rx.tabs selects none until a tab is pressed.
- pixels, many-true*: Tabs of rx.ui with no value, or a value that names no tab, select their first tab that is not disabled and show its panel. rx.tabs selects none until a tab is pressed.
- style, `(element)`, `height`: Tabs of rx.ui with no value, or a value that names no tab, select their first tab that is not disabled and show its panel. rx.tabs selects none until a tab is pressed.
- style, `(element)`, `height`, `width`: Tabs of rx.ui with no value, or a value that names no tab, select their first tab that is not disabled and show its panel. rx.tabs selects none until a tab is pressed.
- a11y, default-value-none: Tabs of rx.ui with no value, or a value that names no tab, select their first tab that is not disabled and show its panel. rx.tabs selects none until a tab is pressed.
- a11y, many-true*: Tabs of rx.ui with no value, or a value that names no tab, select their first tab that is not disabled and show its panel. rx.tabs selects none until a tab is pressed.
- pixels, *@focus-visible: A tab of rx.ui is selected when it is pressed, or when the arrow keys move the focus to it: Tab or a script focusing it leaves the selection as it is. A tab of rx.tabs is selected whenever it takes the focus.
- style, `border-top-color`, `border-right-color`, `border-bottom-color`, `border-left-color`, `color`, `outline-color`, `width`, `font-weight`, `letter-spacing`: A tab of rx.ui is selected when it is pressed, or when the arrow keys move the focus to it: Tab or a script focusing it leaves the selection as it is. A tab of rx.tabs is selected whenever it takes the focus.

### text

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.text passes them on as CSS keys, which the browser ignores; rx.ui.text takes them as Radix does.
- prop `form`, `html_for`: rx.text passes html_for and form on as CSS keys, which the browser ignores, so rx.text(as_="label", html_for=...) names no control. rx.ui.text renders them as the attributes of the label, which names its control: clicking it focuses the control.
- behaviour, `rx`, "as a label, html_for names its field": rx.text passes html_for on as a CSS key, which the browser ignores, so the label names no field: a click on it moves the focus nowhere. rx.ui.text renders it as the htmlFor attribute of the label.

### text.em

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.text.em passes them on as CSS keys, which the browser ignores; rx.ui.text.em takes them as Radix does.

### text.quote

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.text.quote passes them on as CSS keys, which the browser ignores; rx.ui.text.quote takes them as Radix does.

### text.span

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.text.span passes them on as CSS keys, which the browser ignores; rx.ui.text.span takes them as Radix does.
- prop `form`, `html_for`: As for rx.ui.text: rx.text.span passes html_for and form on as CSS keys, which the browser ignores; rx.ui.text.span renders them as attributes when it is a label.

### text.strong

- prop `truncate`, `wrap`: Radix Themes takes them: truncate cuts the text off at the end of one line with an ellipsis, and wrap sets how it wraps, per breakpoint. rx.text.strong passes them on as CSS keys, which the browser ignores; rx.ui.text.strong takes them as Radix does.

### text_area

- prop `auto_resize`, `submit_shortcut`: UI SDK's textarea adds them: auto_resize grows the text area with its text, and submit_shortcut submits on Enter or Cmd/Ctrl+Enter, with a new line on the other. rx.text_area has neither.
- event `on_submit`, `on_value_change`: UI SDK's textarea adds them: on_submit fires on the submit shortcut with the text, and on_value_change with the new text, as UI SDK's other inputs say a change. rx.text_area has neither.

### text_field

- behaviour, `rx.ui`, "a pointer on a slot gives the input the focus, at that end of its text": UI SDK gives the input of rx.ui.text_field the focus from a press on a slot, and leaves the caret where the browser puts it when an input takes the focus. rx.text_field puts the caret at the end of the text the slot is on.

### theme_panel

- behaviour, `rx`, "copies the theme as the code of an rx.ui.Theme": rx.theme_panel copies the theme as the JSX of a Radix Themes Theme, such as <Theme accentColor="red" radius="large">, which a Reflex app cannot use as it is. rx.ui.theme_panel copies the Python of the rx.ui.Theme it shows, such as rx.ui.Theme(accent_color="red", radius="large"), leaving out what is the default of rx.ui.Theme.
- style, `overflow-x`, `overflow-y`: The content of rx.ui.theme_panel scrolls in an rx.ui.scroll_area, itself the element that scrolls, with the scrollbars of the browser. rx.theme_panel scrolls in a clipped box around a viewport, with scrollbars it draws itself.
- pixels, theme-pure-gray*: An rx.theme(gray_color="gray") inside another theme keeps the gray of the theme around it, a slate for instance, because the stylesheet of Radix Themes has no rule for the plain gray: the panel inside it is drawn in that gray. rx.ui.theme(gray_color="gray") applies the plain gray, and the panel inside it is drawn in the plain gray.
- style, `background-color`, `border-bottom-color`, `border-left-color`, `border-right-color`, `border-top-color`, `box-shadow`, `color`, `outline-color`: An rx.theme(gray_color="gray") inside another theme keeps the gray of the theme around it, a slate for instance, because the stylesheet of Radix Themes has no rule for the plain gray: the panel inside it is drawn in that gray. rx.ui.theme(gray_color="gray") applies the plain gray, and the panel inside it is drawn in the plain gray.
- a11y, *: Both panels name the radio buttons of the radius by labels that point at their ids. Radix Themes gives every panel the same fixed ids, theme-panel-radius-none and so on: a page with several panels has each of them several times, and every label names the first radio button of the page with its id, so only the first rx.theme_panel of a page has names for its radio buttons. The ids of rx.ui.theme_panel are its own, from React's useId, so the labels of every panel name its radio buttons. In a page with one panel each radio button of the radius is named by its label in both.

### tooltip

- behaviour, `rx`, "describes its button with JavaScript disabled": rx.tooltip renders its text when it opens, and names it as the description of its child only then. The text of rx.ui.tooltip is in the page from the start and always describes its child, so a screen reader reads it whether the tooltip is shown or not, with or without JavaScript; showing it under the pointer waits for JavaScript.
- behaviour, `rx.ui`, "points at its button with an arrow": rx.ui.tooltip has no arrow. It is where the tooltip of rx.tooltip is, the room of the arrow included, and UI SDK places it and turns it over where it would leave the page; Radix Themes draws the arrow with an element of Radix that rx.ui does not render. `arrow_padding` has nothing to say.
- behaviour, `rx`, "the dark appearance of a theme around a tooltip reaches it": rx.theme around part of a page does not take an appearance of its own: what is inside follows the color mode of the app, a tooltip included. rx.ui.theme does, and a tooltip declared inside a dark rx.ui.theme has the colors of the dark appearance.
- behaviour, `rx.ui`, "a press on its button closes it": rx.ui.tooltip closes when a press on its button ends, where UI SDK hears the press. rx.tooltip closes as soon as the pointer goes down.
- behaviour, `rx.ui`, "a tooltip the pointer cannot rest on closes when it leaves the button": A tooltip of rx.ui.tooltip with `disable_hoverable_content` lets the pointer through, but UI SDK keeps it open while the pointer is over it, and closes it when the pointer leaves it. rx.tooltip closes it as soon as the pointer leaves the button.
- style, `position`, `margin-top`, `margin-right`, `margin-bottom`, `margin-left`, `max-height`, `max-width`: Radix places a tooltip with a wrapper element it moves by a transform, and the tooltip inside it has no position, margins or bounds of its own. rx.ui.tooltip is placed itself, in the top layer: fixed, where UI SDK puts it beside what it describes, and no larger than the room UI SDK measures. It is drawn on the same pixels.

<!-- end of differences -->
