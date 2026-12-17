# components — reflex 0.12.1a1 train (radix 0.12.1a1, sonner 0.10.2a1, dataeditor 0.10.3a1, plotly 0.11.1a1)

Agent: components cluster. Ports 3300-3319 / 8300-8319. All runs from PyPI venvs:
- `$SB/envs/components-new` = exact `uv pip freeze` of `envs/new` (reflex 0.12.1a1, radix 0.12.1a1, sonner 0.10.2a1,
  dataeditor 0.10.3a1, plotly-comp 0.11.1a1) + `plotly==6.3.0` + `pandas<3`.
- `$SB/envs/components-prev` = exact freeze of `envs/prev` (reflex 0.12.0 + all 0.12.0-era siblings) + the same plotly/pandas.
  Rebuild: `cd $SB && uv --no-config venv --python 3.12 envs/components-X && uv --no-config pip install --python envs/components-X/bin/python --prerelease=allow -r freeze-X.txt plotly==6.3.0 'pandas<3'`
  (freeze files in `apps/`).
- Node: `export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH`. Driver: `$SB/envs/driver/bin/python` (Playwright bundled Chromium).

## 1. #8233 — dialog.close / alert_dialog.action form submission

App: `apps/dlgapp/` (38 cases, one dialog per scenario; every submit appends `submit:<scenario>:name=...` to a
state log). Driver: `drivers/drive_dlg.py <url> <label> <no-preference|reduce> <out.json> [case,...]`;
table: `drivers/table_dlg.py out`.

Rerun (each version in its own copy of the app):
```
cp -r apps/dlgapp $SB/apps/components/dlg-new   # and dlg-prev
$SB/bin/srv_start.sh $SB/envs/components-new $SB/apps/components/dlg-new log http://localhost:3300/ -- run --frontend-port 3300 --backend-port 8300
$SB/envs/driver/bin/python drivers/drive_dlg.py http://localhost:3300/ new no-preference out/dlg-new-dev-no-preference.json
$SB/envs/driver/bin/python drivers/drive_dlg.py http://localhost:3300/ new reduce out/dlg-new-dev-reduce.json
# prod: REFLEX_API_URL=http://localhost:3301 ... run --env prod --frontend-port 3301 --backend-port 3301
```
Results ("SUBMIT" = on_submit ran; open/closed = dialog state 1.2 s after the action):

| case | prev dev no-preference | new dev no-preference | prev dev reduce | new dev reduce | new prod no-preference | new prod reduce |
|---|---|---|---|---|---|---|
| A-click-submit | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| A-click-cancel | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| A-enter | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| B-click-untyped-save | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| B-enter | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open |
| C-click-save | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| C-click-cancel | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| C-enter | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| D-click-save-empty-required **CHANGED** | -/closed | -/open (validation msg) | -/closed | -/open (validation msg) | -/open (validation msg) | -/open (validation msg) |
| D-click-save-filled | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| E-click-untyped-empty-required | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| E-click-untyped-filled | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| F-alert-untyped-action | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| F-alert-enter | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open |
| F-alert-cancel | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| G-alert-typed-action | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| G-alert-enter | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| H-el-button-untyped | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| H2-el-button-typed | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| I-onclick+typed | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| I2-onclick+untyped **CHANGED** | SUBMIT/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| J-icon-svg-click | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| K-input-submit | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| L-reset_on_submit | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| M-controlled | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| N-form-attr-typed | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| N2-form-attr-untyped | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| O-submitter-value | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| P-submit-outside-close | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open |
| P-untyped-close-in-form | -/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| Q-untyped-nested-in-hstack **CHANGED** | SUBMIT/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| Q2-untyped-save-with-onclick **CHANGED** | SUBMIT/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| Q2-enter **CHANGED** | SUBMIT/closed | -/closed | -/closed | -/closed | -/closed | -/closed |
| S-memo-btn-untyped | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open |
| S2-memo-btn-typed | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open | SUBMIT/open |
| R1-dialog-in-memo | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| R2-dialog-in-foreach | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |
| R3-component-state | SUBMIT/closed | SUBMIT/closed | -/closed | SUBMIT/closed | SUBMIT/closed | SUBMIT/closed |

