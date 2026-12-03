# Northwind Ops — rx.ui build report

## Summary

Northwind Ops is a four-page operations dashboard built with `rx.ui` components, `rx.el` elements and `rx.recharts`. All of its data is seeded sample data held in Reflex state.

- **Shell:** a sticky sidebar (with a drawer below 768px), a top bar with a search field that jumps to Orders, a colour-mode toggle, and a user menu.
- **Overview:** KPI cards with sparklines, a revenue area chart with a 7/30/90-day range and a dashed line for the previous period, an orders-by-channel bar chart, and the five most recent orders.
- **Orders:** a table of 52 orders with debounced search, a status filter, sortable columns (with `aria-sort`) and pagination. There is a validated "New order" dialog, a menu on each row (View dialog, Refund, Delete with an alert-dialog confirmation), and a success callout.
- **Customers:** a responsive grid of customer cards with search and a tier filter (segmented control).
- **Settings:** three tabs (Profile, Notifications, Appearance). Edits go to a draft in state; Save/Cancel commit or revert it, and an unsaved-changes hint shows in between.

The theme is `UIPlugin(theme=rx.ui.Theme(accent_color="indigo", gray_color="slate"))`. Every colour comes from `rx.ui.tokens` or `rx.color`, so light and dark mode need no extra rules.

The Python is in `dashboard/` (`data.py` seed, `state.py`, `components.py` shell and shared parts, and `pages/*`). Verification scripts are in `scripts/`:

- `shoot.py`: screenshots and console capture.
- `interact.py`: runs through every interaction end to end.
- `a11y.py`: tab order, focus rings and the mobile drawer.

## Checklist

| # | Requirement | Status |
|---|---|---|
| 1 | Shell: sidebar with name and nav (active item highlighted, `aria-current`), top bar with search, light/dark toggle, user menu (Profile, Settings, Sign out); below 768px a menu button opens the nav in a left drawer | Done |
| 2 | Overview: 4 KPI cards (value, coloured up/down badge, trend line); revenue area chart with segmented 7/30/90-day control driven by state; "Orders by channel" bar chart; "Recent orders" card with 5 latest orders and status badges | Done |
| 3 | Orders: ~50 orders (52) with id/customer/date/channel/status/total; text search; status select; click-to-sort headers; 10 per page pagination; "New order" dialog (customer, channel select, amount, paid switch) with validation, adds the row, closes and shows a success callout; per-row actions menu (View, Refund, Delete with alert-dialog confirmation) | Done |
| 4 | Customers: responsive card grid (avatar initials, name, email, lifetime value, tier badge), search and tier segmented control | Done |
| 5 | Settings: tabs Profile / Notifications / Appearance with text inputs, textarea, switches, checkbox group, radio group (and radio cards), slider, selects, Save/Cancel; Save stores to state and shows a confirmation callout | Done |

Notes:

- Sign out has no auth to end, so it just goes back to Overview.
- The success message is a callout rather than a toast: `rx.ui` has no toast, and `rx.toast` is a separate library (sonner).
- The Overview "Export" button downloads the orders as CSV.

## Metrics

| Metric | Value |
|---|---|
| Python lines (app + `rxconfig.py`, excluding blank lines and `#` comments) | 2,444 (2,009 if docstrings are excluded too) |
| Python files in the app | 11 (plus 3 verification scripts in `scripts/`, 331 lines) |
| JS, gzip -9, sum of 24 `.js` files in `.web/build/client` | 420,484 bytes |
| CSS, gzip -9, sum of 1 `.css` file | 27,026 bytes |
| Dev-mode console errors / warnings (all 4 pages, light and dark, plus the full interaction run) | 0 / 0 |
| `reflex export --frontend-only --no-zip` | Succeeds; about 11 s wall time |
| Build time (my effort) | Roughly 2.5–3 hours, including verification and the write-up |

Where the JS goes, gzipped:

