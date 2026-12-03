# Northwind Ops: rx-design (Radix `rx.*` + `rx.theme`) report

## Summary

Northwind Ops is a four-page operations dashboard (Overview, Orders, Customers,
Settings) built only from the Radix-based Reflex components (`rx.*`), `rx.el.*`
and `rx.recharts`, themed with `rx.App(theme=rx.theme(...))`. All data is seeded
in Python state (`dashboard/data.py`). The "Ledger" identity comes from one
small token stylesheet, `assets/ledger.css`. It holds only CSS custom properties:
it swaps the theme's `orange` and `sand` scales for signal orange and paper/ink,
and sets Radix's radius, shadow, font and surface tokens. A few per-component
`style` props cover the rest. Every flow was driven in Chromium by
`tools/smoke.py`: sorting, pagination, search, the status filter, creating an
invalid then a valid order, refund, view, delete confirmation, the top-bar
search, the tier filter, and settings save/cancel. Every flow passed.

## Checklist

| # | Requirement | Status |
|---|---|---|
| 1 | **Shell**: sidebar with name and nav (Overview, Orders, Customers, Settings); top bar with search, light/dark toggle, user menu (Profile, Settings, Sign out); below 768px the sidebar becomes a menu button that opens a sheet | Done. The sheet is an `rx.dialog` pinned to the left edge, because `rx.drawer` breaks the production build (see Friction). Top-bar search submits to `/orders` with the query applied. |
| 2 | **Overview**: 4 KPI cards (value, up/down badge, sparkline); revenue area chart with a 7/30/90-day segmented control driven by state; orders-by-channel bar chart; recent 5 orders with status badges | Done |
| 3 | **Orders**: ~50 orders; text search; status select; click-to-sort headers; 10 per page; "New order" dialog form (name, channel select, amount, paid switch) with validation that adds the order, closes the dialog and shows a toast; row actions menu (View, Refund, Delete) with delete confirmed in an alert dialog | Done. Sort headers are real `<button>`s with `aria-sort` on the `th`. Refund is disabled for orders that aren't paid. |
| 4 | **Customers**: responsive grid of cards (square initials avatar, name, email, lifetime value, tier badge), search, tier segmented control | Done (1, 2, 3 or 4 columns, depending on width) |
| 5 | **Settings**: tabs (Profile, Notifications, Appearance) with text inputs, textarea, switches, checkbox group, radio group, slider, select, Save/Cancel; save stores the values in state and confirms | Done. Cancel restores the last saved values. The footer shows an "unsaved changes" hint. Save validates the email and shows a toast. |

Result: 5 done, 0 partly done, 0 not done.

## Metrics

| Metric | Value |
|---|---|
| Python LOC (app: `rxconfig.py` + `dashboard/`, non-blank, non-comment lines) | 2,433 (about 560 of them are Google-style docstrings) |
| Files (app source) | 13: 12 `.py` plus `assets/ledger.css` (170 lines, variables only). Tooling not counted: `tools/screenshots.py`, `tools/smoke.py` (191 LOC), `ruff.toml` |
| JS gzip (sum of every `.js` under `.web/build/client`, gzip -9) | 372,950 bytes (20 files) |
| CSS gzip (sum of every `.css`) | 84,941 bytes (2 files). Nearly all of it is the full Radix Themes stylesheet, which the theme loads whole. |
| Dev-mode console errors / warnings | 0 / 0, over all 4 pages in light and dark, with the dialogs, menus, select, tabs and toast exercised. One emotion SSR error (`:first-child` is unsafe) came up during development and was fixed by using `:first-of-type`. |
| Production export | `uv run reflex export --frontend-only --no-zip` passes, in about 6 s warm |
| Lint / types | `ruff check`, `ruff format` and `pyright dashboard tools` are all clean |
| Build time (me) | About 2.5 hours: roughly 1 h writing the app, 45 min on theming and visual iteration, 45 min on verification, screenshots and this report |

## Friction

1. **`rx.drawer` breaks the production build.** vaul 1.1.2 reads
   `document.body` during render (`useScaleBackground`), so
   `reflex export` fails with `ReferenceError: document is not defined`
   during prerender. Dev mode works, so you only hit it at export time.
   *Workaround:* the mobile navigation is an `rx.dialog` whose content is
   restyled as a fixed left sheet (`position: fixed; left: 0; height: 100vh`).
2. **`rx.flex(gap="3")` silently does nothing.** Radix spacing on `rx.flex`
   is the `spacing` prop. `gap` is passed through as the CSS property
   `gap: 3`, which is invalid without a unit and dropped without any warning.
   It cost a screenshot round to notice (toolbar buttons touching, legend
   keys overlapping). *Workaround:* `spacing="N"`, or `gap="16px"`.
