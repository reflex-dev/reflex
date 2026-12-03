# Northwind Ops — rx.ui build report

## Summary

Northwind Ops is a four-page operations dashboard built with `rx.ui` components only
(plus `rx.el` for landmarks/SVG gradient stops, `rx.recharts` for charts, and `rx.icon`
for icons — see Friction #2). All data is seeded in Python state (`dashboard/data.py`).

- The shell has a sticky sidebar. Below 768px it becomes a left drawer. The top bar has a search box that jumps to filtered orders, a color mode toggle and a user menu.
- **Overview** has 4 KPI cards with change badges and sparklines, a revenue area chart with a 7/30/90-day segmented control, an orders-by-channel bar chart, recent orders, and a monthly goals card.
- **Orders** has a 50-row table with search, a status select, sortable headers and 10-per-page pagination. A "New order" dialog validates its fields. Each row has an action menu: View opens a dialog, Refund marks the order refunded, and Delete asks for confirmation in an alert dialog.
- **Customers** shows a responsive card grid with search and a tier segmented control.
- **Settings** has tabbed forms: text inputs, textarea, selects, switches, checkbox group, radio group and slider. It tracks unsaved changes and has Save and Cancel.

Confirmations appear as an auto-dismissing callout in a polite live region, because `rx.ui` has no toast.

`scripts/interactions.py` drives every feature in Chromium and asserts the results. `scripts/screenshots.py` produces the screenshots and the console log.

## Checklist

1. **Shell** — done. Sidebar with brand and nav (active link has `aria-current="page"`). Top bar has search (sets the orders filter and opens `/orders`), `rx.ui.color_mode.button`, and a user dropdown (Profile, Settings, Sign out). Below 768px the sidebar is hidden and a menu button opens it in an `rx.ui.drawer` from the left. Sign out is a no-op, because there is no auth in sample data.
2. **Overview** — done. 4 KPI cards with coloured up/down badges and sparklines. Revenue area chart with an `rx.ui.segmented_control` (7/30/90 days) driving a computed var. "Orders by channel" horizontal bar chart. "Recent orders" with Paid/Pending/Refunded/Failed badges.
3. **Orders** — done. 50 orders, text search (debounced), status `rx.ui.select`, sortable column headers with `aria-sort` (click again to reverse), and 10 per page with first/prev/next/last. The "New order" dialog has customer, channel select, amount and a paid switch. It validates required fields and a positive amount, shows inline errors, adds the order to the top of the table, closes, and shows a success callout. Row action menu: View (dialog), Refund (disabled unless Paid), Delete (alert-dialog confirmation).
4. **Customers** — done. Responsive grid (1/2/3 columns) of cards with initials avatar, name, email, lifetime value, order count, city and tier badge. Has search and a tier segmented control (All/Gold/Silver/Bronze) and an empty state.
5. **Settings** — done. Tabs Profile / Notifications / Appearance:
   - Profile: text inputs (name, email), a role select and a bio textarea.
   - Notifications: 3 switches, a checkbox group, and a low-stock slider with a live value.
   - Appearance: color mode switch, density radio group, and a currency select.

   Save validates and stores a snapshot in state, then shows a confirmation callout and "saved at". Cancel restores the snapshot. Both are disabled when nothing changed.

## Metrics

| Metric | Value |
| --- | --- |
| Python LOC (app: `rxconfig.py` + `dashboard/`, excluding blank and comment lines) | 2,324 (1,915 also excluding docstrings) |
| Python LOC of the verification scripts (`scripts/`) | 230 |
| Python files | 13 (11 app, 2 scripts) |
| JS gzip (sum of every `.js` under `.web/build/client`, 20 files) | 419,598 bytes |
| CSS gzip (1 file) | 43,277 bytes |
| Dev-mode console errors / warnings | 0 / 0 (all pages, both modes, plus the full interaction run) |
| Production build (`reflex export --frontend-only --no-zip`) | ~11 s, no warnings besides the `rx.ui` experimental notice |
| Time taken | roughly 1.5–2 hours including verification |

The largest JS chunks were `emotion-react…js` (127 kB gz; it also holds the recharts code), `es6…js` (75 kB), `entry.client` (68 kB), `createLucideIcon` (38 kB) and `components` (37 kB). The charts and icons account for much of the JS. The `rx.ui` styles themselves compile to the single 43 kB CSS file.

## Friction

1. **No toast in `rx.ui`.** The spec wanted a toast or callout. `rx.toast` (sonner) is a different library, so I built a notice from `rx.ui.callout` in a fixed `role="status"` / `aria-live="polite"` box. A background event clears it after 4 s, and a serial number stops an old timer from clearing a newer notice. The helper is about 40 lines.
2. **No icon set of its own.** `rx.ui` has no icons, yet its own components depend on Lucide: `callout(icon="info")` builds an `rx.icon`, and `color_mode.button` renders Lucide icons. The `-ui` docs use `rx.icon` in their examples (`icon_button`, `input.slot`). So I used `rx.icon` throughout. The "only rx.ui" rule is ambiguous here, and the Lucide chunk is about 38 kB gz.
3. **`rx.ui.dropdown_menu` has no `label` (or `group`) part.** The namespace only has root, trigger, content, item, separator, sub, sub_trigger and sub_content, even though `_menu.py` defines `MenuLabel` and `MenuGroup`. `rx.ui.dropdown_menu.label(...)` raised `AttributeError: 'DropdownMenu' object has no attribute 'label'`. I used a plain `rx.ui.box` with two texts as the menu header.
4. **Select placeholder not shown for an empty controlled value.** `rx.ui.select.root(value=State.channel)` with `channel == ""` showed an empty trigger, not the `placeholder` of the trigger. With Radix, `""` shows the placeholder. The workaround was `value=rx.cond(State.channel != "", State.channel, rx.Var.create(None))`. That then produced a compile warning: "Passing None to a Var that is not explicitly marked as Optional … is deprecated". I silenced it with `.to(str)`.
5. **`rx.breakpoints` names different widths in a style and in a prop.** In `style`, keys map to Reflex's breakpoints (`xs` 30em, `sm` 48em = 768px, `md` 62em = 992px, …). In a prop such as `columns=`, `md` is Radix's 768px. My sidebar used `style={"display": rx.breakpoints(initial="none", md="flex")}` and stayed hidden at 768px until I found the compiled `@media (width>=62em)`. The styling doc mentions both systems in separate paragraphs, but nothing warns that the same key means two widths. I switched every style breakpoint to `sm`/`xs` and left a comment in `layout.py`.
6. **The drawer has no panel look.** `rx.ui.drawer.content` is unstyled apart from `display:flex`: no background, size, position or shadow. Every drawer has to set `position`, edges, `width`, `background_color` and `box_shadow` itself, as the doc example does. There is also no visually-hidden helper for the required title. I wrote the visually-hidden style by hand, also for the "Actions" column header.
7. **No error state for inputs and selects.** `aria_invalid` is passed through but not styled. A red field would need `color_scheme` bound to state, which the docs say imports all 26 accent scales (about 21 kB of CSS). I kept static styles and show inline red error text linked with `aria-describedby`.
8. **Select trigger role.** `aria_label` on `rx.ui.select.trigger` works, but the trigger is a `combobox`, not a `button`, so a test written against Radix's `rx.select` needs to change. This is correct ARIA but not mentioned in the "Differences" docs I read.
9. **Recharts `tick_formatter`.** `tick_formatter=rx.Var("(v) => …")` raises `TypeError: tick_formatter must be a FunctionVar or JavaScript function expression.`, while a plain Python string of JS is accepted. This is a confusing message (not `rx.ui`).
10. **Computed var dependencies (core Reflex, not `rx.ui`).** A `@rx.var` that reads fields through a helper using `getattr` never recomputed, so "unsaved changes" stayed false. I fixed it with `@rx.var(deps=[...], auto_deps=False)`.
11. **Form control warning (helpful).** `rx.ui.form` warns at compile time when a control has an `id` but no `name`. It was a good catch, but the warning fires even when the form is fully state-controlled. I added names.
12. **Color mode in automation.** Forcing dark mode for screenshots needed both `localStorage.theme` and `last_compiled_theme`, because dev mode resets the theme when the latter differs. This is not `rx.ui`-specific.

Things that worked well: the components took Radix props unchanged. `StyleError` messages were precise. Controlled `dialog` and `alert_dialog` with no trigger, opened from a menu item, worked first time, with focus trapping and Escape. Tokens (`rx.ui.tokens.gray.a[5]`, `tokens.color.panel_solid`) are `light-dark()` values, so they worked in SVG presentation attributes for the charts and gave correct dark mode with no extra code.

## Accessibility and responsiveness

Checked with Playwright (`scripts/interactions.py` plus manual tab-order probes):

- **Keyboard.** Tab order goes through the nav links, top-bar search, color toggle, user menu, page actions, toolbar and sortable headers. Focus rings are visible on links (custom `:focus-visible` outline), buttons and sort headers. The user menu opens with Enter and closes with Escape, returning focus. Dialogs trap focus and close with Escape. The alert dialog closes only through its buttons or Escape. The slider moves with arrow keys, and the segmented controls are native radio groups (arrow keys).
- **Labels.** Every input is labelled: `html_for` labels, `aria_label` on search, select triggers, slider and icon buttons ("Actions for order NW-1050", "Open navigation", "Account menu"). The checkbox and radio groups are named with `aria-labelledby`. Sortable headers expose `aria-sort`. The current nav link has `aria-current="page"`. Notices are in a polite live region, and form errors use `role="alert"` with `aria-describedby`. The sparklines are `aria-hidden`, and KPI badges have an `aria_label` spelling out the change.
- **Responsive.**
  - 375px: drawer navigation, single-column KPI cards and charts. The orders table hides the Channel column and scrolls horizontally for the rest.
  - 768px: sidebar visible, 2-column KPIs.
  - 1440px: 4 KPIs, a 5:3 chart grid, and a 3-column customer grid.

  Screenshots are in `screenshots/` (all pages at 1440 light and dark; overview and orders at 375; overview at 768; the new-order dialog with validation errors; the user menu; the mobile drawer; the settings notifications and appearance tabs).
- **Not checked.** No screen-reader pass and no formal contrast audit. Contrast relies on the Radix colour scales. Gray step 11 text on panels reads fine in both modes in the screenshots.
