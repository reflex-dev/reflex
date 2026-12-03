# Northwind Ops — Radix (`rx.*`) build report

## Summary

Northwind Ops is a four-page operations dashboard built only with the Radix-based
`rx.*` components, `rx.el.*` and `rx.recharts`, themed with
`rx.App(theme=rx.theme(accent_color="indigo", gray_color="slate", has_background=True))`.
No hand-written CSS framework is used, only style props. All data is seeded in
Python (`dashboard/data.py`, fixed random seeds) and held in Reflex state
(`dashboard/state.py`).

- **Shell:** a sticky sidebar, plus a top bar with order search, a colour-mode
  toggle and a user menu. Below 768px the sidebar becomes a menu button that
  opens a left `rx.drawer`.
- **Overview:** four KPI cards with change badges and sparklines, all
  recomputed for the selected range. A revenue area chart switches between
  7, 30 and 90 days with a segmented control. There is also an orders-by-channel
  bar chart, a recent orders list and an inventory card.
- **Orders:** a 50-row table with search, a status filter, sortable headers
  (`aria-sort`) and 10-per-page pagination. A validated "New order" dialog
  adds an order and shows a toast. Each row has an actions menu (View opens a
  details dialog, Refund, and Delete with an alert-dialog confirmation).
- **Customers:** a responsive card grid with search and a tier segmented
  control.
- **Settings:** tabbed sections with draft/saved state, an unsaved-changes
  indicator, and Save/Cancel with toasts. Saved settings take effect:
  "Compact" density shrinks the orders table, and the default range sets the
  Overview chart on load.

`tools/interact.py` is a Playwright script that drives every feature end to
end, and it passes. `tools/capture.py` takes the screenshots and collects
console messages.

## Checklist

| # | Requirement | Status |
|---|---|---|
| 1 | Shell: sidebar with name + nav (Overview, Orders, Customers, Settings); top bar with search, light/dark toggle, user menu (Profile, Settings, Sign out); < 768px sidebar → menu button + drawer | **Done** |
| 2 | Overview: 4 KPI cards (value, coloured up/down badge, trend line); revenue area chart with 7/30/90 segmented control from state; orders-by-channel bar chart; recent orders (5) with status badges | **Done** |
| 3 | Orders: ~50-row table (id, customer, date, channel, status, total), text search, status select, click-to-sort headers, 10/page pagination; "New order" dialog (name, channel select, amount, paid switch) with validation, adds row, closes, toast; row actions menu (View, Refund, Delete with alert-dialog confirm) | **Done** |
| 4 | Customers: responsive grid of cards (initials avatar, name, email, LTV, tier badge), search, tier filter (segmented control) | **Done** |
| 5 | Settings: tabs (Profile, Notifications, Appearance) with text inputs, textarea, switches, checkbox group, radio group, slider (low-stock threshold), select, Save/Cancel storing values in state with confirmation | **Done** |

Notes:
- Below 992px the orders table hides the Date and Channel columns, and below
  768px the customer name moves under the order id, so Status, Total and
  Actions stay visible at 375px. Search still matches the hidden columns.
- The top-bar search searches orders: Enter sends the query to `/orders` with
  the search field filled in.

## Metrics

| Metric | Value |
|---|---|
| Python LOC (app: `rxconfig.py` + `dashboard/`, excluding blank and comment lines; docstrings counted) | **2,309** (1,964 without docstrings) |
| App Python files | 11 (9 non-empty modules + 2 empty `__init__.py`) |
| Helper scripts (not part of the app) | `tools/capture.py`, `tools/interact.py` (224 LOC) |
| Files committed under `dashboards/rx/` | 33 (11 app .py, 2 tools, 13 screenshots, the generated `reflex.lock/` frontend lockfile (2 files), `.gitignore`, `REPORT.md`, `metrics.json`) |
| JS, gzip -9, sum of 17 `.js` files under `.web/build/client` | **376,264 bytes** |
| CSS, gzip -9, 1 `.css` file | **82,431 bytes** (the whole Radix Themes stylesheet, 698 KB raw) |
| Dev-mode browser console errors / warnings | **0 / 0** on all four pages. This covers loads in light and dark mode and the full interaction run: dialogs, menus, drawer, toasts, sort, paginate, create, refund, delete, save settings. |
| Production build time | ~4.5 s (`reflex export --frontend-only --no-zip`, warm `.web`) |
| Time to build the app | about 1.5 hours, including verification and this report |

