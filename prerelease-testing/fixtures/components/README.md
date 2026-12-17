# components: dialog submit matrix, toast theme tokens, data_editor / plotly / moment, color mode

From the 0.12.1 pass (`components` cluster and its 0.12.1a2 re-verification, `reverify-a2/components/` at `82adb1b12`;
the a2 copies supersede the a1 `components/` ones). Real apps in dev and prod, driven by Chromium.

Re-verifies (see `../REGISTRY.md`): **1210/F-004** (re-verify row 29), **1210/F-006**, **CMP-31** (row 14),
**CMP-11** (row 15), and smoke checks of #8233 (typed submit, reduced motion), #8175 (color mode), #8249 / #8279
(sonner), #8040 / #8059 (data_editor) and #8253 (plotly).

## Files

| file | what |
|---|---|
| `run.sh <scenario> [venv] [label]` | copies the area to `$W` (default `$SB/apps/components`), starts one app with `$SB/envs/<venv>` (default `new`), drives it, compares with `expected/` where a baseline exists, stops the server by process group. Scenarios below |
| `build_grid_venv.sh [base] [new]` | `$SB/envs/<new>` (default `comp-grid`): the exact package set of `<base>` (default `new`) plus `plotly==6.3.0` and `pandas<3`, which gridapp needs |
| `apps/dlgapp` + `drivers/drive_dlg2.py`, `table_dlg2.py`, `cmp_dlg.py` | the 58-case dialog matrix: forms inside `rx.dialog.close` / `rx.alert_dialog.action` with untyped, `type="submit"` and `type="button"` buttons, nested in stacks, with `on_click`, `rx.el.button`, memo / foreach / ComponentState dialogs, required inputs (T1-T4), click and Enter. Each submit logs `submit:<case>:name=...`, each `on_click` `click:<case>`. Before each case the driver resets `globalThis.__reflexWarnedUntypedSubmit`, so a DeprecationWarning is attributed to its case; `--once` keeps the flag and does 4 untyped submits per load over 2 loads |
| `apps/vcapp` + `drivers/drive_dialog.py`, `drive_toast2.py` | the original verifier app: dialog cases A-L, and `/toast` with an inline `rx.toast.provider` (`QA_TOASTER=inline`, `QA_ACCENT=grass`) whose toast background must equal an `rx.color("accent", 3)` probe; `drive_toast2.py` also records the `reflex-toast-portal` element and the nearest theme's attributes, in light and dark |
| `apps/toastapp` + `drivers/drive_toast_cmp.py`, `table_toast.py` | the reporter app (`TOAST_INLINE=1 TOAST_RADIX=1`): 25 steps of same-id updates, Var messages, `title=None`, `fallback_to_alert`, toasts over dialogs and alert dialogs, colors in light and dark |
| `apps/gridapp` + `drivers/drive_grid.py`, `probe_edit4.py`, `cmp_grid.py` | `rx.data_editor` vertical borders (`VB=1`) before and after a state flip, dropdown-cell copy values, a number edit then a text edit, the two-image cell overlay in `#portal` (CMP-31), plotly figure None / set / clear, moment locales (CMP-11) |
| `apps/cmapp` + `drivers/drive_cm.py` | color mode toggled across `/`, `/memo`, `/big` (125 cards), reload and back: 9 steps, html class, root-theme count, probe colors |
| `expected/dlg-table-0.12.1a2.md` | the recorded matrix: prev (0.12.0) dev, a1 dev, a2 dev and prod, both motion settings. `cmp_dlg.py` compares a run with one of its columns |
| `expected/grid-0.12.1a2-{dev,prod}.json` | the recorded gridapp results (console dropped). `cmp_grid.py` compares key by key, ignoring `moment.fromnow` |

Every app asserts `"/envs/<EXPECT_VENV>/"` in `reflex.__file__` (`run.sh` sets `EXPECT_VENV` to the venv name; unset, any
venv). Drivers run under `python -I` from the copy in `$W/drivers`; `drive_dialog.py` and `drive_toast2.py` write
`$W/out/` next to it.

## Run

From a neutral directory, one scenario at a time (ports: dev 3800/8800, prod single port 3801; `FP`/`BP`/`PP` override):

```bash
export SB=<scratch>
F=<repo>/prerelease-testing/fixtures/components
bash $F/run.sh dialog new          # dev + prod, both motions, + --once; ~15 min
bash $F/run.sh dialog-vc new
bash $F/run.sh toast new
bash $F/build_grid_venv.sh new comp-grid && bash $F/run.sh grid comp-grid
bash $F/run.sh cm new
```

Outputs: `$W/out/` (`dlg-<label>-<mode>-<motion>.json`, `dlg-table-<label>.md`, `toast-*.json`, `grid-*.json`,
`cm-*.json`), `$W/logs/` (server and driver logs), `$W/shots/`. Delete `$W/run/*/.web` afterwards.

