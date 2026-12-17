# components: re-verifying FINDING-004 and FINDING-006 on reflex 0.12.1a2, plus a smoke pass (2026-12-17)

Phase 7 re-verification. Everything here was tested from PyPI. Ports: frontend 4100 (dev) and 4101 (prod, single port), backend 9100.
The working copy is at `$SB/rv/components/`. Apps were copied out of the checkout and run under `$SB/rv/components/run/<app>-<venv>/`.

## Environment
| venv | contents | role |
|---|---|---|
| `$SB/envs/a2` (py3.13) | reflex / reflex-base 0.12.1a2, **radix 0.12.1a2**, core 0.12.1a1, **sonner 0.10.2a1**, dataeditor 0.10.3a1, plotly-comp 0.11.1a1, hosting-cli 0.2.10 | under test |
| `$SB/envs/rv-components-a2` (py3.12) | exact `uv pip freeze` of `a2` (`apps/freeze-a2.txt`) + `plotly==6.3.0` + `pandas<3` | gridapp (plotly) under a2 |
| `$SB/envs/new` | 0.12.1a1 train | positive control |
| `$SB/envs/prev` | 0.12.0 | baseline |
| `$SB/envs/rv-components-pipupg` | pip-seeded venv, upgrade test (deleted after use) | delivery check |

Build `rv-components-a2`:
```
cd $SB && uv --no-config pip freeze --python envs/a2/bin/python > freeze-a2.txt
uv --no-config venv --python 3.12 envs/rv-components-a2
uv --no-config pip install --python envs/rv-components-a2/bin/python --prerelease=allow -r freeze-a2.txt plotly==6.3.0 'pandas<3'
```
Every app guards its venv with `assert f"/envs/{os.environ.get('EXPECT_VENV','a2')}/" in rx.__file__`. Set `EXPECT_VENV` to the venv name.
Every shell starts with `export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH`. The driver is `$SB/envs/driver/bin/python` with Playwright's bundled Chromium.

## Package check (done before any browser run)
- **#8328 (FINDING-004) shipped.** `reflex_components_radix/themes/base.py` in `a2` contains the new `submitFormBeforeClose`: it uses `requestSubmit` for typed and untyped submitters, imports `isDevMode`, and sets the once-only flag `globalThis.__reflexWarnedUntypedSubmit`.
- **#8326 (FINDING-006) did not ship.** `git merge-base --is-ancestor b0788b5a1 v0.12.1a2` is true, and `git show v0.12.1a2:packages/reflex-components-sonner/src/reflex_components_sonner/toast.py` contains `reflex-toast-portal`. But PyPI has no sonner release after `0.10.2a1`: the PyPI JSON lists `['0.10.0', '0.10.0a1', '0.10.1', '0.10.1a1', '0.10.2a1']`, and the tags stop at `reflex-components-sonner-v0.10.2a1`. `grep -c reflex-toast-portal` on the installed `toast.py` gives 0 in `a2`.
  - Likely mechanism (inferred, not verified in the release tooling): #8326 edited a news fragment that the a1 materialization had already consumed on the train branch. At `v0.12.1a2`, `packages/reflex-components-sonner/news/` holds only `.gitkeep`, so the continued pre-release had nothing to release for sonner.
  - Meanwhile the hand-edited `v0.10.2a1` section of `packages/reflex-components-sonner/CHANGELOG.md` at the a2 tag already describes the theme-preserving behaviour, which the published `0.10.2a1` wheel does not have.

## 1. FINDING-004: dialog close and form submission (#8328)
App: `apps/dlgapp/`, the original 38-case matrix from `components/apps/dlgapp` plus 8 new scenarios (T1–T4, U, V, V2, W, listed below). Every submit appends `submit:<sc>:name=...` to a state log, and every `on_click` appends `click:<sc>`.
Driver: `drivers/drive_dlg2.py`, which extends `drive_dlg.py`. Before each case it resets `globalThis.__reflexWarnedUntypedSubmit`, so a DeprecationWarning can be attributed to the case that caused it. It records the console messages produced by the action, the submitter's DOM `type` and its wrapper, and the validation message when the dialog stays open. `--once` mode leaves the flag alone, runs 4 different untyped submissions per page load over 2 loads, and counts the warnings.
Table: `drivers/table_dlg2.py` (output in `out/dlg-table.md`).

