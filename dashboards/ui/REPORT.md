# Northwind Ops on rx.ui: report

## Summary

Northwind Ops is a four-page operations dashboard built only with `rx.ui`
components, `rx.el` for plain landmarks and lists, `rx.recharts` for the charts,
and `rx.icon` (lucide) for icons. It has a sticky sidebar that turns into an
`rx.ui.drawer` under 768px, a top bar with order search, a colour mode toggle and
an account menu, and `rx.ui.toast` for feedback. The theme is
`rx.ui.Theme(accent_color="indigo", gray_color="slate")` through `UIPlugin`.
All data is seeded in Python (`dashboard/data.py`). Every interactive flow is
driven end to end by `scripts/interact.py` (Playwright, by role and name), and
it passes with no console output.

- **Overview**: four KPI cards (value, coloured up/down badge, 14-day sparkline),
  a revenue area chart with a 7/30/90-day `segmented_control` that recomputes
  from state, an orders-by-channel bar chart with a legend, and the five latest
  orders with status badges. New orders show up here too.
- **Orders**: 52 orders in an `rx.ui.table` with debounced text search, a status
  `select`, sortable headers (with `aria-sort`), `rx.ui.pagination` at 10 per
  page, and a "Showing x–y of n" live region. "New order" opens a validated
  `dialog` form (name, channel select, amount, paid switch). It adds the order,
  closes, and shows a success toast. Each row has a `dropdown_menu`: View (a
  details dialog with a `data_list`), Refund (toast), and Delete (an
  `alert_dialog` confirmation). The top-bar search fills this page's search and
  redirects here.
- **Customers**: a responsive grid of cards (avatar initials, name, email,
  location, lifetime value, orders, tier badge) with search, a tier
  `segmented_control`, and an empty state `callout`.
- **Settings**: `tabs` for Profile, Notifications and Appearance, with inputs, a
  textarea, a select, switches, a `checkbox_group`, a `radio_group`,
  `radio_cards`, and a `slider` for the low-stock threshold. The form edits a
  draft. Save is enabled only when something changed and the fields are valid.
  Saving stores the values, applies the chosen colour mode, says "All changes
  saved at HH:MM" and shows a toast. Cancel restores the saved values.

## Checklist

| # | Requirement | Status |
|---|---|---|
| 1 | Shell: sidebar with name and nav; top bar with search, light/dark toggle, user menu (Profile, Settings, Sign out); drawer under 768px | Done. "Sign out" only shows a demo toast. |
| 2 | Overview: 4 KPI cards with badge and trend line; revenue chart with a 7/30/90 range from state; orders by channel; recent orders with status badges | Done |
| 3 | Orders: ~50 orders; search, status filter, sortable columns, 10 per page; New order dialog with validation, adds the row, closes, toast; row menu View/Refund/Delete with alert dialog | Done |
| 4 | Customers: responsive card grid (initials avatar, name, email, LTV, tier badge), search, tier filter | Done (the tier filter is a segmented control) |
| 5 | Settings: tabs (Profile, Notifications, Appearance) with text inputs, textarea, switches, checkbox group, radio group, slider, select, Save/Cancel; Save stores the values and confirms | Done |

## Metrics

| Metric | Value |
|---|---|
| Python LOC (app: `dashboard/` and `rxconfig.py`, excluding blank and `#` lines; docstrings counted) | 2,457 |
| Files | 12 Python files in the app (2 of them empty `__init__.py`). 19 files in `dashboards/ui/` besides screenshots, counting `.gitignore`, the generated `reflex.lock/`, 2 scripts, this report and `metrics.json`. 21 screenshots. |
| JS gzip (sum of every `.js` under `.web/build/client`, `gzip -c` per file) | 449,877 bytes (25 files) |
| CSS gzip (same, `.css`) | 30,592 bytes (1 file) |
| Dev-mode console errors / warnings | 0 / 0 on all four pages, both colour modes, 1440 and 375 wide, and through the whole interaction script |
| `reflex export --frontend-only --no-zip` | Succeeds; 9.5 s wall |
| Time to build | About 2 hours: docs, writing, debugging, screenshots and this report |