Screenshots are in `screenshots/`:
- `{overview,orders,customers,settings}-1440-{light,dark}.png`
- `{overview,orders}-375-light.png`
- `orders-new-order-dialog-1440-light.png`
- `user-menu-1440-light.png`
- `nav-drawer-375-light.png` (extra)

## Friction

In rough order of how much each one cost:

1. **Unknown props fail silently: `gap="3"` and `truncate=True`.** On `rx.flex`,
   `gap="3"` is passed through as raw CSS `gap: 3`, which is invalid and
   ignored, so items touched with no error. Radix spacing has to go through
   `spacing="3"`. In the same way, `rx.text(..., truncate=True)` compiled to
   `css={{truncate: true}}`: Radix Text has a `truncate` prop, but Reflex
   doesn't expose it, and unknown kwargs become CSS without a warning. Both
   only showed up in screenshots. *Fix:* replaced `gap=` with `spacing=`, and
   used `white_space`/`overflow`/`text_overflow` for truncation.
2. **A computed var silently went stale.** `SettingsState.dirty` compared a
   dict built with `getattr(self, key)` over field names. Automatic dependency
   tracking can't see those reads, so the var never recomputed and the Save
   button stayed disabled. There was no compile-time warning. *Fix:*
   `@rx.var(deps=[...], auto_deps=False)`. I only found it through the
   Playwright run.
3. **`rx.App(theme=...)` is deprecated, but the docs and this task use it.**
   Every compile prints "App(theme=...) has been deprecated in version 0.9.0;
   configure `rx.plugins.RadixThemesPlugin(theme=...)`". Yet
   `docs/library/other/theme.md` still shows `rx.App(theme=...)` as the way to
   set a theme. Without `RadixThemesPlugin()` in `rxconfig.py` you get a
   second "implicit Radix Themes enablement" deprecation. *Fix:* followed the
   task (theme on `rx.App`), added `RadixThemesPlugin()` to `rxconfig.py`, and
   accepted the one backend warning. The browser console is clean.
4. **`rx.dropdown_menu.label` doesn't exist.** Radix has `DropdownMenu.Label`;
   Reflex raises `AttributeError: 'DropdownMenu' object has no attribute
   'label'`. *Fix:* a plain `rx.box` with two `rx.text`s for the
   name/email header.
5. **Dialog descriptions take no Text props.** `rx.dialog.description` and
   `rx.alert_dialog.description` declare no props, so `size="2"` and
   `color_scheme="gray"` were silently dropped, and the description rendered
   large and in body colour. Radix Themes' description does accept Text props.
   *Fix:* `font_size="var(--font-size-2)"` and
   `color=rx.color("gray", 11)` through a shared style dict.
6. **Recharts style dicts are not camel-cased.** `tick={"font_size": 12}`,
   `content_style={"border_radius": ...}` and similar pass to recharts
   verbatim, unlike component style props, which accept snake_case. The ticks
   stayed 16px and long y-axis labels were clipped ("Dnline store"). *Fix:*
   camelCase keys inside those dicts.
7. **There are two breakpoint scales.** List or `rx.breakpoints` values on CSS
   props use Reflex's scale (xs 30em, sm 48em, md 62em, lg 80em).
   `rx.breakpoints` on Radix props such as `rx.grid(columns=...)` or
   `rx.flex(direction=...)` go to Radix, where xs/sm/md/lg mean 520, 768, 1024
   and 1280px. So the same `md` means 992px in one place and 1024px in the
   other. *Fix:* designed around `sm` = 768 (the same in both) and checked
   375, 767, 768, 1024 and 1440 in the browser.