Key observations:
- **The changelog overstates the break, and misses where it actually is.** On 0.12.0 an untyped button that is the
  *direct* child of `rx.dialog.close` / `rx.alert_dialog.action` already never submitted: Radix `Close asChild`
  merges `type="button"` onto it (DOM probe `drivers/probe_types.py`: `save-B` → `type="button"`). Cases B/E/F/H
  are unchanged.
- **Real regression (default motion, dev and prod):** an untyped submit button that is NOT the direct child of the
  close control used to submit and now silently does not:
  - **Q2/I2**: `rx.dialog.close(rx.button("Save", on_click=...))` inside `rx.form(on_submit=...)` —
    `RadixThemesTriggerComponent.create` wraps any child that has `on_click` in an `rx.flex`, so the button keeps
    its default `type=submit`. 0.12.0: on_click runs **and** on_submit runs, dialog closes. 0.12.1a1: on_click runs,
    on_submit never runs, dialog closes. No console/server warning.
  - **Q2-enter**: pressing Enter in the text field of that form (implicit submission clicks the default button): 0.12.0
    saved; 0.12.1a1 closes the dialog and discards the input.
  - **Q**: `rx.dialog.close(rx.hstack(rx.button("Save")))` — same change.
- Fixes confirmed: reduced motion now submits every typed case (0.12.0 dropped all of them with
  `Form submission canceled because the form is not connected` console warnings); required-field validation keeps
  the dialog open with "Please fill out this field." (0.12.0 closed it, nothing saved, no message); dialog in
  `rx.memo`, in `rx.foreach`, in `rx.ComponentState`, form attr (`form="outer-N"`), `input type=submit`, icon
  click on an `icon_button`, `reset_on_submit` all OK in dev and prod; console clean.
- Ordering change (benign/improvement): controlled dialog (M) now logs `submit` before `open_change:False`
  (0.12.0: `open_change:False` then `submit`).
