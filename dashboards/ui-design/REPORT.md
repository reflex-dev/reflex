# Northwind Ops on rx.ui: report

## Summary

Northwind Ops is a four-page operations dashboard built only from `rx.ui`
components, plus `rx.el` for plain markup and the hand-drawn SVG icons, and
`rx.recharts` for the charts. It has:

- a shell with a sticky sidebar that turns into a left drawer below 768px,
- an Overview page with KPI cards, a revenue area chart with a range control,
  orders by channel and recent orders,
- an Orders table with search, a status filter, sortable columns, pagination,
  a validated "New order" dialog, and a View/Refund/Delete menu on each row
  (Delete asks for confirmation),
- a filterable grid of Customers,
- a tabbed Settings form that saves into state.

All data is seeded in Python (`dashboard/data.py`). The "Ledger" look comes from
the `rx.ui` theme (`UIPlugin(theme=rx.ui.Theme(..., slots=...))`) and from one
set of design-token overrides on the shell element (`dashboard/theme.py`). There
is no stylesheet of my own apart from the Google Fonts URL.

Layout: `dashboard/theme.py` (tokens, slots, shared styles), `data.py`,
`state.py`, `shell.py`, `icons.py`, `widgets.py`, `pages/*.py`, `rxconfig.py`.
`scripts/shoot.py` takes the screenshots and collects console messages, and
`scripts/check.py` drives the main flows in a browser.

## Checklist

1. **Shell**: **done.** The sidebar has the app name, nav sections with
   uppercase labels, and an active item shown with `aria-current="page"`. The
   top bar has a search field (submitting it searches the Orders page), a
   light/dark toggle (`rx.ui.color_mode.button`) and a user menu
   (`rx.ui.dropdown_menu`: Profile, Settings, Sign out). Below 768px the sidebar
   is hidden, and a menu button opens it as an `rx.ui.drawer` from the left.
   Sign out only shows a toast, because there is no authentication.
2. **Overview**: **done.**
   - Four KPI cards, each with its value in Fraunces with tabular numerals, an
     outlined up/down badge and a sparkline.
   - A revenue area chart with a segmented control (7/30/90 days) that updates
     the chart and the total from state.
   - Orders by channel as a horizontal bar chart, with a share breakdown under it.
   - Recent orders: the 5 newest, each with a status badge.
3. **Orders**: **done.**
   - 52 seeded orders with text search, a status `rx.ui.select`, sorting on every
     column (headers are buttons and set `aria-sort`), and `rx.ui.pagination`
     with 10 rows per page.
   - A "New order" `rx.ui.dialog` with a name input, a channel select, an
     amount input and a "Payment received" switch. Fields are validated in
     state with messages under each field and `aria-invalid`. On success the
     order is added and appears at the top, the dialog closes, and an
     `rx.ui.toast` confirms.
   - Each row has a menu: View opens a details dialog, Refund marks the order
     refunded and is disabled unless it is Paid, and Delete opens an
     `rx.ui.alert_dialog` to confirm.
   - `scripts/check.py` checks each of these flows.
4. **Customers**: **done.** A responsive grid of 24 cards (1, 2, 3 or 4 columns).
   Each card has a square avatar with initials, name, email, lifetime value,
   order count and an outlined tier badge. Above it are a search field and a
   tier segmented control, with a live result count.
5. **Settings**: **done.** `rx.ui.tabs` with three tabs:
   - Profile: text inputs, a textarea and a time-zone select.
   - Notifications: two switches, a checkbox group, a radio group and a
     low-stock slider.
   - Appearance: a dark-mode switch, a density radio group and a
     reduce-motion switch.

   Save stores the values in state and shows a toast plus "Saved at HH:MM".
   Cancel goes back to the last saved values and is disabled until something
   changes.

Result: 5 of 5 done.

## Metrics

| Metric | Value |
| --- | --- |
| Python lines in the app (`dashboard/` + `rxconfig.py`, without blank and comment lines; docstrings counted) | 2,584 |
| Python files in the app | 14 (plus 2 scripts, 247 lines) |
| JS gzip, sum of every `.js` under `.web/build/client` (22 files) | 443,350 bytes |
| CSS gzip, sum of every `.css` (1 file) | 28,767 bytes |
| Dev-mode console errors / warnings on all pages, light and dark, 1440 and 375 | 0 / 0 (`screenshots/console.json`; Vite and React DevTools info/debug lines are not warnings) |
| `reflex export --frontend-only --no-zip` | about 9 s, no errors |
| `ruff check`, `ruff format`, `pyright` on the app | clean |
| Time to build | about 2 hours, including reading the docs and the screenshot and check scripts |

## Friction