New scenarios (all inside `rx.form(on_submit=S.record)` in a dialog):
- **T1**: `required` input; a direct untyped `C(rx.button("Cancel"))` plus a typed Save.
- **T2**: `required` input; an untyped `C(rx.button("Cancel", on_click=S.note))`, which gets wrapped in a Flex and stays an implicit submitter, plus a typed Save. This is the reviewer's case.
- **T3**: `required` input; `C(rx.hstack(rx.button("Cancel")))` plus a typed Save.
- **T4**: `required` input; only an untyped `C(rx.button("Save", on_click=...))`.
- **U**: `C(rx.button("Close", type="button", on_click=...))`.
- **V**: `rx.alert_dialog.action(rx.hstack(rx.button("Delete")))`.
- **V2**: `alert_dialog.action(rx.button("Delete", on_click=...))`.
- **W**: `C(rx.el.button("Save", on_click=...))`.

Rerun (one server at a time, each version in its own copy):
```
W=$SB/rv/components; cp -r apps/dlgapp $W/run/dlg-a2   # dlg-new, dlg-prev likewise
EXPECT_VENV=a2 $SB/bin/srv_start.sh $SB/envs/a2 $W/run/dlg-a2 $W/logs/dlg-a2-dev.log http://localhost:4100/ 420 -- run --frontend-port 4100 --backend-port 9100
for m in no-preference reduce; do $SB/envs/driver/bin/python drivers/drive_dlg2.py http://localhost:4100/ a2-dev $m out/dlg-a2-dev-$m.json; done
$SB/envs/driver/bin/python drivers/drive_dlg2.py http://localhost:4100/ a2-dev-once no-preference out/dlg-a2-dev-once.json --once
$SB/bin/srv_stop.sh <PGID>
# a1 control: EXPECT_VENV=new, $SB/envs/new, $W/run/dlg-new, label a1-dev.  Baseline: EXPECT_VENV=prev, $SB/envs/prev, label prev-dev
# prod: EXPECT_VENV=a2 REFLEX_API_URL=http://localhost:4101 $SB/bin/srv_start.sh $SB/envs/a2 $W/run/dlg-a2 $W/logs/dlg-a2-prod.log http://localhost:4101/ 600 -- run --env prod --frontend-port 4101 --backend-port 4101
#       then drive_dlg2.py http://localhost:4101/ a2-prod <motion> ... and --once
$SB/envs/driver/bin/python drivers/table_dlg2.py out/dlg-{prev,a1,a2}-dev-no-preference.json out/dlg-a2-prod-no-preference.json out/dlg-{prev,a1,a2}-dev-reduce.json out/dlg-a2-prod-reduce.json
```
I also reran the original verifier app (`apps/vcapp`, cases A–L, `drivers/drive_dialog.py http://localhost:4100/ a2-dev-vc`) on a2 dev in both motions. The output is `out/dialog-a2-dev-vc.json`.

### Results
The full matrix is in `out/dlg-table.md` (8 columns: prev / a1 / a2-dev / a2-prod × default motion / reduce). Cell legend: `SUBMIT` means `on_submit` ran; `open`/`closed` is the dialog state 1.2 s after the action; `+note` means `on_click` ran; `W1` means one DeprecationWarning fired.