- Pre-existing (both versions): an `@rx.memo` button inside `rx.dialog.close` (S/S2) submits but never closes the
  dialog (the memo wrapper does not receive the Slot's onClick). Not a regression.

## 2. #8175 — one shared RadixThemesColorModeProvider

App: `apps/cmapp/` (pages `/`, `/memo` with `@rx.memo` card + `rx.foreach` cards + nested `rx.theme(appearance=...)`,
`/big` with `CM_CARDS`×4 radix components bound to state; `App(theme=rx.theme(accent_color="grass"), style={rx.button: ...})`).
Driver `drivers/drive_cm.py <base> <label> <out.json> [shotdir]`: toggle via `rx.toggle_color_mode`, client-side nav,
`rx.color_mode.button`, reload, back; records html class, `color_mode_cond` text, the `.radix-themes` root class and
computed text color of probes on each page.

- dev 0.12.0 vs 0.12.1a1: all 9 steps **identical** (`out/cm-*-dev.summary`); prod 0.12.1a1 identical too. Console clean
  (only "Disconnect websocket on page navigation" on reload). One `data-is-root-theme` root per page.
- Compile time (`reflex compile`, interleaved ×4, `out/cm-compile-times.txt`): 500 radix comps prev 0.317–0.333 s /
  new 0.328–0.369 s; 2000 comps prev 0.512–0.515 s / new 0.505–0.511 s → no measurable change either way at app level.
- Context (both versions, not a regression): a nested `rx.theme(appearance="light"|"dark")` does not force its subtree's
  appearance — `Theme._render` always strips `appearance`; the nested root gets no light/dark class.

## 3. sonner — #8249 (same-id title) and #8279 (inline provider portals to `<body>`)

App: `apps/toastapp/` — `TOAST_INLINE=1` → `App(toaster=None)` + `rx.toast.provider(toast_options=...)` placed inside
`rx.box(id="themed-container", style={"--brand-bg": ...})`; `TOAST_RADIX=1` → toast style uses only Radix tokens
(`rx.color("accent", 3/11/7)`). Driver `drivers/drive_toast.py <base> <label> <out.json> <shotdir>`; comparison
`drivers/table_toast.py out prev-inline0 new-inline0 prev-inline1 new-inline1` (→ `out/toast-table.txt`).
Rerun: `TOAST_INLINE=1 TOAST_RADIX=1 $SB/bin/srv_start.sh $SB/envs/components-new <copy> log http://localhost:3304/ -- run --frontend-port 3304 --backend-port 8304`.

- #8249 fixed (dev, default toaster and inline): second show with the same id — frontend `rx.toast.error(title=, description=, id=)`,
  backend-returned toast, Var message, Var message + description, `rx.toast("msg", title="T", id=)` — 0.12.0 shows
  title `''` (or the message instead of the title); 0.12.1a1 keeps the title. `title=None` + Var message: 0.12.0 empty
  toast, 0.12.1a1 shows the message.
- `fallback_to_alert` with a Var message and `title=None` and no toaster: 0.12.0 throws
  `TypeError: Cannot read properties of null (reading 'replaceAll')` (console) and shows no alert; 0.12.1a1 alerts
  `var message 2`. Fixed.
- #8279 z-order fixed: inline provider, toast fired from inside an alert dialog — 0.12.0 toast is dimmed under the overlay
  (`shots/prev-inline1-alert.png`), 0.12.1a1 above it (`shots/new-inline1-alert.png`). Default app toaster: already in
  `<body>` and above the overlay on both.
- Context (both versions): while a modal dialog is open the toast is not hit-testable (Radix sets `pointer-events:none`
  on body; `elementFromPoint` at the toast's center is not the toast) — toast close/action buttons can't be clicked
  until the dialog closes.
- **New regression (inline provider):** portaling to `<body>` takes the toaster outside the `.radix-themes` root, so the
  Radix theme tokens that `rx.color("accent"|"gray", n)` compile to (`var(--accent-n)`, `var(--gray-n)`) are undefined
  for toasts. With `toast_options=rx.toast.options(style={"background": rx.color("accent", 3), "color": rx.color("accent", 11)})`:
  0.12.0 bg `rgb(230, 244, 254)` / text `rgb(13, 116, 206)` (dark: `rgb(13, 40, 71)` / `rgb(112, 184, 255)`);
  0.12.1a1 bg `rgba(0, 0, 0, 0)` (transparent) / text inherited black (white in dark).
  Screenshots `shots/{prev,new}-radix-{light,dark}-mode.png`. The changelog only mentions "CSS variables defined only on a
  parent container"; it does not say that the theme's own accent/gray tokens are lost. A custom var on a parent
  container is lost as announced (`--brand-bg`: 0.12.0 `rgb(255, 200, 0)`, 0.12.1a1 falls back).

## 4. dataeditor — #8040 (per-column vertical borders) and #8059 (dropdown 0/false); edit round trip

App: `apps/gridapp/` (`VB=1` adds six 4-column editors with `theme={"border_color": "#ff0000", "horizontal_border_color": "#ffffff"}`;
`VB=0` for 0.12.0, whose `vertical_border` is `Var[bool]`). Driver `drivers/drive_grid.py <base> <label> <out.json> <shotdir> [novb]`
samples the canvas at the first body row, ±2 px around x = 0/100/200/300/400 (column boundaries), for red pixels.
Rerun: `VB=1 $SB/bin/srv_start.sh $SB/envs/components-new <copy> log http://localhost:3305/ -- run --frontend-port 3305 --backend-port 8305`.

- Vertical borders (dev and prod, 0.12.1a1), `[x=100, 200, 300]` = left border of columns 1..3:
  `True` → T,T,T; `False` → F,F,F; `{1: False, 3: False}` → F,T,F; `S.borders={0: True, 1: False}` → F,T,T and after the
  state flips to `{1: True, 2: False}` → T,F,T; `rx.Var(_js_expr="Boolean")` → T,T,T (col 0 hidden, not drawable);
  `{2: S.flag}` → T,F,T and → T,T,T after `flag=True`. All as documented, reactive, no console errors.
  (prod also shows a red pixel at x=400, the trailing edge, whenever any border is on; dev does not — layout detail.)
- #8059 fixed: copying dropdown cells (`execCommand('copy')` → clipboard) for values `0, False, None, "a", 1, True`:
  0.12.0 `"", "", "", "a", "1", "true"`; 0.12.1a1 `"0", "false", "", "a", "1", "true"` (dev and prod).
  Screenshots `shots/{prev,new}-dev-dd.png`.
- Edit round trip: double-click/type/Enter on int and str cells fires `on_cell_edited` and updates state on both versions
  (`drivers/probe_edit4.py`: `1,0=42:int`, `2,1='TXT':str`). The sequence click → Enter → Cmd+A → type → Enter on the
  number cell first (`drivers/probe_edit.py`) leaves the next edits uncommitted on BOTH versions (0.12.0 2/3 runs,
  0.12.1a1 5/5) — a probe/Glide quirk, not a regression. Editing a dropdown cell by typing + Enter in the overlay did not
  commit on either version (not pursued).

## 5. plotly — #8253

`/plotly` in gridapp: `S.fig: go.Figure | None = None`, `rx.plotly(data=S.fig)` and `rx.cond(S.fig, rx.plotly(data=S.fig), ...)`.
- 0.12.0 logs `Warning: Passing None to a Var that is not explicitly marked as Optional (| None) is deprecated. Passed ...fig_rx_state_ of type plotly.graph_objs._figure.Figure | None ...`
  twice per compile (`out/plotly-prev-warning.txt`); 0.12.1a1 dev and prod: 0. Fixed.
- None → figure → updated figure → None → figure renders identically on both (`[plots, cond-plots, nofig, bars]`:
  `[1,0,T,0] → [1,1,F,2] → [1,1,F,2] → [1,0,T,0] → [1,1,F,2]`); no console errors.

## 6. Re-verification

- **CMP-31** (prod badge swallowing `#portal`): still fixed. 0.12.1a1 prod (`--env prod`, single port 3306), default badge
  in the DOM ("Built with Reflex" ×2 in SSR HTML), `#portal` present, the sonner `section[aria-label="Notifications alt+T"]`
  present under `<body>`, one radix root; clicking the two-image cell opens Glide's overlay with `1 of 2` and 4 `<img>`
  (`shots/new-prod-img-overlay.png`). No positive-control venv (0.9.12a1) was built for this pass.
- **CMP-11** (moment locale leak): still fixed. `/moment` dev and prod 0.12.1a1 (and dev 0.12.0): `#plain`, `#plain2`,
  `#english` = `Thursday 14 March 2024`, `#french` = `jeudi 14 mars 2024`, `from_now` English; explicit `locale="en"`
  builds in prod. No positive-control venv.

## Cleanup
All servers stopped (`srv_stop.sh`); `.web/` and `node_modules/` of dlg-*, cm-*, toast-*, grid-* deleted after the run.

## Issues (minimal repros)

### C-1 `rx.dialog.close(rx.button("Save", on_click=...))` inside a form no longer submits (#8233) — regression
```python
class S(rx.State):
    log: list[str] = []
    @rx.event
    def record(self, form_data: dict): self.log.append(str(form_data))
    @rx.event
    def note(self): self.log.append("clicked")

rx.dialog.root(rx.dialog.trigger(rx.button("open")), rx.dialog.content(rx.dialog.title("Edit"),
    rx.form(rx.input(name="name"),
            rx.dialog.close(rx.button("Save", on_click=S.note)),   # no type=
            on_submit=S.record, reset_on_submit=False)))
```
Type a name, click Save (or press Enter in the input). 0.12.0 (default motion): `clicked` + `{'name': ...}`, dialog closes.
0.12.1a1 (dev and prod, any motion): only `clicked`, dialog closes, the input is discarded, nothing in console or server log.
Mechanism: `RadixThemesTriggerComponent.create` wraps a child with `on_click` in `rx.flex`, so the Radix `Close asChild`
`type="button"` lands on the flex and the button keeps its default `type=submit`; the new `submitFormBeforeClose`
then `preventDefault()`s the native submission of an untyped submitter. Same for an untyped button nested in a layout
inside the close (`rx.dialog.close(rx.hstack(rx.button("Save")))`) and for `rx.alert_dialog.action`.
Driver: `drive_dlg.py http://localhost:3300/ new no-preference out.json Q2-untyped-save-with-onclick,Q2-enter,Q-untyped-nested-in-hstack,I2-onclick+untyped`.
The changelog's description ("Buttons inside rx.dialog.close ... now require type=submit") is inaccurate in the other
direction: a direct-child untyped button never submitted on 0.12.0 either.

### C-2 Inline `rx.toast.provider` loses Radix theme tokens after #8279 — regression
`App(toaster=None)` + a page containing `rx.toast.provider(toast_options=rx.toast.options(style={"background": rx.color("accent", 3), "color": rx.color("accent", 11)}))`;
fire `rx.toast("plain message")`. 0.12.0: toast bg `rgb(230, 244, 254)`, text `rgb(13, 116, 206)`; 0.12.1a1: bg transparent
`rgba(0, 0, 0, 0)`, text inherited (black / white in dark). `apps/toastapp` with `TOAST_INLINE=1 TOAST_RADIX=1`,
`drive_toast.py`, `shots/{prev,new}-radix-{light,dark}-mode.png`. The portal target is `<body>`, outside the
`.radix-themes` root that defines `--accent-*`/`--gray-*` (and `--default-font-family`, radius tokens).

## VERIFICATION (independent adversarial re-run of C-1 and C-2)

I wrote my own app from the claim text before reading the reporter's app. Files: `verify/app/` (`vc/vc.py` + `rxconfig.py`),
`verify/drivers/drive_dialog.py` and `verify/drivers/drive_toast.py`, raw results in `verify/out/*.json`. Venvs:
`$SB/envs/new` (reflex 0.12.1a1, radix 0.12.1a1, sonner 0.10.2a1) and `$SB/envs/prev` (0.12.0, radix 0.12.0,
sonner 0.10.1). Playwright bundled Chromium. Ports 3800/8800 (dev), 3801 (prod).

Rerun (each version gets its own copy of `verify/app`; `EXPECT_VENV` guards the venv in `vc.py`):
```
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH EXPECT_VENV=new   # or prev
$SB/bin/srv_start.sh $SB/envs/new <copy> log http://localhost:3800/ -- run --frontend-port 3800 --backend-port 8800
$SB/envs/driver/bin/python verify/drivers/drive_dialog.py http://localhost:3800/ new-dev            # all cases, both motions
$SB/envs/driver/bin/python verify/drivers/drive_dialog.py http://localhost:3801/ new-prod ABEGCDI no-preference
# prod: REFLEX_API_URL=http://localhost:3801 ... run --env prod --frontend-port 3801 --backend-port 3801
# toast: QA_TOASTER=inline|app|default QA_ACCENT=|grass, then drive_toast.py http://localhost:3800 <label>
```

### C-1 (#8233): results
Each case is a dialog with `rx.form(hidden case, rx.input(name="name"), <close>, on_submit=S.record)`. "note" = the
button's on_click ran, "record" = on_submit ran. After the action every dialog was closed unless the table says "open".
`type` is the Save button's DOM `type` attribute and the element that received Radix's `type="button"`.

| case | markup inside the form | Save DOM | prev dev anim | new dev anim | prev prod anim | new prod anim | prev reduce | new reduce |
|---|---|---|---|---|---|---|---|---|
| A | `dialog.close(rx.button("Save", on_click=note))` | no attr, wrapper `DIV.rt-Flex[type=button]` | note+record | **note only** | note+record | **note only** | note | note |
| A↵ | same, Enter in input | | note+record | **note only** | note+record | **note only** | note | note |
| B | `dialog.close(rx.hstack(rx.button("Save")))` | no attr, `DIV.rx-Stack[type=button]` | record | **nothing** | record | **nothing** | nothing | nothing |
| C | `dialog.close(rx.button("Save"))` | `type=button` (from Radix Slot) | nothing | nothing | nothing | nothing | nothing | nothing |
| C↵ | same, Enter in input | | record, dialog open | same | same | same | same | same |
| D | `dialog.close(rx.button("Save", type="submit", on_click=note))` | `type=submit` | note+record | note+record | note+record | note+record | note | **note+record** |
| E | `alert_dialog.action(rx.button("Save", on_click=note))` | wrapper Flex | note+record | **note only** | note+record | **note only** | note | note |
| F | `alert_dialog.action(rx.button("Save"))` | `type=button` | nothing | nothing | – | – | nothing | nothing |
| G | `dialog.close(rx.el.button("Save", on_click=note))` | wrapper Flex | note+record | **note only** | note+record | **note only** | note | note |
| H | `dialog.close(rx.el.button("Save"))` | `type=button` | nothing | nothing | – | – | nothing | nothing |
| I | `dialog.close(rx.button("Save", type="submit"))` | `type=submit` | record | record | record | record | nothing | **record** |
| J | `alert_dialog.action(rx.button("Save", type="submit", on_click=note))` | `type=submit` | note+record | note+record | – | – | note | **note+record** |
| K | `dialog.close(rx.button(S.label))` (memoized, state text) | `type=button` | nothing | – | – | – | – | – |
| L | `dialog.close(rx.button("Save", disabled=S.busy))` (memoized) | `type=button` | nothing | – | – | – | – | – |

The Enter rows (↵) match the click rows for every case except C, F and H. In those cases the form has a single text
field and no submit button, so implicit submission submits without a click. On both versions the form submits and the
dialog stays open. New-version console: empty. Prev console: `Form submission canceled because the form is not connected` (reduce).

Findings:
- **Confirmed:** with the default motion setting, any **untyped** button that is not the direct Slot child of the close
  control submitted on 0.12.0 and silently does not on 0.12.1a1. This holds in dev and prod, for click and Enter, for
  `rx.dialog.close`, `rx.alert_dialog.action`, `rx.button` and `rx.el.button`. It covers both a child that has
  `on_click` (auto-wrapped in Flex) and one the user nests in a layout. The dialog closes, the input is lost, and
  nothing is logged in the console or on the server.
- **Confirmed:** a direct untyped child with no `on_click` (C, F, H), including memoized buttons (K, L), never
  submitted on 0.12.0. Radix `Close asChild` merges `type="button"` onto it. So the changelog line "Buttons inside … now
  require `type="submit"`" describes the wrong population: the buttons that change are exactly the
  wrapped or `on_click` ones.
- **Reclassification:** this is not an accidental regression. The code does it on purpose
  (`reflex_components_radix/themes/base.py:175-178` in the 0.12.1a1 wheel; `.web/app/routes/<page>.jsx` lines 16-19 of the
  compiled `submitFormBeforeClose`: `if (submitter.getAttribute("type")?.toLowerCase() !== "submit") { event.nativeEvent.preventDefault(); return; }`).
  The PR body says so ("Buttons without an explicit `type` inside these two wrappers now close the dialog without
  submitting the form"). The PR's own test fixture relies on it (`getattr(namespace, close_component)(rx.box(rx.button("Cancel")))`
  with the comment "A wrapper keeps Radix from adding type="button" to Cancel"). The reporter has the cause right:
  `base.py:161-164` (`RadixThemesTriggerComponent.create` wraps an `on_click` child in `Flex`) explains why the button
  stays an implicit submitter, and the intentional branch then cancels it. What is wrong is the release communication,
  not the code path: a documented breaking change in a patch train, whose changelog misdescribes who is affected, and
  which fails silently with data loss.
- **Narrowing:** on 0.12.0 with `prefers-reduced-motion: reduce`, cases A, B, E and G (and even typed D, I, J) already lost
  the submission (#4221), so the behavior change only reaches users with animations enabled, which is the default. The
  docs' form-in-dialog example has used `type="submit"` since 0.12.0, so users who copied the docs are unaffected. In
  reflex-examples, `data_visualisation` puts `dialog.close(rx.button(..., on_click=...))` outside the form, so the
  change does not apply. `form-designer` uses a direct untyped `dialog.close(rx.button("Done"))`, which is unaffected.

### C-2 (#8279): results
`/toast` page with `rx.toast("plain message")` and a per-call `rx.toast("percall message", style=STYLE)`, where
`STYLE = {"background": rx.color("accent", 3), "color": rx.color("accent", 11)}`. A `#probe` box has background
`rx.color("accent", 3)`. Each cell is the toast's computed background, followed by whether it sits inside `.radix-themes`.

| toaster config | version | light plain | dark plain | per-call style | probe (expected) |
|---|---|---|---|---|---|
| `App(toaster=None)` + inline `rx.toast.provider(toast_options=options(style=STYLE))` | prev | rgb(230,244,254), in root | rgb(13,40,71), in root | same as plain | 230,244,254 / 13,40,71 |
| same | **new** | **rgba(0,0,0,0)**, under BODY | **rgba(0,0,0,0)** | **transparent** | same |
| same + `theme=rx.theme(accent_color="grass")` | prev | rgb(233,246,233) (grass), in root | rgb(27,42,30) | grass | grass |
| same | **new** | **transparent** | **transparent** | **transparent** | grass |
| `App(toaster=rx.toast.provider(toast_options=options(style=STYLE)))` (app-level, styled) | prev | **transparent**, under BODY | transparent | transparent | – |
| same | new | transparent | transparent | transparent | – |
| default `App()` toaster, per-call `style=STYLE` | prev | plain: sonner white/black; per-call **transparent** | | | – |
| same | new | identical to prev | | | – |

- **Confirmed** for inline providers, in light and dark mode, with the default and a custom `accent_color`. The
  `rx.theme` accent tokens are lost as well (grass → transparent).
- **Not a regression for the app-level toaster:** the default app toaster, and a styled provider passed as
  `App(toaster=...)`, already rendered as a direct child of `<body>`, outside `.radix-themes`, on 0.12.0. `rx.color`
  styling there was already transparent on both versions (pre-existing). So the regression only reaches apps that set
  `toaster=None` and put a provider inside the page, and then style toasts with Radix tokens.
- Root cause: `reflex_components_sonner/toast.py:179-185` (`ReflexBodyPortal` → `createPortal(..., document.body)`)
  together with `Toaster._render` at `toast.py:239-250`. Radix Themes defines `--accent-*`, `--gray-*`, radius and font
  tokens on the `.radix-themes` element, not on `:root`, so a portal to `<body>` drops them.
- How common: the toast docs style examples use literal colors (`"green"`, `"white"`). No `rx.toast.provider` appears in
  reflex-examples. Inline providers are a minority setup (the docs say to place the provider at the root), and a user
  who styled the default app toaster with `rx.color` already had the bug. The changelog announces the general effect
  ("CSS variables defined only on a parent container no longer reach the toasts") but does not name the theme tokens.
  → **low**.