1. **The two breakpoint scales caught me.** For a style value I used
   `rx.breakpoints(md=...)`, thinking of 768px. In a style, `md` is the app's
   62em (992px); in a prop, `md` is Radix's 1024px. So the sidebar stayed hidden
   at 768px and the two-column chart row never appeared at 1440px, until I read
   the compiled StyleX (`@media (min-width: 96em)` for `xl`). The traps page
   does document this. **Workaround:** I used `sm` (48em/768px, the same in both
   scales) and `lg` where I needed them.
2. **Setting `--shadow-*` tokens to `none` broke radios and switches.** To get
   "no shadows anywhere" I set `--shadow-1`…`6` to `none`. The components build
   some shadows as a list, such as `inset 0 0 0 1px var(--gray-7),
   var(--shadow-1)`, and `none` inside a list makes the whole `box-shadow`
   invalid. The rings of unchecked radios and the track outline of switches
   disappeared; in dark mode the radios were invisible. **Workaround:** I set the
   tokens to `0 0 0 0 transparent` instead. The docs don't say that the shadow
   tokens must stay valid inside a list.
3. **No way to override the theme's tokens for the whole app.** `rx.ui.Theme`
   only takes Radix's named accents and grays, so there is no exact `#D9480F`,
   no `#F5F1E8` paper and no custom fonts. I tried
   `Theme(slots={"theme": unchecked({...})})` to put custom properties on the
   app's theme element. It compiled without complaint and did nothing: the
   theme element has no such slot, and the app theme's `slots` reported no
   error even though the docs say an unknown slot raises `StyleError`. The
   slot names I got wrong elsewhere weren't reported either. **Workaround:** I
   wrap every page in one `rx.ui.box` whose `style=unchecked({...})` redefines
   the gray, accent and focus scales, the color, radius and shadow tokens and
   the font families (`dashboard/theme.py`, `TOKENS`). This works because
   dialogs, menus, selects and the toast region render inside that element.
4. **No custom accent scale.** Radix's `orange-9` is `#F76B15`, not the brief's
   `#D9480F`. **Workaround:** I wrote a 12-step orange scale by hand as
   `light-dark()` pairs, with step 9 equal to `#D9480F`. I gave the alpha steps
   the same solid colors, because every surface here is opaque.
5. **`rx.ui` has no icon component.** Lucide's `rx.icon` is another component
   library, so I drew 15 icons myself with `rx.el.svg` and `rx.el.path`
   (`dashboard/icons.py`). `rx.ui.color_mode.button` draws its own Lucide
   sun and moon icons.
6. **Some props are missing on component roots.** `rx.ui.radio_group.root`
   takes neither `direction` nor `spacing` (`StyleError: unknown CSS property
   "spacing"`), unlike the `rx.ui.radio_group([...])` shortcut. **Workaround:** a
   `style` with `display: flex` and `gap`.
