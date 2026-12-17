# packaging — reflex 0.12.1a1 train (2026-12-16, macOS)

Work dir: `$SB/apps/packaging` (`SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa`).
Checkout (read-only): `C=/Users/masenf/.t3/worktrees/reflex/t3-3447aeb4-ce92a5063179c17e`. All uv calls: cwd=$SB, `--no-config`.

## 1. pyi audit — PASS

```
cd $SB/apps/packaging && S=$C/.claude/skills/prerelease-test/scripts
uv run --no-config --script $S/check_release_versions.py --repo $C --ref v0.12.1a1 --specs > specs.txt \
 && xargs uv run --no-config --script $S/audit_pyi.py --repo $C --manifest-ref v0.12.1a1 --keep $PWD/dl < specs.txt
```
22/22 packages OK; 122 stubs ship correctly in wheel and sdist; no foreign stubs; counts match pyi_hashes.json
(core 36, radix 65, reflex 3, ...). Log: `logs/audit_pyi.log`.

## 2. sdist rebuilds — PKG-16 still reproduces (cause now pinned down)

`scripts/sdist_rebuild.sh <uv-allow|uv-default|pip-pre>`: throwaway venv + throwaway UV_CACHE_DIR/PIP_CACHE_DIR per package,
`--no-binary <pkg>`, compare installed file list and `.pyi` count with the published wheel. Logs: `logs/sdist_rebuild_*.txt`.

| package | built .pyi | wheel .pyi | file list |
|---|---|---|---|
| reflex-components-core 0.12.1a1 | **35** | 36 | missing `reflex_components_core/core/upload.pyi` (all 3 modes) |
| reflex-components-radix 0.12.1a1 | 65 | 65 | identical |
| reflex-components-sonner 0.10.2a1 | 1 | 1 | identical |
| reflex-components-dataeditor 0.10.3a1 | 1 | 1 | identical |
| reflex-components-plotly 0.11.1a1 | 1 | 1 | identical |
| reflex-base 0.12.1a1 | 0 | 0 | identical (129 files incl. 30 `.templates/web` files) |