- **Regression cases are fixed in dev and prod, in both motions, by click and by Enter.** These cases submitted on 0.12.0, did not submit on a1, and submit again on a2: I2, I2-enter, Q (hstack), Q-enter, Q2 (`on_click`), Q2-enter, T2-cancel-filled, T4-filled, V (alert + hstack), V-enter, V2 (alert + `on_click`), V2-enter and W (`rx.el.button` + `on_click`). In each the dialog closes, `on_click` runs before `on_submit` as on 0.12.0, and the payload is identical to 0.12.0.
  - Comparing a2 dev and a2 prod against prev dev in default motion, every case's state log is identical except M-controlled. There the order is now `open_change:True, submit, open_change:False`; 0.12.0 had `open_change:True, open_change:False, submit`. This order change was already noted as benign on a1.
- **The vcapp original repro** (a2 dev, both motions): A, B, E and G now give `note+record` (or `record`) and close, as on 0.12.0 with default motion. C, F and H (direct untyped child) do not submit, as on 0.12.0. D, I and J (typed) submit in both motions.
- **The reviewer's case passes.** The input is `required` and empty, and an untyped Cancel sits inside `rx.dialog.close`. Clicking Cancel closes the dialog, does not submit, and logs no warning:
  - T1, the direct child: closed on prev, a1 and a2.
  - T2, with `on_click`: `-/closed+note` on prev, a1 and a2, in dev and prod and in both motions.
  - T3, nested in an hstack: closed, no submit, everywhere.
  - T4, an untyped Save with an empty required field: closes without submitting, as on 0.12.0.
  - Enter in the empty required field of T2 clicks the default button (Cancel), so the dialog closes without submitting. prev, a1 and a2 are identical.
- **`type="submit"` on an invalid form keeps the dialog open.** D, T1-save and T2-save with an empty required field give `-/open` with the validation message "Please fill out this field." in a1 and a2, dev and prod, both motions. 0.12.0 closed the dialog and dropped the input: this is the intended #8233 improvement and is kept.
- **`type="button"` only closes.** U and C-cancel run `on_click` (U), do not submit, close the dialog and log no warning. U-enter submits by implicit submission and keeps the dialog open, which is identical on prev, a1 and a2, because the form has no submit button.
- **The warning fires only when a submission went through.** With the flag reset before each case, a2 dev shows `W1` on exactly the 13 untyped submissions that went through and `W0` everywhere else. That includes every typed submit, every invalid untyped close (T2-cancel-empty, T2-enter-empty, T3, T4-empty), every direct untyped close and U. The full text, checked exactly:
  `DeprecationWarning: A button without a type inside rx.dialog.close or rx.alert_dialog.action submitted its form. This has been deprecated in version 0.12.1: in 0.13.0 the button must have type="submit" to submit its form. Set type="button" on a button that should only close the dialog.`
  Its console level is `warning`.
- **The warning fires once per page load.** `--once` on dev gives 4 untyped submissions per load × 2 loads, with warnings at `[1,0,0,0]` and `[1,0,0,0]`, so 2 in total (`out/dlg-a2-dev-once.json`).
- **Prod is silent.** `--once` on prod gives 0 warnings over the same 8 submissions, and the full prod matrix logs 0 warnings in both motions. The minified prod handler in `.web/build/client/assets/_index-*.js` has the warning branch removed entirely (`r?t.nativeEvent.preventDefault():n.getAttribute('type')...`), and the bundle contains no "button without a type" string.
- **Reduced motion.** a2 matches a2 default-motion in every case. 0.12.0 with reduce lost every typed submission and logged `Form submission canceled because the form is not connected`; on a2 there is no such warning.
- **Console.** Apart from the deprecation warning, the console is empty on a2 dev and prod (only the benign React Router / DevTools / vite lines). The server logs have no errors.
- **Pre-existing, unchanged (context):** S and S2 (`@rx.memo` button inside close) submit but stay open; O's submitter `name=action value=approve` is not in `form_data`. Both behave the same on prev, a1 and a2.

## 2. FINDING-006: inline toast provider and theme tokens (#8326)
Apps:
- `apps/vcapp`: the original verifier, `QA_TOASTER=inline`, accent default and `QA_ACCENT=grass`.
- `apps/toastapp`: the original reporter app, `TOAST_INLINE=1 TOAST_RADIX=1`.