The largest JS chunks (gzip) are the overview route at 120 kB (mostly
recharts), `entry.client` at 68 kB, a shared chunk Rollup named `gray-*.js` at
64 kB (UI SDK runtime and shared component code; the name comes from the first
module in it and says nothing about its content), and Emotion at 41 kB. The
Emotion chunk is still pulled in, apparently by recharts and `rx.icon`.

## Friction

These are ordered by how much each one cost me.

1. **Dependency tracking misses `getattr` inside a helper (Reflex core).**
   `SettingsState.dirty` compared `{k: getattr(self, k) ...}` against the saved
   dict, so it never recomputed when a field changed. The Save button stayed
   disabled with no error or warning anywhere. *Workaround:*
   `@rx.var(deps=[*SETTINGS_DEFAULTS, "saved"], auto_deps=False)`. Finding this
   meant reading the compiled JSX to prove the event was sent.
2. **`rx.set_color_mode` doesn't exist, and `set_color_mode` can't come from the
   backend (Reflex core).** Returning it from `save()` raised
   `AttributeError: No reflex attribute set_color_mode` in the backend log. The
   frontend showed nothing, so the click just did nothing. *Workaround:*
   `from reflex.style import set_color_mode`, chained on the button:
   `on_click=[S.save, set_color_mode(S.theme.to(str))]`. The Save button is
   disabled while the form is invalid, so the mode is never applied for an
   unsaved draft.
3. **Segmented control items can't be clicked by role in Playwright.** The skill's
   testing guide says to drive a `segmented_control` item as role `radio`.
   `get_by_role("radio", name="7 days").click()` and `.check()` both time out:
   the `<input type=radio readonly>` is covered by the visual span, and every
   label also holds an `aria-hidden` duplicate of its text (so `get_by_text("7
   days")` hits two elements). *Workaround:* `click(force=True)`. Real users and
   the keyboard are fine.
4. **The segmented control doesn't shrink.** With five tiers it was 5px wider
   than a 375px screen. Neither `size="1"` nor `style={"width": "100%"}` helped:
   its items keep their min-content width. *Workaround:* wrap it in an
   `rx.ui.box` with `overflow_x: auto` and `max_width: 100%`.
5. **`rx.ui.text` has no `truncate` prop**, which Radix `Text` has.
   `truncate=True` raised `StyleError: rx.ui.text: unknown CSS property
   "truncate". Did you mean "translate"?`. The error is accurate, but the
   suggestion misleads and the parity page doesn't list the difference.
   *Workaround:* a style dict with `overflow`, `text_overflow` and `white_space`.
6. **Two breakpoint scales.** Props use Radix's scale (sm 768, md 1024) and
   style values use the app's (sm 48em, md 62em = 992px). They agree at 768px,
   so most of the layout uses `sm`. To make the revenue card span two columns at
   exactly the grid's `md` (1024px), I used a raw
   `"@media (min-width: 1024px)"` condition key. This is documented as a trap,
   and the docs were right, but it is easy to get wrong.
7. **No icon component in `rx.ui`.** `rx.ui` uses lucide internally (callout,
   toast, color mode, `icon_button` examples all use `rx.icon`), so I used
   `rx.icon`. It isn't a Radix component, but the "rx.ui only" rule leaves it
   ambiguous.
8. **Naming radio and checkbox groups is manual.** `radio_group.root`,
   `checkbox_group.root` and `radio_cards.root` have no label prop, so each gets
   `custom_attrs={"aria-labelledby": ...}` pointing at a text id. Also,
   `checkbox_group.item("SMS", value=...)` takes its label as a child, but
   `radio_group.item` doesn't: each radio needs
   `text(flex(item(value=...), "Label"), as_="label")`, which is verbose and
   inconsistent.
9. **`rx.recharts.area(fill_opacity=...)` is silently a CSS style (recharts, not
   rx.ui).** `Area` has no `fill_opacity` prop, so the keyword became an Emotion
   style that recharts' own `fill-opacity` attribute beats. The sparklines came
   out opaque. *Workaround:* `custom_attrs={"fillOpacity": 0.15}`.
