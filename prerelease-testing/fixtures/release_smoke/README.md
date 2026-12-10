# release_smoke: post-release smoke of the published finals

Run right after the last release wave, before the announcement. Everything comes from PyPI with stock `pip` (no
`--pre`), the way a user installs: a fresh install, `pip install -U reflex` from the previous final and from the last
alpha, the previous final installed today (what a pinned app gets on its next fresh install), and the current
downstream packages (xy, reflex-enterprise) on the new reflex. Each venv drives the same small app in a real Chromium.

Re-verifies (see `../REGISTRY.md`, re-verify rows 26 and 27): PKG-05, PKG-17 (sibling floors written by the release
waves), ENT-42, TP-10 (downstream packages on the new reflex; ENT-43, the Add dialog, is not covered).

## Files

| file | what |
|---|---|
| `build_envs.sh` | the venvs, with stock `pip` from `python3 -m venv`: `rs-fresh` (`reflex==$NEW`), `rs-fresh-db` (`reflex[db]`), `rs-fresh-unpinned` (`reflex`), `rs-from-prev` (`reflex` with `--uploaded-prior-to $PREV_CUTOFF`), `rs-from-alpha` (`reflex==$ALPHA` with `--uploaded-prior-to $ALPHA_CUTOFF`), `rs-prev-today` (`reflex==$PREV`), `rs-ds` (`reflex==$NEW` + `xy[reflex]` + `reflex-enterprise`), plus the shared `driver` venv (uv, playwright). Prints each venv's reflex packages, any pre-release left in the freeze, and `pip check` into `$W/out/envs.txt` |
| `run_smoke.sh` | stages the fixture into `$W` and drives: fresh dev, prod (single port) and export (static frontend on 3702 + `--backend-only` on 8702 with `REFLEX_DEPLOY_URL`); from-prev and from-alpha before and after `pip install -U reflex` (same app directory, old `.web` kept); prev-today prod; xy prod single port (3710); the reflex-enterprise AG Grid app in dev (3711/8711, `CI=true`) |
| `lib.sh` | helpers: `start` / `stop` (each server in its own session, stopped as a session), `drive`, `errs`, `app` (a blank app per venv with `smoke_app.py` as its page module) |
| `smoke_app.py` | counter, markdown, radix select, a second page |
| `drivers/drive_smoke.py` | 9 checks: render, 3 clicks → 3, markdown bold, reload keeps 3, click → 4, client nav keeps 4, direct load of `/other` keeps 4, a second browser context starts at 0, its click gives 1 while the first stays 4 |
| `drivers/drive_xy.py`, `downstream/xyapp/` | xy in prod: an `@rxy.data` scatter and an `@rxy.figure` chart paint, a click event updates state and both re-render, `on_point_hover` reaches state, charts survive navigating away and back, reload keeps state and chart: 8 checks, plus pixel hashes of each chart in `$W/out/xy-<label>.json` |
| `drivers/drive_entgrid.py`, `downstream/entgrid/` | reflex-enterprise in dev: websocket counter, background ticker, a state-driven AG Grid's headers, ModelWrapper (`/model`) and SSRM (`/ssrm`) rows, column defs on a direct load and a reload of `/coldefs`: 7 checks |
| `static_srv.py` | static host for the export (`path`, `path.html`, `path/index.html`, else `404.html`) |

## Run

From a neutral directory (never a reflex checkout):

```bash
export SB=<scratch>
NEW=0.12.0 PREV=0.11.0 PREV_CUTOFF=2026-12-03T00:00:00Z ALPHA=0.12.0a5 ALPHA_CUTOFF=2026-12-10T00:00:00Z \
  bash build_envs.sh            # a few minutes
bash run_smoke.sh               # about 5 minutes; one server set at a time
```

`PREV_CUTOFF` is any time before the train's first alpha was uploaded; `ALPHA_CUTOFF` is after the last alpha and before
the first final wave (the wheels' upload times are on PyPI's JSON API). `XY_SPEC` / `ENT_SPEC` pin the downstream
packages (default: the latest releases). Ports 3700-3711 / 8700-8711. Results: `$W/out/smoke-<label>.json`,
`xy-*.json`, `entgrid-*.json`, screenshots in `$W/shots/`, server logs in `$W/logs/` (`$W` = `$SB/apps/release_smoke`).

## Expected (0.12.0, re-run 2026-12-10)

- Every venv: all reflex packages at a final release, no pre-release in the freeze, `pip check` clean.
- `rs-from-prev` after `-U`: reflex, reflex-base and every reflex-components-* package move to the 0.12 train's finals;
  `reflex-build-sdk` and `reflex-hosting-cli` stay where the cutoff left them (pip's only-if-needed upgrade strategy;
  harmless).
- `rs-prev-today`: `reflex==0.11.0` today resolves reflex-base 0.11.0 with radix 0.12.0, markdown 0.12.0 and plotly
  0.11.0 (U-1 in the final smoke: leaf floors allow it), `pip check` clean, prod 9/9.
- The smoke app: 9/9 in every run (fresh dev / prod / export; from-prev before, upgraded dev and prod; from-alpha
  before, upgraded dev and prod; prev-today prod).
- xy prod 8/8, entgrid dev 7/7, with xy 0.0.11 and reflex-enterprise 0.9.15. Known log noise: the implicit Radix
  Themes deprecation warning in both demo apps, plus `rx.Model`, `ArrayVar.foreach` and `console.debug` deprecations in
  the entgrid app; xy's page logs one 404 console line (as on a5) and Chromium's WebGL "GPU stall due to ReadPixels"
  warnings (the driver hashes the canvas pixels).
- `reflex export` without `REFLEX_DEPLOY_URL` gives 3/9 (the websocket gets a 403 with a clear warning). That is the
  documented behavior and the same on 0.11.0, so the script always sets it.

`expected/` holds the 0.12.0 re-run: `envs-0.12.0.txt` (what every venv resolved) and `run-0.12.0.txt` (the run log).
