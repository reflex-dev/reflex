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