Cause (verbose `uv build --wheel <sdist>`, `logs/core_sdist_build_*.log`): core's `[tool.hatch.build.hooks.reflex-pyi]
dependencies` lists unpinned `reflex-base`; the isolated build env resolves **reflex-base 0.12.0** even with
`--prerelease=allow` (and pip `--pre`). hatch-reflex-pyi then deletes every `.pyi` and regenerates; the generator logs
```
ERROR:pyi_generator:Failed to import reflex_components_core.core.upload
ImportError: cannot import name 'BackendEndpointVar' from 'reflex_base.vars.sequence'
ERROR:pyi_generator:Failed to import reflex_components_core.core._upload
ImportError: cannot import name 'reported_backend_url' from 'reflex_base.utils.format'
```
and the build still exits 0, shipping a wheel without `core/upload.pyi`. Exactly the predicted alpha-train failure mode.
Only affects users who build from sdist (`--no-binary`, platforms without wheels — none, it's pure python). Will
self-heal at the final if reflex-base 0.12.1 is published before/with core 0.12.1. Same row as PKG-16 (on 0.12.0a1 too).

## 3. Mixed sibling graphs — compile + Chromium, dev and prod

App `src/mixapp` (dialog with a form and `rx.dialog.close(rx.button(type="submit"))`, invalid-form case, cancel,
alert_dialog action, color mode toggle, client / server / same-id toasts, data_editor click, plotly figure, upload,
`rx.download`, navigation). Driver `scripts/drive_mix.py` (12 checks + console/pageerror/4xx capture).
Runner: `scripts/run_mix.sh <venv> <dev|prod>` (ports 3500/8500 dev, 3501 prod single port). Venvs (uv, py3.12):

| venv | graph | dev | prod |
|---|---|---|---|
| packaging-mixA | reflex 0.12.0 / base 0.12.0 / core 0.12.0 + radix 0.12.1a1, sonner 0.10.2a1, dataeditor 0.10.3a1, plotly 0.11.1a1 | 12/12 | 12/12 |
| packaging-mixB | reflex 0.12.1a1 / base+core 0.12.1a1 + radix 0.12.0, sonner 0.10.1, dataeditor 0.10.2, plotly 0.11.0 | 11/12 | 11/12 |
| packaging-allnew | whole new train | 12/12 | — |
| packaging-allprev | whole 0.12.0 train (baseline) | 11/12 | — |

`pip check` clean in all. No console errors/warnings, no page errors, no 4xx, no server tracebacks in any run.
Toaster portals to `<body>` in all four (sonner 0.10.1 already did). The single failing check in mixB / allprev is
`dialog_invalid_stays_open`: with radix 0.12.0 a `type="submit"` Save in `rx.dialog.close` closes the dialog
although the required input is empty (the #8233 bug). That is the old radix behaviour, not a mixed-graph crash.

Conclusions:
- (a) new leaves on old base/core: fine — the leaf diffs only use symbols that already exist in reflex-base 0.12.0
  (`FunctionStringVar`, `CommonTag`, `ImportDict`), and reflex 0.12.0's `App._app_root` already deep-copies wraps,
  which the new `functools.cache`d color-mode provider relies on. Leaf floors (`reflex-base>=0.10.1`) are OK.
- (b) **PKG-05 regressed**: the 0.12.1a1 wheel floors radix>=0.12.0, sonner>=0.10.1, dataeditor>=0.10.2,
  plotly>=0.11.0 (the root pyproject at the tag still has the 0.12.0 floors; #8130 raised them by hand last train and
  materialization only lifts `.dev`/prerelease floors). An existing 0.12.0 user running `pip install -U reflex` keeps
  radix 0.12.0 etc., so they get neither the #8233 dialog fix/breaking change nor the #8175, #8249/#8279, dataeditor
  and plotly changes. Nothing crashes, so the floors are not *wrong* for correctness, only for delivering the train.

## 4. Stock installs — PASS (PKG-08/09 still fixed); PKG-05 visible in every graph

`scripts/stock_installs.sh` (log `logs/stock_installs.txt`): `python -m venv` + `pip install 'reflex[db]==0.12.1a1'`
(no `--pre`) and `uv pip install 'reflex[db]==0.12.1a1'` (no `--prerelease`), on Python 3.11.18, 3.12.1, 3.14.11; plain
`reflex==0.12.1a1` with pip; and `pip install reflex==0.12.0` then `pip install -U --pre reflex`.
- All rc=0, `pip check` / `uv pip check` clean. pip and uv resolve identically. Only pre-releases in the freeze:
  reflex, reflex-base, reflex-components-core 0.12.1a1. greenlet 3.5.6, SQLAlchemy 2.1.10, sqlmodel 0.0.51,
  pydantic 2.14.4, alembic 1.20.1.
- Every graph (fresh and `-U`) gets radix 0.12.0, sonner 0.10.1, dataeditor 0.10.2, plotly 0.11.0 — the train's leaf
  alphas never install with a stock command, and `-U --pre` from 0.12.0 also leaves them (PKG-05 above).
- `reflex init --template blank` + `reflex db init` on pip/uv × 3.11/3.14: rc=0. Without `db_url`, `db init` prints
  "db_url is not configured, cannot initialize." and exits 0 — same on 0.12.0 (context, not a regression).
  With `db_url="sqlite:///reflex.db"` and an `rx.Model` table: `db init`, `makemigrations`, `migrate` succeed on
  pip3.11, pip3.14, uv3.14; tables `alembic_version`, `item` created. Only the known `rx.Model` deprecation warning.

## 5. reflex-otel 0.2.2a1 — installs fine; one cosmetic floor issue

Published METADATA: `opentelemetry-api<2.0,>=1.37.0`, `opentelemetry-instrumentation<1.0,>=0.49b0`,
`opentelemetry-instrumentation-asgi<1.0,>=0.49b0`, `reflex-base!=0.12.0a1,>=0.12.0a2`; Requires-Python >=3.11;
classifiers 3.11-3.15; License Apache-2.0. Log: `logs/otel_install.txt`.
- `reflex-base >= 0.12.0a2, != 0.12.0a1`: harmless. The `!=` is redundant (0.12.0a1 < 0.12.0a2). It admits
  reflex-base 0.12.0 final and 0.12.1a1, i.e. both reflex 0.12.0 and 0.12.1a1. Being a pre-release floor it makes pip
  consider reflex-base pre-releases for this requirement, but in a graph with reflex installed the reflex pin decides.
  Materialization will lift it to `>=0.12.0` at the final.
- pip `reflex==0.12.1a1 reflex-otel==0.2.2a1 opentelemetry-sdk` and same with `reflex==0.12.0`: resolve API/SDK 1.46.1,
  instrumentation 0.67b1, `pip check` clean, `from reflex_otel import ReflexInstrumentor` OK. reflex-base stays at the
  version reflex pins (0.12.0 / 0.12.1a1).
- **The `>=0.49b0` instrumentation floors are unsatisfiable with `api>=1.37`**: pinning them exactly
  (`opentelemetry-api==1.37.0 opentelemetry-instrumentation==0.49b0 ...`) fails — 0.49b0 → semantic-conventions
  0.49b0 → `opentelemetry-api==1.28.0`. `uv --resolution lowest` lands on instrumentation(-asgi) **0.58b0** with API/SDK
  1.37.0, so the effective floor is 0.58b0; the declared one is misleading (resolvers backtrack, no user impact).
  The 1.37 API floor matches the changelog's claim; at lowest (1.37.0 / 0.58b0) the package imports.
- Changelog's SDK claim holds as a warning: with `opentelemetry-sdk==1.36.0` already installed, `pip install
  reflex-otel==0.2.2a1` upgrades the API to 1.46.1 and leaves the SDK at 1.36.0: pip prints the conflict and `pip check`
  fails (`opentelemetry-sdk 1.36.0 has requirement opentelemetry-api==1.36.0`). reflex-otel does not declare the SDK,
  so pip cannot co-upgrade it; the user has to `pip install -U opentelemetry-sdk`. Documented in the changelog
  (breaking entry), so context only.
- An in-process log-bridge probe (`scripts/otel_smoke.py`) exports 0 records outside the reflex CLI, by design (the
  handler's `emitting` is `not propagate and is_managed_mode()`); runtime behaviour is item 11's scope.

### 3b. Bonus graph: pinned `reflex==0.11.0` + the new leaves (what a pinned 0.11 app gets after the final, PKG-17)
venv `packaging-mix011`: reflex/base/core 0.11.0 + radix 0.12.1a1, sonner 0.10.2a1, dataeditor 0.10.3a1, plotly 0.11.1a1.
`pip check` clean; mixapp dev **12/12**, no console errors / 4xx / tracebacks. Leaf floors (`reflex-base>=0.10.x`)
are safe as far back as 0.11.0; reflex 0.10.1 and 0.11.0 `_app_root` deep-copy app wraps too (source check), so the
cached color-mode provider is safe there. Core 0.12.1a1 floors `reflex-base>=0.12.1a1`, which is correct since it
imports `BackendEndpointVar` / `reported_backend_url`.

## 6. hosting-cli 0.2.9, workflow 0.2.1, feedback 0.1.0 on reflex 0.12.1a1

venv `packaging-side` (uv): reflex 0.12.1a1 + reflex-hosting-cli 0.2.9 + reflex-workflow 0.2.1 + reflex-feedback 0.1.0
(radix 0.12.0 etc. again). `uv pip check` clean; all four import.
- `reflex deploy --help`, `reflex login --help`, `reflex cloud --help`: rc=0 (`logs/hosting_help.txt`).
- reflex-feedback: blank `reflex init` app (`run/fbapp`, rxconfig in `apps/fbapp_rxconfig.py`) with
  `FeedbackPlugin(on_feedback_received=...)` → dev on 3502/8502 compiles; Chromium page load clean (`drive_app.py`:
  RESULT clean), Feedback button rendered (`shots/fbapp-dev-loaded.png`). Clicking Feedback opens Chromium's "Choose
  this tab to share" picker, which headless Playwright cannot accept even with `--auto-accept-this-tab-capture`, so the
  recording → upload → `receive` path is NOT covered. (The "Implicit Radix Themes enablement" deprecation in that
  log comes from my rxconfig, which replaced the template's plugin list; the stock blank template logs none, new or prev.)
- `reflex cloud scan` dotfiles (#8229): `scripts/scan_zip_probe.py` calls `reflex_cli.v2.scan._zip_app_source` on a
  sample tree offline (no network). `.env`, `.env.local`, `app/.env`, `.secrets/`, `.git/`, `.web/`, `node_modules/`,
  `venv/` and files >1 MB are all skipped → **#8229 verified**. NOTE: #8229 shipped in **0.2.8** (2026-12-15), not 0.2.9;
  the only code change in 0.2.9 is the `--watch` grace period (#7778), verified by diffing the 0.2.8 and 0.2.9 wheels.
  Gaps vs `reflex deploy`'s `reflex.utils.build._zip` (which drops `*.db` unless `include_db_file` and detects venvs
  by content): scan **still uploads `reflex.db`** (the default SQLite file, i.e. app data, when < 1 MB), a virtualenv
  named anything but `venv` (e.g. `env/`), `*.pem` / `secrets.json`, and the **target of a symlink** pointing outside
  the app (`link_to_outside.txt` → content `OUTSIDE-SECRET`). Its 0.2.8 changelog says the scan archive now matches
  export/deploy; it does not for `.db`. Present since 0.2.8 (not a train regression). `logs/scan_zip_probe.txt`.

## 7. Artifact metadata / contents / sizes — sane

`scripts/artifact_audit.py` over every changed train artifact (`logs/artifact_audit_new.txt`) and the 0.12.0-era
counterparts (`logs/artifact_audit_prev.txt`):
- Metadata-Version 2.5; Requires-Python `>=3.11` (reflex: `<4.0,>=3.11`); classifiers 3.11-3.15; License: Apache-2.0
  (legacy `License` field, no `License-Expression`) everywhere — unchanged from 0.12.0.
- **No stray files** (tests, .web, node_modules, caches, .pyc, .env, .db, logs) in any wheel or sdist.
- Only `reflex` ships a LICENSE file; every sub-package (base, components, otel, hosting-cli, workflow, feedback)
  ships none in wheel or sdist — same on 0.12.0 (pre-existing, context).
- reflex-base wheel adds exactly `.templates/web/utils/helpers/message_size.js` and `show_error.js` (#8234/#8011);
  reflex and core wheel file lists unchanged.
- Sizes (wheel, 0.12.0 → 0.12.1a1): reflex 341,304 → 349,827 (+2.5%); reflex-base 550,674 → 560,740 (+1.8%); core
  186,843 → 186,802; radix 275,560 → 277,574; sonner 7,861 → 8,655; dataeditor 12,990 → 13,464; plotly 11,218 → 11,239;
  otel 0.2.1 14,762 → 0.2.2a1 23,794 (two new modules `_logs_api.py`, `logs.py`); hosting-cli 0.2.8 93,966 → 0.2.9 94,549.
  sdists likewise (reflex 298,447 → 306,858; base 522,585 → 534,792).

## Venvs left in $SB/envs (for reruns)
packaging-mixA, -mixB, -allnew, -allprev, -mix011, -side, -pip3.11/3.12/3.14, -uv3.11/3.12/3.14, -pipplain, -pipupg,
-otel-0.12.1a1, -otel-0.12.0, -otel-sdk136, -otel-lowest.