- About 121 kB: the Overview route chunk, mostly recharts.
- 68 kB: the React/React Router entry.
- 60 kB: the shared UI SDK chunk. The bundler named it `amber-*.js` after its first module, which makes it look like a colour scale.
- 38 kB: lucide icons.
- 15 kB each: the sheet (drawer) and select chunks.

The CSS defines these colour scales: indigo (the accent), slate (the gray), and grass, amber, red, gray, violet and bronze from literal `color_scheme`s. I kept `color_scheme` off state on purpose, because a state-bound one would import all 26 scales. Status and tier badges use `rx.match` over literal badges instead.

`ruff check`, `ruff format` and `pyright` pass on `dashboard/` and `scripts/` (a local `ruff.toml` extends the repo config and relaxes `print`/`INP` for the scripts).

## Friction

Each item says what happened and what I did about it. I filed nothing against the framework and changed nothing outside `dashboards/ui/`.

1. **Props on the high-level `rx.ui.select` are silently dropped.** `rx.ui.select([...], aria_label="Filter by status", style={"max_width": "320px"})` puts both props on the UI SDK `Select` root, which renders no DOM element, so neither takes effect.
   - The trigger had no accessible name, and the width was ignored.
   - There was no error or warning. I only found out from Playwright's accessibility tree and a screenshot.
   - Only `id` reaches the trigger button.
   - **Workaround:** a `<label html_for=id>` for the name, and an `rx.ui.box` wrapper for the width.
2. **Breakpoints mean different widths in props and in styles.** In a responsive *prop* (`columns=rx.breakpoints(md="2")`), `md` is the Radix value: 768px. In a *style* value, `rx.breakpoints` uses the app's scale (`xs..xl` = 30/48/62/80/96em), so `md` is 992px and `lg` is 1280px.
   - The styling doc does say this, but nothing warns when the two are mixed, and the same keyword means a different width.
   - I wrote `display=rx.breakpoints(initial="none", md="block")`, expecting 768px. The sidebar actually appeared at 992px.
   - On the Overview, the grid's `columns` prop switched at 1024px but the card's `grid_column` style switched at 1280px, which broke the layout between those widths.
   - **Fix:** use `sm` (=768px) in styles, and set the Overview grid's columns as a style so both use one scale.
3. **A state-controlled `rx.ui.slider` loses fast keyboard steps.** With `value=[State.x]` and `on_change=State.set_x`, two quick ArrowRight presses advance only one step: the second press reads the stale `value` prop before the server echo arrives. Presses 300ms apart work.
   - Text inputs are wrapped in a debounced control that avoids this; the slider isn't.
   - An extra `.throttle(50)` I had added made it worse by dropping events.
   - **Workaround:** an uncontrolled slider (`default_value`) with `key=SettingsState.revision`, which the handler bumps on Cancel to remount the slider with the saved value.
4. **`rx.ui.dialog.description` doesn't take text props.** `size="2", color_scheme="gray"` raises `StyleError: rx.ui.dialog.description: unknown CSS property "size"`, though `rx.dialog.description` accepts them. The error is clear and the rest of the API is close to `rx`, so this was easy to hit. **Fix:** pass `style={"font_size": tokens.font_size[2], "color": tokens.gray[11]}`.
5. **`rx.ui.color_mode.button()` has no accessible name by default.** Keyboard and screen-reader users land on a bare "button". **Fix:** pass `aria_label="Toggle dark mode"`. A default label would be better.
6. **The component pages are thin.** Most `-ui` pages are one example plus "the **rx** tab documents the props in depth".
   - I still had to read the source (`components/*.py`) to find event names and their payloads.
   - Examples: `on_value_change` on `checkbox_group` and `radio_cards` but `on_change` on `radio_group`; `on_change` on the segmented control, which gets the string value; `slider.on_change` passes a list.
   - I also had to read the source to learn what reaches the DOM (see item 1).
7. **No toast, no sidebar/nav primitive, no visually-hidden helper.**
   - I used a callout for success messages.
   - The sidebar is built from `rx.ui.link` with two literal styles switched by `rx.cond` on the active route.
   - An inline sr-only style is repeated three times, for the drawer title, the "Actions" column header and the up/down text on KPI badges.