3. **`rx.recharts.area(fill_opacity=...)` is silently dropped.** `Area` has no
   `fill_opacity` field. Unknown props just disappear, so the area rendered
   at recharts' default 0.6 opacity, a heavy orange wash. *Workaround:*
   `fill="var(--accent-a3)"`.
4. **`x_axis(axis_line={...})` raises `TypeError`.** It is typed `Var[bool]`,
   though recharts accepts an SVG props object. *Workaround:*
   `axis_line=True, stroke=...`.
5. **`color_scheme="slate"` raises `TypeError`** (slate is a gray scale, not
   an accent). The brief's "Refunded slate" badge uses `color_scheme="gray"`
   with `color`/`box_shadow` set from `rx.color("slate", n)`.
6. **The brief's `rx.App(theme=...)` is deprecated.** Every compile prints
   "App(theme=...) has been deprecated in version 0.9.0 … configure
   `rx.plugins.RadixThemesPlugin(theme=...)`". I kept it, as the brief asks.
7. **You can't give Radix Themes a custom accent hex.** `accent_color`
   only takes the named Radix scales, and `radius` has no "2px" value
   ("small" is 3–12px depending on the token). Every Ledger color, the
   radius, the shadows and the fonts therefore go through CSS variables in a
   stylesheet. Two traps:
   - The Theme element carries a `light`/`dark` class that redeclares
     `--orange-*` on itself. Overriding the scale on `:root` alone has no
     effect, so the override has to target `.radix-themes.radix-themes` too.
   - Portaled content (menus, selects, dialogs) sits outside the app's theme
     element, so inline `style` vars on `rx.theme` can't reach it. Only a
     stylesheet does.

   Radix documents this kind of customization, but the Reflex theming docs
   don't mention it.
8. **The segmented control's selected segment can't use the accent by prop.**
   The indicator color is a token
   (`--segmented-control-indicator-background-color`, set in `ledger.css`).
   The selected label's color needs `style={"&[data-state='on']": ...}` on
   each item.
9. **Shadows are tokens, but so are the outlines.** Radix draws a card's
   border, and the ring around menus and dialogs, as part of
   `--shadow-N` / `--base-card-surface-box-shadow`. Setting them to `none`
   loses the hairline. *Workaround:* set those tokens to
   `0 0 0 1px var(--gray-a6)`. That is a zero-blur ring, which reads as a
   border.
10. **Sonner toasts are off-brand by default**: rich colors (filled green),
    12px corners and a drop shadow. Fixed with
    `rx.toast.provider(rich_colors=False, toast_options=rx.toast.options(style=...))`.
    The toast's own round close button can't be restyled through these props.
11. **A computed var's dependencies are only tracked for attributes read by
    name.** `dirty` first compared `{k: getattr(self, k) for k in ...}`
    against the saved values, and it never recomputed. *Workaround:* read
    each field explicitly. No error or warning points at this.
12. **Pyright on app code.** Class-level state fields are typed as their
    Python values, so `State.errors.contains(...)` is an error until the
    field is declared `rx.Field[dict[str, str]] = rx.field({})`. `foreach`
    items need annotating as `ObjectVar[Order]` for attribute access, and
    `"str" + var` fails type checking where an f-string passes. A partially
    applied handler typed `str | bool` isn't accepted for a `bool`
    `on_change`, so I split it into `set_field` and `set_flag`.
13. **Smaller items.** No number formatting on `NumberVar`, so the money
    labels are formatted in Python (`total_label`, `ltv_label` on the
    dataclasses). Segmented-control items have `role="radio"`, not
    `button`, which matters when writing tests.

## Design

