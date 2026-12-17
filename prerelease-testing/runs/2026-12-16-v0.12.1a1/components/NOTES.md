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