8. **The segmented control's native radio is visually hidden under a label.** Playwright's `get_by_role("radio").check()` fails ("subtree intercepts pointer events"), and `check(force=True)` doesn't change the value. Real clicks on the label and arrow keys work. This only affects test tooling, but it cost time.
9. **Recharts styling is outside `rx.ui`.**
   - Charts need `rx.color(...)` and token strings passed by hand.
   - The axis `font_size` prop had no effect; `tick={"fontSize": 12}` did.
   - Recharts 3 makes every chart a Tab stop. I turned that off for the decorative sparklines with `custom_attrs={"accessibilityLayer": False, "aria-hidden": "true"}`.
   - A scale used only in a chart is never imported. `rx.color("tomato", 9)` passed to a recharts `stroke` is a bare `var(--tomato-9)`, which is undefined because nothing else imports tomato, so the line would draw with no colour. I found this by grepping the built CSS and switched to `red`, which the badges already import.
   - This is not an `rx.ui` issue, but it is part of building a dashboard with this stack.
10. **Icons:** `rx.ui` has no icon component, so I used `rx.icon` (lucide), as the `rx.ui` docs do in their own input-slot example. Lucide costs 38 kB of gzipped JS here.
11. **Smaller points.**
    - The app warns once that `rx.ui` is experimental, as documented.
    - Passing `disable_plugins=["...SitemapPlugin"]` as a string is deprecated; I switched to the class.
    - The `rx.ui.select` chunk and the shared UI SDK chunk load on every page that has a select or menu, and every page has the user menu.

One false alarm: I first thought a controlled dialog closed with Escape left the page `inert`. Escape had been pressed before the server-driven `open=True` arrived, so the dialog then opened normally, and the leftover `inert` I saw later was the exit animation. Neither is a bug.

## Accessibility and responsiveness

Checked with Playwright (`scripts/a11y.py`, `scripts/interact.py`) and screenshots:

- **Keyboard:**
  - A "Skip to content" link comes first, then the nav, search, colour-mode toggle and user menu.
  - The user menu opens with Enter and closes with Escape.
  - The segmented control works with arrow keys, the slider with arrow keys (after fix 3), and the tabs with arrow keys.
  - Dialogs trap focus and close with Escape.
  - The mobile drawer opens from its button, focuses its first link, closes with Escape and returns focus to the menu button.
  - Every tab stop has a visible focus indicator: outlines on links and buttons, rings on text fields and tab triggers. My nav links add their own `:focus-visible` outline.
- **Labels:**
  - Every form control has a programmatic label: `<label for>` on the text fields, selects and the slider (`aria-label`); wrapping labels on switches and checkboxes; `fieldset`/`legend` for the checkbox group, the radio group and the radio cards.
  - Icon-only buttons have `aria-label`, for example "Actions for order NW-1052", "Next page" and "Open navigation".
  - Sort headers are buttons, and their cells carry `aria-sort`.
  - Validation messages use `role="alert"`; the success callouts and the "Showing x–y" text are live regions.
- **Colour:**
  - The KPI change badges pair colour with an arrow icon and hidden "Up"/"Down" text.
  - A falling refund rate shows green, because a falling refund rate is good news.
- **Responsive:**
  - Below 768px the sidebar is replaced by the drawer, and from 768px up the sidebar shows. I checked both sides at 767 and 768.
  - `document.scrollWidth` equals the viewport width on every page at 375, 767, 768, 1100 and 1440.
  - Wide tables scroll inside their card, and the five-option tier control scrolls inside its own box on phones.
  - KPI and customer grids go from 1 column to 2, then 3 or 4.
  - Screenshots in `screenshots/` cover every page at 1440 in light and dark mode, Overview and Orders at 375, Orders at 768, the open New order dialog, the open user menu, the mobile drawer, and the Notifications and Appearance tabs.
- **Not done:** no automated axe or contrast audit, and no screen-reader run. Contrast relies on the Radix colour steps (step 11 for secondary text, step 12 for primary).