| Brief point | Result | How |
|---|---|---|
| **Surfaces**: paper `#F5F1E8` / ink `#14161A`, flat cards with a 1px hairline (`#D9D2C3` / `#2A2D33`), no shadows anywhere | Matched | `--color-background` per mode, and the `sand` scale's steps 5–6 set to the hairline colors (cards, separators, table rules, inputs). All `--shadow-1..6` and the card surface shadow are a 1px zero-blur ring, so menus, selects, dialogs, popovers and the toast are flat. Panels and cards use a slightly lifted paper (`#FAF7F0` / `#191B20`) so they separate from the page. Measured: `.rt-Card` computes `box-shadow: none`, border from the token. |
| **Color**: ink text (`#1B1B1B` / `#ECE8DF`), one accent `#D9480F` on primary buttons, focus rings, active nav, selected tab/segment, checked switch/checkbox/radio, slider; muted outlined status badges (Paid green, Pending amber, Refunded slate, Failed red) | Matched | The orange scale is rebuilt around `#D9480F` with `color-mix` against paper/ink, and `--focus-8` is the accent. The theme's accent is `orange`, so every listed control picks it up with no per-component work. Status badges are `variant="outline"` with a step-7 ring and a 6px square dot. Two other colors appear: KPI change badges are green/red outlined (the task asks for up/down colour), and the destructive Delete action is red. |
| **Shape**: 2px radius on everything; square avatars | Mostly matched | `--radius-1..6`, `--radius-full` and `--radius-thumb` are all 2px. Buttons, inputs, cards, badges, dialogs, menus, select, segmented control, switch thumbs and avatars all measure 2px. **Exceptions:** the radio indicators stay round (Radix draws them as circles), and sonner's close button is round. |
| **Type**: Fraunces headings, Inter body; small uppercase labels with 0.08em spacing for labels, table headers and sidebar sections; large tabular Fraunces KPI values | Matched | Google Fonts via `stylesheets=[...]`, mapped through `--heading-font-family` / `--default-font-family`. A shared `LABEL_STYLE` (11px, 600, uppercase, 0.08em) is used for field labels, table headers, KPI labels and sidebar sections. KPI and customer figures are Fraunces 32px / 22px with `tabular-nums lining-nums`. |
| **Density**: 36px table rows, 32px controls, 8px rhythm | Matched | Measured in the browser: table rows 36px (`--table-cell-padding` tightened on the table, since Radix's size 1 gave 38px), inputs, selects and buttons 32px (Radix size 2), pagination 24px. Spacing uses 4/8/12/16/24/32px. |
| **Charts**: accent for the main series, neutral greys for the rest, hairline grid, no shadows or gradients | Matched | The revenue line is orange with a flat `--accent-a3` fill (no gradient). The previous period is a dashed grey line, the bars are orange (this period) against grey (last period), the grid and axis are hairline-colored, and the tooltip is flat with a hairline border. Legends are custom, so they match the type. |

Matched 5, partly matched 1 (shape: round radios and sonner's close button), missed 0.

The hard parts were all about where Radix keeps its look: the accent and radius
can't be set by value, the Theme element redeclares scales on itself, and
portals escape the app's theme node. Once the overrides target the scale
tokens (not `--accent-*`) on both `:root` and `.radix-themes`, every
component, portals included, follows without per-component styling.

## Accessibility and responsiveness

- **Keyboard:**
  - The smoke test opens a row's actions menu with Enter on the focused
    trigger, and closes dialogs with Escape.
  - Radix gives the dialogs, alert dialog, menus, select and tabs focus
    trapping and arrow-key navigation. Dialog focus returns to the trigger.
  - The focus ring is the 2px orange outline from `--focus-8`; it shows on
    the focused tab in the settings screenshots. The custom sort buttons
    have their own `:focus-visible` outline.
- **Labels and names:**
  - Every form control has a `<label for>`, `aria-label` or
    `aria-labelledby`. The checkbox and radio options are wrapped in labels.
  - Validation errors are linked through `aria-describedby` /
    `aria-invalid`.
  - Icon-only buttons have names: "Open navigation", "Toggle light and dark
    mode", "Actions for order NW-1250", "Previous page", "Page 3".
  - The current nav link has `aria-current="page"`, sortable headers have
    `aria-sort`, and the search form has `role="search"`.
  - Dialogs have titles and descriptions; the nav sheet's are visually
    hidden.
- **Contrast:**
  - Muted text is about 6.2:1 on paper in light mode and about 6.3:1 in dark.
  - White on `#D9480F` is about 4.3:1. That passes for large and bold text
    but is slightly under AA for the 14px medium button labels. It is the
    brief's color and I kept it.
- **Responsive:** checked at 375, 768 and 1440px wide.
  - Below 768px the sidebar is hidden behind a menu button that opens the
    sheet.
  - KPI cards go 1 → 2 → 4 columns and the charts stack.
  - The orders table scrolls horizontally inside its card.
  - Customer cards go 1 → 2 → 3 → 4 columns, and toolbars wrap.
  - At 375px the top-bar search field is narrow: its placeholder is cut off
    after a few characters, but it still works.

Screenshots are in `screenshots/`: every page at 1440 light and dark;
Overview and Orders at 375; Overview at 768; the nav sheet; the New order
dialog (empty and with errors); the user menu; the row actions menu; the
status select; the settings tabs; and the saved toast.