**Positive controls.** A `ctrl-0.12.1a1` venv from `bootstrap_envs.sh` resolves today's leaf packages, which carry the
fixes. Pin the leaves of the alpha that broke:
`uv --no-config pip install --python $SB/envs/ctrl-0.12.1a1/bin/python 'reflex==0.12.1a1' 'reflex-components-radix==0.12.1a1' 'reflex-components-sonner==0.10.2a1'`.
Then `run.sh dialog ctrl-0.12.1a1` must show the 13 regression cases as `-/closed` (`cmp_dlg.py` prints 45/58 against
the a2 columns), and `run.sh toast ctrl-0.12.1a1` a transparent toast background.

## Expected on reflex 0.12.1

Recorded on **0.12.1a2** (reflex-components-radix 0.12.1a2, and reflex-components-sonner 0.10.2a2 for the toast rows),
not re-run on the 0.12.1 final, which ships the same component code (radix 0.12.1, sonner 0.10.2).

- **1210/F-004** (`dialog`): every `cmp_dlg.py` line reads `58/58 same` against the a2 column of the same mode and
  motion, `other console: []`. The 13 cases that broke on a1 (I2, I2-enter, Q, Q-enter, Q2, Q2-enter, T2-cancel-filled,
  T4-filled, V, V-enter, V2, V2-enter, W) submit and close, `on_click` before `on_submit`, payload as on 0.12.0. In dev
  each of them logs one `console.warn` (`W1`), exactly:
  `DeprecationWarning: A button without a type inside rx.dialog.close or rx.alert_dialog.action submitted its form. This has been deprecated in version 0.12.1: in 0.13.0 the button must have type="submit" to submit its form. Set type="button" on a button that should only close the dialog.`
  No other case warns. `--once`: dev `[[1, 0, 0, 0], [1, 0, 0, 0]]`, prod `[[0, 0, 0, 0], [0, 0, 0, 0]]`, 8/8 submitted.
  `type="submit"` with an empty required input stays open with "Please fill out this field." (the intended #8233
  change; 0.12.0 closed and dropped the input). Reduced motion matches default motion; 0.12.0 with reduce lost every
  typed submit and logged "Form submission canceled because the form is not connected". Server logs: no errors.
- **dialog-vc**: A, B, E and G submit (`note+record` or `record`) and close; C, F and H (a direct untyped child) do not
  submit, as on 0.12.0; D, I and J (typed) submit in both motions.
- **1210/F-006** (`toast`, sonner 0.10.2a2): the toast background equals the probe in every run: default accent light
  `rgb(230, 244, 254)`, dark `rgb(13, 40, 71)`; grass light `rgb(233, 246, 233)`, dark `rgb(27, 42, 30)`. The section's
  parent is a `reflex-toast-portal` element with `class="radix-themes light|dark"` and `data-accent-color` `blue` / `grass`
  (the vcapp theme's accent), one `<template>` anchor, console empty. toastapp: light `rgb(230, 244, 254)` and dark
  `rgb(13, 40, 71)` as on 0.12.0, all 25 steps as on a1, alerts `['var message 2', 'FT']`, no `replaceAll` TypeError.
  The positive control (sonner 0.10.2a1) gives `rgba(0, 0, 0, 0)`, no portal element, section parent `BODY`.
- **grid**: `cmp_grid.py` 11/11 against `grid-0.12.1a2-<mode>.json`: dev and prod `dd_copy ['0', 'false', '', 'a', '1', 'true']`,
  image overlay `{imgs: 4, text: "1 of 2"}` in `#portal` (CMP-31; prod has the "Built with Reflex" badge, dev not),
  plotly `[1,0,T,0] → [1,1,F,2] → [1,1,F,2] → [1,0,T,0] → [1,1,F,2]`, moment `Thursday 14 March 2024` ×3 and
  `jeudi 14 mars 2024` (CMP-11). edit4: `1,0=42:int ; 2,1='TXT':str`. 0 "Passing None" warnings in the server logs.
- **cm**: 9 steps, one `[data-is-root-theme]` per page, no console errors (identical to a1; no baseline file).

## Known-benign quirks

- The vertical-border sample differs between dev and prod: prod has a trailing red pixel at x=400 (the last element of
  each `vb` list is `true` in prod, `false` in dev), the same on a1 and a2. Compare each mode with its own baseline.
- `moment.fromnow` reads "3 years ago" (relative to 14 March 2024) and drifts with the date; `cmp_grid.py` ignores it.
- Pre-existing, unchanged since 0.12.0: S and S2 (`@rx.memo` button inside close) submit but stay open; O's submitter
  `name=action value=approve` is missing from `form_data`; U-enter submits by implicit submission and stays open; M
  (controlled dialog) logs `open_change:True, submit, open_change:False` where 0.12.0 had the submit last.
- Dev console noise the comparers drop: React Router "Hey developer", React DevTools, `[vite]` lines; Canvas2D
  `willReadFrequently` warnings from the border sampling.