8. **The drawer docs are thin and look wrong in dark mode.** `drawer.md` is
   marked low-level only. Its examples hard-code `background_color="#FFF"`,
   which breaks in dark mode, and position the content by hand. They don't
   mention that `rx.drawer.title` and `rx.drawer.description` exist or are
   needed for an accessible dialog; I found them in the source. *Fix:*
   positioned the content with style props, used `rx.color("gray", 1)` for the
   background, and added visually hidden title and description.
9. **`rx.checkbox_group` is undocumented.** `rx.checkbox_group` exists, but
   `docs/library/forms/` has no page for it, so I didn't know about it while
   building. *Fix:* the "Notify me about" group is a `<fieldset>`/`<legend>`
   with four `rx.checkbox`es, which works and is accessible.
10. **Small type and API papercuts.**
    - `rx.segmented_control` `on_change` is typed `str | list[str]`, so
      handlers need an `isinstance` guard.
    - `color_scheme` can't be "accent", so the active pagination button
      repeats `"indigo"` from the theme.
    - The "Built with Reflex" badge is on by default and needs
      `show_built_with_reflex=False`.
11. **The bundled Chromium headless shell was missing.** Playwright's default
    launch failed, which was expected. *Fix:*
    `executable_path="/opt/pw-browsers/chromium"`.

What worked well: dialogs, alert dialogs, dropdown menus, select, tabs,
segmented control, toasts and focus management all behaved correctly with no
extra work, including keyboard use and Escape. Light and dark mode needed no
per-component work as long as colours came from `rx.color(...)` or
`var(--...)`. Dataclass state vars worked smoothly with `rx.foreach`, both for
nested access (`kpi.spark`) and for in-place mutation (`order.status = ...`).

## Accessibility and responsiveness

Checked with Playwright in Chromium:

- **Keyboard.** The Tab order is: skip link, the four nav links, search,
  theme toggle, user menu, page actions, then table controls. Every focused
  control shows a Radix focus ring (screenshotted). The skip link appears on
  focus and jumps to `<main id="main">`. Dropdown menus open and move with
  Enter and the arrow keys, and dialogs trap focus and close on Escape. The
  delete confirmation is a `role=alertdialog`. The interaction script drives
  these by role and name and passes.
- **Labels.** Every input, select, switch, checkbox and slider has an
  accessible name: a `<label for>`, `aria-label` or `aria-labelledby`. The
  test script finds them with `get_by_label`/`get_by_role(name=...)`.
  Icon-only buttons have `aria-label`s, such as "Actions for order NW-1250",
  "Toggle dark mode" and "Open navigation". Sortable headers set `aria-sort`,
  the current nav link and page button set `aria-current`, and form errors are
  linked with `aria-invalid` and `aria-describedby`. The pagination summary
  and customer count are `aria-live="polite"`. Sparklines are `aria-hidden`,
  and the change badges carry a spoken label such as "Up +6.1% versus
  previous period".
- **Contrast.** It relies on Radix's gray-11/gray-12 text steps on both themes.
  I did not run an automated contrast audit (no axe-core in the allowed
  stack).
- **Responsive.** I checked document `scrollWidth` at 375, 767, 768 and 1024px.
  There is no horizontal page overflow at any of them.
  - 375px: the KPI cards stack in one column, and the orders table collapses
    to Order (with the customer underneath), Status, Total and Actions.
  - 767px and below: the drawer replaces the sidebar.
  - 768px: the sidebar is shown and the orders table drops Date and Channel.
  - 1024px and up: the charts sit in a 3-column grid.
  - 1440px: everything shows, with content capped at 1280px wide.
- **Known gaps.**
  - The table's hidden columns aren't announced as hidden. They are removed
    with `display: none`, so screen readers skip them too; that's consistent,
    but the date isn't available on mobile.
  - The KPI sparklines carry no data for screen-reader users beyond the
    badge.