Drivers:
- `drivers/drive_toast2.py`, the verifier's `drive_toast.py` plus a probe for the `reflex-toast-portal` element, the section's ancestor chain and the nearest theme's attributes.
- `drivers/drive_toast_cmp.py`, the reporter's driver.

```
EXPECT_VENV=a2 QA_TOASTER=inline [QA_ACCENT=grass] $SB/bin/srv_start.sh $SB/envs/a2 $W/run/vc-a2 log http://localhost:4100/ -- run --frontend-port 4100 --backend-port 9100
$SB/envs/driver/bin/python drivers/drive_toast2.py http://localhost:4100 a2-dev-inline-indigo   # or a2-dev-inline-grass; a1 control: EXPECT_VENV=new, envs/new, label a1-dev-inline-indigo
EXPECT_VENV=a2 TOAST_INLINE=1 TOAST_RADIX=1 $SB/bin/srv_start.sh $SB/envs/a2 $W/run/toast-a2 log http://localhost:4100/ -- run --frontend-port 4100 --backend-port 9100
$SB/envs/driver/bin/python drivers/drive_toast_cmp.py http://localhost:4100 a2-inline1 out/toast-a2-inline1.json out/toastshots
$SB/envs/driver/bin/python drivers/table_toast.py out prevorig-radix a1orig-radix a2-inline1   # prev/a1 JSON copied from components/out/toast-{prev,new}-radix.json
```
Results (`out/toast-a2-dev-inline-*.json`, `out/toast-a1-dev-inline-indigo.json`, `out/toast-table-a2.txt`):

| run | probe `rx.color("accent",3)` | inline toast bg (plain / per-call) | `reflex-toast-portal` | section parent |
|---|---|---|---|---|
| a1 dev, light | rgb(230, 244, 254) | rgba(0, 0, 0, 0) / rgba(0, 0, 0, 0) | absent | BODY |
| a2 dev, light | rgb(230, 244, 254) | **rgba(0, 0, 0, 0) / rgba(0, 0, 0, 0)** | **absent** | BODY |
| a2 dev, dark | rgb(13, 40, 71) | **rgba(0, 0, 0, 0) / rgba(0, 0, 0, 0)**, text rgb(255, 255, 255) | absent | BODY |
| a2 dev, grass light / dark | rgb(233, 246, 233) / rgb(27, 42, 30) | **rgba(0, 0, 0, 0)** | absent | BODY |
| a2 toastapp inline1 (light / dark) | – | rgba(0, 0, 0, 0), text rgb(0, 0, 0) / rgb(255, 255, 255) | – | BODY |
| 0.12.0 toastapp inline1 (orig run) | – | rgb(230, 244, 254) / dark rgb(13, 40, 71) | – | `DIV#themed-container` |

The nearest theme is `{data-accent-color: blue|grass, data-gray-color: slate, data-radius: medium, data-scaling: 100%, class: "radix-themes css-0 light|dark"}`, but nothing mirrors it. There are no `<template>` anchors in the DOM (count 0), which confirms that the #8326 code is not running. a2 behaves byte for byte like a1, so FINDING-006 is **NOT FIXED** in the published packages. Because the fix never shipped in any alpha, I could not exercise the documented limit (panel background under nested appearance switches).
Screenshots: `shots/toast-a2-dev-inline-indigo-light.png`, `shots/toast-a2-dev-inline-grass-light.png`, `shots/toast-a2-inline1-light-mode.png`.

