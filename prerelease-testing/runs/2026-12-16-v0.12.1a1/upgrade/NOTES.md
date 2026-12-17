# upgrade — reflex-examples 0.12.0 -> 0.12.1a1 in place + cold (macOS pass, 2026-12-16)

Agent: cluster `upgrade` (item 8). Ports 3420-3439 / 8420-8439 (dev FP=3420 BP=8420; prod single port 3421).

## Setup
- `SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa`, `W=$SB/apps/upgrade`.
- reflex-examples cloned at `$SB/downloads/reflex-examples` = **ebe19ff00dfee36f9d67a9a584840c6745950b05** (HEAD of main on 2026-12-16; same commit the fixtures pin).
- Staged with the curated fixtures: `cd $SB && EXAMPLES="form-designer data_visualisation basic_crud reflexle upload local-component nba github-stats twitter" bash prerelease-testing/fixtures/upgrade/bin/stage.sh`.
- macOS adaptations applied to the STAGED copy only (copied into `scripts/` here, mirroring the staged layout: `scripts/up/bin`, `scripts/up/scripts`, `scripts/bin`):
  `up/bin/run_app.sh` (python `os.setsid()` instead of `setsid`), `up/bin/stop_app.sh` (`ps` instead of `/proc`),
  `bin/web_pkg.sh` (`ls -laT`; also snapshots `.web/bun.lock` and the `reflex.lock/` listing), `bin/env.sh` (node 22 first on PATH),
  `up/scripts/harness*.py`, `storage_probe.py`, `drive_examples_legacy.py` (bundled Chromium when `/opt/pw-browsers/chromium` is absent).
- Base venvs (user-like, no prerelease flag): `cd $SB && bash $W/up/bin/build_base_venvs.sh fd:form-designer dv:data_visualisation crud:basic_crud reflexle:reflexle upload:upload local-component:local-component nba:nba`
  -> every venv `reflex==0.12.0`, reflex-base/core/radix/markdown 0.12.0, sonner 0.10.1, dataeditor 0.10.2, plotly 0.11.0, hosting-cli 0.2.9,
  reflex-local-auth 0.5.0 (fd), reflex-global-hotkey 1.2.3 (reflexle), sqlalchemy 2.1.10 / sqlmodel 0.0.51 / pydantic 2.14.4 ([db] apps).
- Upgrade = `uv --no-config pip install --python <venv> --prerelease=allow -U 'reflex[...]==0.12.1a1'` (the `upgrade` helper in `up/bin/common.sh`).

## Results (filled in per app as runs complete)

Checks per run = pass/fail/anomaly from the drivers (`== <tag>:` lines); every run captures console (errors+warnings),
page errors, failed/4xx/5xx requests, `/_event` websocket frames and screenshots (`up/shots/<key>/<tag>.json`).