10. **Named colour scales in charts.** `tokens.scale("cyan")[9]` given only to a
    recharts `cell` would be undefined. The docs warn about this, and the legend
    swatches (`rx.ui.box` with the same token) import the scales. This worked
    the first time thanks to the trap list.
11. **Ghost button margins.** Radix-style ghost buttons have negative margins.
    My `margin: 0` override in the sortable headers shifted the labels 8px out
    of line with the cells. Removing it fixed that (my mistake, but easy to make).
12. **Environment, not rx.ui.** Playwright's default `chromium.launch()` looked
    for a headless-shell build that wasn't installed, so the scripts pass
    `executable_path="/opt/pw-browsers/chromium"`.

What worked well: the agent docs (`llms.txt` and the per-component pages) were
accurate and answered nearly every question about props, events and where
attributes land. Controlled `dialog`, `alert_dialog` and `drawer` with
`open`/`on_open_change` worked the first time, including focus moving in,
trapping and returning to the trigger. Returning `rx.ui.toast.success(...)` from
handlers, with one `rx.ui.toast.region()` in the layout, worked well. Compile
errors (`StyleError`) were immediate and named the component. The light/dark
tokens (`tokens.gray.a[5]`, `tokens.color.panel_solid` and the rest) made dark
mode work with no second set of styles.

## Accessibility and responsiveness

**Checked with Playwright** (`scripts/interact.py` and ad-hoc scripts):

- **Keyboard order and focus.** Tabbing goes sidebar links → top-bar search →
  colour toggle → account menu → New order → table search → status filter →
  each sort header → row menus → pagination. Every button and link shows a 2px
  solid focus outline. Text fields show the theme's focus ring on the field box.
- **Dialogs.** "New order" opened with Enter puts focus in the Customer name
  field. Escape closes it and focus returns to "New order". The delete
  confirmation is `role="alertdialog"` and is named by its title.
- **Menus.** A row menu opened with Enter focuses its first item, and the arrow
  keys move between items. The account menu works the same way.
- **Names.** Every control is reached by role and name in the test script:
  sort buttons ("Sort by total"), row menus ("Actions for order NW-2401"),
  "Filter by status", the "Orders pages" navigation, "Revenue range" and "Filter
  by tier" radiogroups, and every form field through its `<label for>`. Icon-only
  buttons have `aria_label`. Groups use `aria-labelledby`. Invalid fields get
  `aria-invalid` and an error with `role="alert"`. The current nav link has
  `aria-current="page"`. Sorted columns carry `aria-sort`. Result counts are
  `aria-live="polite"`. Sparklines are `aria-hidden`, and each KPI badge has an
  `aria_label` such as "Down 0.5% versus last period".
- **Landmarks.** `aside`, `nav` ("Main"), `header`, a `role="search"` form,
  `main`, and the toast region.
- **Responsiveness.** `document.documentElement.scrollWidth` equals the viewport
  on every page at 375px and at 768px, after the segmented-control fix. At
  375px the KPI cards stack, the charts go full width, and the orders table
  scrolls inside its card (on purpose: seven columns don't fit). At 768px and up
  the sidebar is visible and the KPI cards are 2-up, then 4-up from 1024px.
  Under 768px the menu button opens the drawer, whose links close it.
- **Colour modes.** Both modes were checked in every 1440px screenshot. Badge,
  chart and tooltip colours come from tokens, so they follow the mode.

**Not checked:** an automated contrast audit (axe), screen-reader output, Firefox
and WebKit, and `prefers-reduced-motion` (the "Reduce motion" setting is stored
but changes nothing).

## Files

- `dashboard/`: the app (`data.py` seed data, `state.py`, `layout.py` shell,
  `components.py` shared pieces, `pages/`).
- `scripts/shoot.py`: the screenshots and dev-mode console capture.
  `scripts/interact.py`: the end-to-end flows.
- `screenshots/`: every page at 1440×900 in light and dark, Overview and Orders
  at 375×812 in light and dark, Customers and Settings at 375 in light, the
  New order dialog and the user menu open (both modes), the mobile nav drawer,
  and the Notifications and Appearance tabs.