## 3. Smoke: CMP-31, CMP-11 and the other passing component checks on a2
- **#8249 sonner same-id title, Var message, `title=None` and `fallback_to_alert`** (toastapp inline1, a2 dev): all 25 steps match a1 exactly (`out/toast-table-a2.txt`). Alerts are `['var message 2', 'FT']`. There is no `replaceAll` TypeError (0.12.0 had one). The toast fired from an alert dialog renders under `BODY`, as on a1.
- **gridapp** (`EXPECT_VENV=rv-components-a2 VB=1`, `$SB/envs/rv-components-a2`, dev 4100/9100 and prod 4101; `drivers/drive_grid.py <base> a2-dev|a2-prod out/grid-a2-*.json out/gridshots`). Every key (`vb`, `vb_after_flip`, `dd_copy`, `dd_*`, `img_overlay`, `plotly`, `moment`, `badge`, `portal_present`) equals the a1 run (`components/out/grid-new-{dev,prod}.json`) in both dev and prod:
  - #8040 vertical borders, for example `vb-map [F,F,T,F,·]`, `vb-state` after the flip `[F,T,F,T,·]`. Prod again has the trailing red pixel at x=400, as on a1.
  - #8059 `dd_copy ['0','false','','a','1','true']`.
  - Edit round trip (`drivers/probe_edit4.py`): `1,0=42:int ; 2,1='TXT':str`.
  - #8253: plotly `[1,0,T,0]→[1,1,F,2]→[1,1,F,2]→[1,0,T,0]→[1,1,F,2]`, and 0 "Passing None to a Var" warnings in the dev and prod logs.
- **CMP-31** (prod, single port 4101): still fixed. The SSR HTML contains "Built with Reflex" twice, `#portal` is present, the sonner section sits under `BODY`, and there is exactly 1 `[data-is-root-theme]`. Clicking the two-image cell opens the overlay with `1 of 2` and 4 `<img>` (`shots/grid-a2-prod-img-overlay.png`).
- **CMP-11** (dev and prod): still fixed. `plain`, `plain2` and `english` are `Thursday 14 March 2024`, `french` is `jeudi 14 mars 2024`, and `fromnow` reads `3 years ago`.
- **#8175 color mode** (`apps/cmapp`, a2 dev, `drivers/drive_cm.py http://localhost:4100 a2 out/cm-a2-dev.json`): all 9 steps are identical to a1 (`components/out/cm-new-dev.json`), with 1 root theme per page and no console errors.
- Neither run has a positive-control venv for CMP-31 or CMP-11. As in the a1 pass, these are "still fixed" checks.

## 4. Delivery check: does upgrading from a1 pick up the radix fix?
`reflex 0.12.1a2` METADATA declares `reflex-base==0.12.1a2`, `reflex-components-core>=0.12.1a1`, `reflex-components-radix>=0.12.1a1` and `reflex-components-sonner>=0.10.2a1`.
```
cd $SB && uv --no-config venv --seed --python 3.12 envs/rv-components-pipupg; E=envs/rv-components-pipupg/bin
$E/pip install --pre 'reflex==0.12.1a1' 'reflex-components-radix==0.12.1a1'
$E/pip install -U --pre reflex       # -> reflex 0.12.1a2, base 0.12.1a2, radix STILL 0.12.1a1 (no reflexWarnedUntypedSubmit in base.py)
uv --no-config pip install --python $E/python --prerelease=allow -U reflex   # -> radix 0.12.1a2
```
A fresh `pip install --pre reflex==0.12.1a2` (or even `==0.12.1a1`) resolves radix to 0.12.1a2. The gap affects only an existing a1 environment upgraded with stock pip, whose default upgrade strategy is only-if-needed. This is alpha-to-alpha only. The final should still floor `reflex-components-radix` at a version that contains #8328 (`>=0.12.1`).

## Cleanup
- All servers were stopped with `srv_stop.sh` (PGIDs 84148, 88050, 92836, 98361, 5455, 7963, 9622, 10426, 11138, 13363, 14077). `lsof` on 4100, 4101 and 9100 shows nothing listening.
- `.web/` and `node_modules/` were deleted under `$SB/rv/components/run/`, and `envs/rv-components-pipupg` was removed. `envs/rv-components-a2` is kept for reruns.