### 1. form-designer (reflex[db] + alembic migrations + reflex-local-auth 0.5.0; dialogs with forms, `rx.dialog.close(rx.button("Done"))` inside a form, toast)
Rerun: `cd $SB && FP=3420 BP=8420 bash $W/up/bin/seq_fd.sh` then `bash $W/up/bin/fd_newfull.sh` (full flow with the options dialog on the upgraded venv, fresh db + profile).
| run | result | notes |
|---|---|---|
| base 0.12.0 full / entry | 18/0/2, 14/0/1 | anomalies = known login no-auto-redirect (TP-05) + React DOM-nesting console errors in `entry` (known benign) |
| upgrade (uv -U) | reflex/base/core/radix/sonner/dataeditor/plotly -> 0.12.1a1 / 0.10.2a1 / 0.10.3a1 / 0.11.1a1; pip check clean | |
| up (in place) storage probe | `_auth_token` kept; driver's "no changing writes" FAIL is the probe's stale key list (`reflex:ws://…:token`, `expires_at` are framework keys; same on base) | not a finding |
| up / entry | 12/0/1, 14/0/1 — identical statuses and console signatures to base | |
| makemigrations after upgrade | `Info: No model changes detected; no revision was written.`, 2 version files | pass |
| prod (single port 3420) | `/edit/form/1` `/form/1` `/responses/1` 200, `/nope` 404, `/login` 307; up 12/0/1, entry 15/0/0 | |
| cold (rm -rf .web) | 12/0/1; package.json + .web file list identical to in-place | converges |
| new full / entry (fresh db, 0.12.1a1) | 18/0/2, 14/0/1 — `compare_runs.py` vs base: **no check-status differences**, same console signatures | options dialog "Done" (untyped button in `dialog.close` inside a form, #8233) still closes and the field saves with its options |
| toast look (`entry_required` screenshot) | identical position/style base vs new | sonner #8249/#8279 no visible change |
- package.json base -> up: only `vite 8.3.4 -> 8.3.8` (in-place upgrade DOES pick up #8317). `.web` gains `utils/helpers/message_size.js`, `utils/helpers/show_error.js` (new frontend files of this train). `reflex.lock/package.json == .web/package.json` in every phase.
- Server log: base `REFLEX_SECRET_KEY is not set; browser sessions reset…` -> new wording (#8216-ish); `Unrecognized session signing key. Backend instances may be using different REFLEX_SECRET_KEY values.` after every restart with a stale browser session — same code in 0.12.0 (base simply had no prior session); wording is misleading for a single dev server restart but pre-existing.

### 2. data_visualisation (plain SQLModel tables, `reflex db init` creates alembic; two dialogs each with a form + `dialog.close` buttons outside the form)
Rerun: `cd $SB && bash $W/up/bin/seq_db.sh data_visualisation dv` (driver `up/scripts/drive_dv.py`, new).
| run | result |
|---|---|
| base 0.12.0 | 10/3/1 |
| up persist / up | 5/0/0 (QA row from base present), 12/2/0 |
| prod / cold | 12/2/0, 12/2/0; package.json identical up->cold; base->up only vite 8.3.4->8.3.8 |
- The 2 FAILs (edit does not persist) are an **app bug on both versions**: `handle_update_submit` -> `AttributeError: 'Covid' object has no attribute 'update'`, `update_item` -> `TypeError: 'Covid' object is not subscriptable` (identical tracebacks + identical backend-error toast frames base/up). Base's extra FAIL/anomaly = empty seed table (app needs `openpyxl`, not in its requirements) so the sort check had one row.
- Event sequence (websocket `out` frames) identical base/up: hydrate_and_load, handle_add_submit, add_item, handle_add_submit (Enter), get_item, handle_update_submit, update_item, handle_add_submit, add_item, delete_item, sort_values. Cancel (untyped button in `dialog.close`, outside the form) sends nothing on both.
- `reflex db status/makemigrations/migrate` after upgrade: rc 0, "No model changes detected", 1 version file (#7874/#7891/#8268 no regressions here).

### 3. reflexle (reflex-global-hotkey 1.2.3, @rx.memo, rx.toast, bg task)
Rerun: `cd $SB && FP=3420 BP=8420 bash $W/up/bin/seq_app.sh reflexle` (seq_app.sh now also runs one `--env prod` drive on port 3421).
- base 19/0/0, up 19/0/0, prod 19/0/0, cold 19/0/0; package.json base->up vite only; up->cold identical. Server-log warnings identical (memo annotation deprecations).

### 4. local-component (local `.jsx` via `rx.asset(shared=True)`, forwardRef, `on_context_menu=rx.console_log(...).prevent_default`, popover + form, `rx.scroll_to`, color mode)
Rerun: `cd $SB && FP=3420 BP=8420 bash $W/up/bin/seq_app.sh local-component`
- base 15/0/0, up 15/0/0, prod 15/0/0, cold 15/0/0. Right-click passthrough (mouse event + prevent_default), Enter-submit in popover form, color-mode toggle + reload (#8175 shared provider) all pass. package.json base->up vite only; up->cold identical.

### vite / lockfile (#8317), all apps
- In-place upgrade rewrites `.web/package.json` `vite 8.3.4 -> 8.3.8` and bun actually installs it (`.web/node_modules/vite/package.json` = 8.3.8 in basic_crud after the in-place run, before any cold build).
- `.web/bun.lock` base -> up (basic_crud): vite 8.3.4 -> 8.3.8 **plus a new nested `"vite/postcss": ["postcss@8.5.35"]`**: reflex still pins `postcss 8.5.30` (`PackageJson.DEV_DEPENDENCIES`) while vite 8.3.8 requires `postcss ^8.5.32`, so every app now carries two postcss copies (autoprefixer/postcss-import pipeline on 8.5.30, vite on 8.5.35). Low; the #8317 PR body mentions "a newer postcss" but the pin was not raised.

### 5. basic_crud (`rx.App(api_transformer=FastAPI)` with an APIRouter, SQLModel, `@rx.event(background=True)` reload loop, state handler calling the app's own API with httpx)
Rerun: `cd $SB && uv --no-config pip install --python $SB/envs/upgrade-crud/bin/python httpx` (see below), then `bash $W/up/bin/seq_db.sh basic_crud crud` (driver `up/scripts/drive_crud.py`, new).
- **The unmodified app does not start on 0.12.0 either**: `basic_crud.py` does `import httpx`, which is not in its requirements.txt and no longer arrives transitively (reflex depends on `httpx2` since #7970, i.e. 0.12.0) -> `ModuleNotFoundError: No module named 'httpx'` at `reflex db init` and `reflex run`. Pre-existing (examples repo), same on 0.12.0 and 0.12.1a1 (`logs/attempt1/seq_crud.out`). Added `httpx` (0.29.0) to the base venv as a user would.
- base 16/0/0, up 16/0/0, cold 16/0/0; prod 14/2/0 where both FAILs are a **driver race** (product count read from the pre-hydration "0 products found" heading; the delta frames show the correct totals 2->3->2->3). Driver fixed afterwards (waits for the hydrate delta).
- API routes (`/products`, `/products/{spec_id}`, `/openapi.json`) and `/ping` work on dev + prod single port; `reflex db status/makemigrations/migrate` after upgrade: no new revision.
- package.json base->up vite only; `.web` + package.json + **bun.lock identical up -> cold**.
- Observed on every version: each `send_query` (state handler -> `httpx.AsyncClient().get("http://localhost:<backend_port>/products")`) takes 10.6 s (base 0.12.0 too: `[10.65, 10.65, 10.67, …]`), while the same route answers instantly from outside. Pre-existing; not investigated further (timebox).

### 6. upload (rx.upload / react-dropzone, hostile file names, 12 MB sha256 round trip, throttled upload progress + cancel, rx.toast)
Rerun: `cd $SB && bash $W/up/bin/build_base_venvs.sh upload:upload && FP=3420 BP=8420 bash $W/up/bin/seq_app.sh upload`
(fixture fix: `drive_upload.py` now imports `harness_b` — the curated driver used `run.expected_bad`, which only `harness_b.Run` has; the first attempt crashed on every version, `logs/attempt1/seq_upload.out`).
- base 20/1/0, up 20/1/0, prod 20/1/0, cold 20/1/0. The single FAIL is the same on 0.12.0 ("cancel hides 'Uploading...'": `uploading_hidden=False`, cancelled file correctly not saved) — app behaviour, not a regression. 1 expected aborted `/_upload` request (the cancel). package.json base->up vite only; up->cold identical.

### 7. nba (pandas -> `rx.data_table` (gridjs), plotly express figures from computed vars, radix selects + range sliders)
Rerun: `curl -sSL -o $W/up/apps/nba/nba_local.csv https://media.geeksforgeeks.org/wp-content/uploads/nba.csv` (the fixture patch reads this local copy; this host has no egress block), then `FP=3420 BP=8420 bash $W/up/bin/seq_app.sh nba`.
- base 13/1/0, up 12/1/1, prod 13/1/0, cold 13/1/0. The FAIL everywhere is the driver's hard-coded `of 320` row count for the old stub dataset (real CSV = 458 rows). Plots, #7226 titles, filters, sliders, reload all pass.
- The up-only ANOMALY `[Grid.js] [ERROR]: TypeError: Cannot read properties of undefined (reading 'length')` (x2, right after `page.reload()`) is a **pre-existing flaky race**: `bash $W/up/bin/nba_repeat.sh nba new-cold 4` -> 1/4 runs on 0.12.1a1 cold; same loop on a 0.12.0 venv (`upgrade-nba0`, `NBA_DIR=nba0`) -> 2/6 runs. Not a regression.

### 8. pip upgrade path / sibling floors (PKG-05)
- `pip install -U --pre reflex` in a pip-built 0.12.0 venv moves ONLY reflex, reflex-base, reflex-components-core (`freeze/pipsem-*` was the first check; `logs/seq_fdmix.out` repeats it on form-designer):
  `reflex==0.12.1a1 reflex-base==0.12.1a1 reflex-components-core==0.12.1a1` but `reflex-components-radix==0.12.0 reflex-components-sonner==0.10.1 reflex-components-dataeditor==0.10.2 reflex-components-plotly==0.11.0` stay; `pip check` clean. Cause: the published reflex 0.12.1a1 floors (`radix >=0.12.0`, `sonner >=0.10.1`, `dataeditor >=0.10.2`, `plotly >=0.11.0`; root `pyproject.toml` at v0.12.1a1) were not raised to this train's alphas the way #8130 did for 0.12.0a2. **PKG-05 regressed again.** `uv pip install -U` (the path used for every app above) does pick up all four.
- form-designer on that pip mixed graph (`bash $W/up/bin/seq_fdmix.sh`): base 18/0/2 -> up 12/0/1, entry 14/0/1, fresh full 18/0/2. It runs, but without the sibling fixes (see 9).

### 9. Probe: 0.12.0-era dialog + form patterns (#8233), `probes/dlgform` + `probes/drive_dlgform.py`
Rerun: `cd $SB && bash $W/probes/run_dlgform.sh prev new upgrade-fdmix` (out: `probes/out/dlgform-<venv>.json`). Sections: A = the 0.12.0 docs dialog example verbatim (untyped Cancel + `type="submit"` Submit, both in `dialog.close`), B = untyped Save in `dialog.close` in a form, C = untyped button in `alert_dialog.action` in a form, D = `type="submit"` + `on_click` in `dialog.close`, E = `dialog.close` outside the form with on_click.
| case | 0.12.0 (prev) | 0.12.1a1 (new, uv graph) | reflex 0.12.1a1 + radix 0.12.0 (pip graph) |
|---|---|---|---|
| A Submit, normal motion | `open:False` then `submit` | `submit` then `open:False` | as 0.12.0 |
| A Submit, **reduced motion** | **no submit** (console: "Form submission canceled because the form is not connected") | submit | **no submit** |
| D Save, reduced motion | click, no submit | click, submit, close | click, no submit |
| B / C untyped in a form | close, no submit (both motions) | close, no submit | same |
| A Cancel / E | close only / click only | same | same |
- So in Chromium the "breaking" part of #8233 (untyped buttons no longer submit) changes nothing observable for B/C: they did not submit on 0.12.0 either. Visible changes after upgrading: the reduced-motion data-loss fix and the **order of `on_submit` vs `on_open_change(False)`** (submit now runs first). The fix does not reach users on the pip graph (radix stays 0.12.0).

### 10. Probe: toast styling after #8279 (toaster portaled to `<body>`), `probes/toaststyle` + `probes/drive_toaststyle.py`
Rerun: `cd $SB && bash $W/probes/run_toaststyle.sh prev new`.
- Computed styles **identical** on 0.12.0 and 0.12.1a1 for every toast (plain, `rx.color("gray",3)`, `rx.color("accent",9)`, `var(--color-panel-solid)`, `var(--radius-4)`, backend `rx.toast.success(style=…)`, toast fired from inside a dialog). The default toaster already lived outside `.radix-themes` on 0.12.0 (`toaster_parent=BODY`), so theme-scoped tokens (`--accent-*`, `--color-panel-solid`, `--radius-*`) resolve to nothing in toasts on both versions (accent toast background `rgba(0,0,0,0)`; white-on-white text for the backend example). Pre-existing, not a regression. Toasts render above the dialog overlay on both (`shots/toaststyle-new-dialog.png`).

## Cross-app summary
- 7 apps x (base 0.12.0 -> in-place uv upgrade -> dev -> prod -> cold): **no check changed status between base and upgraded runs** apart from driver/data artefacts explained above; console signatures and websocket event sequences identical (compare_runs.py / frame diffs).
- In-place `.web` migration on the first upgraded run: package.json gets exactly `vite 8.3.4 -> 8.3.8` (installed in node_modules too), two new helper modules appear, `reflex.lock/package.json == .web/package.json` every time, and cold rebuilds are byte-identical in package.json, file list and bun.lock (basic_crud). The only extra lockfile change is the nested `vite/postcss@8.5.35` (postcss pin 8.5.30 < vite's `^8.5.32`).
- `reflex db status/makemigrations/migrate` after upgrade: no spurious revisions (form-designer with checked-in alembic, data_visualisation/basic_crud with `db init`-generated alembic).
- Every run's servers exited 1-3 s after SIGTERM, all ports free; `lsof` on 3420-3439/8420-8439 empty at the end; `.web`, `.states`, node_modules deleted from every app dir. Venvs kept: `$SB/envs/upgrade-{fd,dv,crud,reflexle,upload,local-component,nba,fdmix}` (all upgraded to 0.12.1a1 now, fdmix = pip mixed graph).