7. **Recharts `tick_formatter` rejects `rx.Var("(v) => ...")`** ("must be a
   FunctionVar or JavaScript function expression"). A plain string works. Axis
   `tick` style keys must be camelCase (`fontSize`): `font_size` was ignored
   silently.
8. **Clicking the segmented control in Playwright.** The radio `<input>` sits
   under the label's text span, so `get_by_role("radio").click()` times out and
   `check(force=True)` does nothing. I clicked the label in the test instead.
   Keyboard and screen-reader use are unaffected.
9. **Typing friction (pyright).**
   - Shared style dicts need a `StyleProps` annotation, or pyright rejects them.
   - A style with an attribute condition, like `"[aria-current=page]"`, needs
     `unchecked(...)`.
   - `rx.foreach` item vars need an `ObjectVar` annotation to allow `[...]`.
   - An `int` computed var is typed `NumberVar[int | float | Decimal]` and must
     be `.to(int)` before `rx.ui.pagination(page_count=...)` accepts it.
   - Dict state vars look like plain `dict`s to pyright, so `.contains()` is
     flagged. I used `.get(key, "") != ""`.
10. **Docs are good but long.** The generated agent docs (`llms.txt` and one
    page per component, with a parts table, events and styling hooks) answered
    most questions without reading the source. What I still had to find by
    experiment:
    - which slots exist, so I could restyle the segmented-control indicator;
    - that the state of a segmented item is `:has(> :checked)`;
    - that popups render inside the page's DOM, which decides whether token
      overrides reach them.

## Design

| Brief point | Result | How |
| --- | --- | --- |
| **Surfaces** | Matched | Paper `#F5F1E8` / ink `#14161A` through `--color-background` and gray step 1. Cards and panels are a slightly lifted paper `#FBF9F3` / `#181A1F`. App-level `slots` give `card`, `dialog-content`, `alert-dialog-content`, `menu-content`, `select-content`, `toast` and the segmented control `box_shadow: none` and a real `1px solid` hairline (`#D9D2C3` / `#2A2D33`), and `--shadow-*` are set to transparent. Grays 5 and 6 are the hairline, so inputs and table rules match. |
| **Color** | Matched | Ink text through gray-12 (`#1B1B1B` / `#ECE8DF`). The orange scale described above is the theme accent, so these take the accent without extra styling: primary buttons, the focus ring (the `--focus-*` scale), the active nav item, the selected tab underline, the selected segment (indicator slot), checked switches, checkboxes and radios, the slider range and the current page. Everything else is warm neutral, including delete confirmations, which I kept neutral or accent instead of red. The four status badges are outline badges with their fill and ring removed and replaced by a muted text color and a 1px border, as `light-dark()` pairs. The KPI change badges reuse the muted green and red as up/down signals. |
| **Shape** | Partly | `--radius-1`…`6` and `--radius-thumb` are 2px: buttons, inputs, selects, cards, badges, dialogs, menus, the switch, the slider thumb, pagination and the drawer. Avatars are 2px squares (`radius="small"`). **Differs:** radio buttons stay round, because they use `--radius-full`, and a square radio would be confused with a checkbox. The text-field focus ring and the segmented indicator follow the same 2px. |
| **Type** | Matched | Fraunces and Inter from one Google Fonts URL (`rx.App(stylesheets=[...])`), applied through `--heading-font-family` and `--default-font-family`, so every `rx.ui.heading` and dialog title is Fraunces. Labels, table headers and sidebar sections share one style: 11px, uppercase, `letter-spacing: 0.08em`. KPI values are 30px Fraunces with `font-variant-numeric: tabular-nums`, and totals, dates and IDs are tabular too. |
| **Density** | Matched | Controls are 32px (`size="2"` inputs, selects, buttons and the segmented control), the row menu buttons 24px. Table rows are 36px (`table size="1"`, cells forced to `height: 36px`). Spacing follows 8px steps (8, 16 and 24 between blocks, `spacing="4"` grids). |
| **Charts** | Matched | The main series and the leading bar are `var(--accent-9)`, comparison series and other bars `var(--gray-8)`, the previous period dashed. Grid lines are horizontal-only hairlines in `var(--gray-5)`. Tooltips are flat with a hairline border and no shadow. No gradients: the area fill is a flat `accent-3` tint. Animations are off. |

Matched 5, partly 1 (Shape: round radios), missed 0.

**The hard parts:**
- Getting exact brand colors and fonts into a theme that only takes named Radix
  scales (friction 3 and 4).
- The shadow tokens (friction 2), which looked like a working override until I
  checked dark mode.
- Styling the selected segment: it is a pseudo-element of an indicator part,
  so I had to find its slot name and style its `_before`.

## Accessibility and responsiveness

**What I checked:**
- **Keyboard:**
  - Tab reaches the skip link, nav links, search, theme toggle, user menu,
    filters, every sortable header (native `<button>`s), row menus and
    pagination.
  - `scripts/check.py` opens a row menu with Enter, moves with ArrowDown, closes
    with Escape, and checks that focus goes back to the trigger.
  - Dialogs and the alert dialog trap focus and close on Escape (UI SDK). The
    New order dialog focuses the name field when it opens.
  - Focus is visible as a 2px orange ring (`screenshots/focus-ring-light.png`).
- **Names:**
  - Every input, select, switch, slider, checkbox group and radio group has a
    visible `<label for>`, or `aria-labelledby` pointing to its visible label.
  - Icon-only buttons have an `aria-label` (Open navigation, Toggle dark mode,
    Account menu, "Actions for order NW-…").
  - Search fields are `type="search"` with a label, and the top-bar search form
    has `role="search"`.
- **Semantics:**
  - `<nav aria-label="Main">`, `<header>`, `<main id="main">` and
    `aria-current="page"`.
  - Table headers set `aria-sort`, and row headers are `<th>`.
  - Charts are `role="img"` with an `aria-label`, and the channel chart's label
    lists its values.
  - Status and count text is in `aria-live="polite"` regions, and the SVG icons
    are `aria-hidden`.
- **Validation:** invalid fields get `aria-invalid` (which also draws the red
  border) and a message under the field.
- **Contrast:** muted text is `#6B6457` on paper (5.2:1) and `#9C988E` on ink
  (6.3:1), and the active nav text is `#B03A0C` on its tint (4.9:1).
- **Responsive:**
  - Checked at 375, 768 and 1440: `documentElement.scrollWidth` equals the
    viewport width, so no page scrolls sideways.
  - Below 768px the sidebar becomes a drawer, the KPI and customer grids drop
    to fewer columns, and the user name hides beside the avatar.
  - The orders table scrolls inside its card at 375px; its minimum width is
    760px.

**What I found:**
- The table scrolls sideways at 375px instead of switching to a card layout.
- Unchecked controls in dark mode are lower in contrast than in light mode,
  though still visible after the shadow fix.
- White text on the brand orange `#D9480F` is 4.3:1, just under AA's 4.5:1 for
  normal-size text: the primary buttons, the selected segment and the current
  page. The brief fixes that orange; a darker step 9 such as `#C23E0B` would pass.
- I ran no screen-reader pass beyond checking roles and names in Playwright.
