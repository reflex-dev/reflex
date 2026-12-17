# build-plugins-cli — reflex 0.12.1a1 (macOS host)

Working dir: `$SB/apps/build-plugins-cli/` (`SB=.../scratchpad/qa`). Ports: dev 3340/8340, prod single port 3341.
Shell env for every reflex command: `source scripts/env.sh` (node 22 first on PATH, telemetry off).
App: `app/` (copied here from `$W/bpc`; the app dir name must be `bpc` when you rerun it: `cp -r app <somewhere>/bpc`): `rxconfig.py` (plugins HeadPluginA/HeadPluginB/Sitemap; `BPC_MINIFIER`,
`BPC_STATEFUL_PLUGIN` env switches), `bpc_plugins.py`, `bpc/bpc.py` (`BPC_SCROLL=0` → scroll_restoration=False,
`BPC_HANG=async|sync` → lifespan task with hanging cleanup, `BPC_TRANSFORMER_RAISE=1` → raising api_transformer),
`assets/runtime-config.js` (blocking script recording execution order), `assets/grid.css` (Bootstrap-like percentages).

Start/stop: `$SB/bin/srv_start.sh $SB/envs/<venv> <appdir> <log> <url> 400 -- run ...` / `$SB/bin/srv_stop.sh <pgid>`.

## #8296 plugin get_head_components
- dev (`run --frontend-port 3340 --backend-port 8340`), `scripts/head_probe.py http://localhost:3340 dev_new out/head`:
  PASS. Executed order `app-inline, runtime-config.js, pluginA-inline, pluginB-inline`; blocking scripts run before any
  `script[type=module]` exists (`modulesSeen: 0`); the `/runtime-config.js` script executes; console clean (benign
  only), no failed requests. React 19 hoists `<meta>/<link>` above the scripts (app-head, plugin-a, preconnect,
  plugin-b — still app before plugins, plugin A before B). rx.page(meta=...) `page-meta` lands after title.
- client navigation (`scripts/nav_probe.py`): scripts not re-executed (order length stays 4), one `runtime-config.js`
  tag, page meta added/removed on nav. PASS dev and prod.
- prod (`run --env prod --frontend-port 3341 --backend-port 3341`, `REFLEX_API_URL=http://localhost:3341`):
  prerendered `/metapage/` HTML (out/head/prod_new_lcss_metapage.html) has app meta → plugin A meta/link → plugin B
  meta → title → page-meta → modulepreloads → app script → runtime-config.js → pluginA → pluginB. PASS.
- `reflex export --frontend-only --no-zip`: same order in `.web/build/client/metapage/index.html`
  (out/export/metapage_esb.html); `runtime-config.js` and sitemap.xml exported. PASS.
- State-dependent plugin head component (`BPC_STATEFUL_PLUGIN=1 reflex export --frontend-only --no-zip`): compile
  fails with `ValueError: You cannot use stateful components or hooks in the document root. Check your head
  components.` (full traceback, logs/export_stateful_new.log). Reasonable (same guard as app head_components) but the
  message does not say the component came from a plugin → anomaly/low (new feature, no baseline).

## #8015 frontend_css_minifier
- default (lightningcss) prod: `.col-1{flex:none;width:8.33333%}`, `.col-5{...41.6667%}`, `padding:.123457rem`,
  `rotate(.333333turn)`; Chromium measures `#c1` 99.984375px in a 1200px flex row (out/css/lcss_measure.json).
  `esbuild` absent from package.json and node_modules.
- `BPC_MINIFIER=esbuild` on the SAME .web: reflex installed `esbuild@0.28.2` into devDependencies, vite.config
  `cssMinify: "esbuild"`, CSS keeps `8.33333333%`, `41.66666667%`, `.123456789rem`; `#c1` = 100px. CSS 714 KB vs
  698 KB. esbuild serialises `rgb(0 128 0 / 50%)` as `#0080007f` (lightningcss `#00800080`) — upstream rounding, noted.
- switching back to default on the same .web: esbuild removed from package.json and node_modules, `cssMinify: true`,
  output rounded again. PASS (no stale dependency).
- `REFLEX_FRONTEND_CSS_MINIFIER=esbuild reflex export`: env var honoured (`Overriding config value
  frontend_css_minifier with env var`), esbuild installed, CSS unrounded. PASS.
- env var `REFLEX_FRONTEND_CSS_MINIFIER=bogus`: `EnvironmentVarValueError: Invalid literal value: 'bogus' for
  frontend_css_minifier, expected one of ('lightningcss', 'esbuild')` (traceback). OK.
- `rx.Config(frontend_css_minifier="bogus")` in rxconfig.py: ACCEPTED silently, export rc=0, builds with
  lightningcss (`scripts/literal_probe.py`). Same for `transport="bogus"`/`state_manager_mode="bogus"` on new AND prev
  → pre-existing pattern of unvalidated Literal config fields; low, not a regression.

## #8016 scroll_restoration (prod, `scripts/scroll_probe.py` / `scroll_probe2.py`, out/scroll.jsonl)
Navigation clicks are done with `element.click()` in JS (a Playwright click on a top nav link scrolls the page to the
link first and fakes a lost position — the first runs in scroll.jsonl show that artefact on both versions).
- default, new == prev 0.12.0 (bpc_prev copy): `history.scrollRestoration=manual`, RR scroll script present,
  long1@3000 → nav long2 = 0 → Back long1 = 3000 → Forward long2 = 1500, reload = 0 (both versions).
- `rx.App(scroll_restoration=False)` (BPC_SCROLL=0): no RR scroll script in prerendered HTML
  (`grep -c react-router-scroll-positions .web/build/client/long1/index.html` = 0 vs 1),
  `history.scrollRestoration=auto`, client nav keeps the scroll offset (long2 = 3000 — documented: meant for sites
  whose links load new documents), Back/Forward restored by the browser (3000 / 1500). Console clean. PASS.

## #8049 re-exports (`scripts/reexport_probe.py`)
new: `PostCompileContext`, `PostBuildContext`, `PostFrontendCompileContext`, `PageDefinition` importable from
`reflex.plugins`, identical objects to `reflex_base.plugins`, in `__all__`; every name in `reflex_base.plugins.__all__`
is re-exported. prev: ImportError (expected). PASS.

## #8317 Vite 8.3.8
- fresh .web on new: `"vite": "8.3.8"`. Existing 0.12.0 .web (bpc_prev built by prev: vite 8.3.4 in package.json,
  node_modules, `.web/bun.lock` AND `reflex.lock/bun.lock`) run with new `reflex run`: package.json, node_modules,
  both lockfiles → 8.3.8 without deleting .web (frozen_lockfile=True default). PASS.
- Exposure (context, both versions identical): `bun run dev` = `react-router dev --host` → node listens on `*:3340`
  and the LAN address answers 200; `/@fs/etc/passwd` → 403. Same on prev. Not a regression.

## #8307 reflex init while reflex run (dev)
`scripts/init_race.sh <venv> <app> <run pgid> <N> <tag>` hammers the dev frontend with curl while running
`reflex init` N times.
- prev (positive control): run DIED after init #4 with `FileNotFoundError: [Errno 2] No such file or directory:
  '.web/package.json'` (logs/dev_prev_init.log). Reproduced.
- new: run stayed alive through 12 inits, no FileNotFoundError/Traceback in logs/dev_new_init_race.log. FIXED.
- After any init next to a running dev app the frontend serves 500 until `reflex run` is restarted (both versions):
  init wipes `.web`; a hot reload recompiles routes but not `$/env.json`
  (`Cannot find module '$/env.json' imported from .web/utils/state.js`). PR notes this race as out of scope. Context.
- NEW FINDING (pre-existing): inits #3..#12 on new failed with `PermissionError: [Errno 13] Permission denied:
  '.web/node_modules'`, and every later `reflex init` fails the same way. `.web/node_modules` was left with mode
  `d-w-------`: `path_ops.rm` passes `onerror=lambda ...: chmod_rm(path)` to `shutil.rmtree`, and `chmod_rm` does
  `path.chmod(stat.S_IWRITE)` (0o200) on the TOP directory, stripping r/x so it can never be listed again.
  Deterministic repro without a server: `scripts/rm_chmod_probe.py <tmpdir>` (a subdir with mode 0500 makes the first
  removal fail) → `rm raised PermissionError`, `mode: 0o200`, `listdir: PermissionError` on new AND prev. Recovery
  needs `chmod -R u+rwx .web`. Not a regression.
- `reflex init` in an existing app writes `AGENTS.md` (fetched from
  `https://raw.githubusercontent.com/reflex-dev/agent-skills/aditya/agentsmd/AGENTS...` — a personal branch) and
  `CLAUDE.md` (`@AGENTS.md`) into the app root on new AND prev. Context, not in this cluster's changelog.

## #7906 prod forced exit on a stuck lifespan cleanup
Driver: `scripts/sig_matrix.sh <venv-name> <appdir> <port> <BPC_HANG> "<tag> <group|pid> <SIG@delay,...> [k=v]"` →
`scripts/sig_probe.py` starts `reflex run --env prod` (single port, own process group), waits for /ping 200, sends the
plan, samples (reflex exit code, # processes left in the group, port bound) at +1/3/6/10/15/25 s, then SIGKILLs the
group. Results: logs/sig_results.jsonl, per-run logs logs/sig_<tag>.log. granian 2.8.10 in both venvs.
| tag | new 0.12.1a1 | prev 0.12.0 |
|---|---|---|
| async hang, INT ×1 to group | hangs (expected), port released, 3 procs | — |
| async hang, INT, INT +0.3 s (group) | 2nd ignored (by design, <1 s), hangs | — |
| async hang, INT ×3 within 0.4 s | all repeats ignored, hangs | — |
| async hang, INT, INT +2 s (group) | `Forced exit: the cleanup did not finish.`, exit 130, 0 procs left | hangs forever (3 procs) |
| async hang, INT, INT +2 s (pid only) | forced exit 130, 0 left | hangs forever |
| async hang, TERM, TERM +2 s (group) | forced exit 143, 0 left | hangs forever |
| sync (`time.sleep`) hang, INT, INT +2 s | forced exit 130, 0 left | — |
| gunicorn (`REFLEX_USE_GRANIAN=false`, venv build-plugins-cli-guni), hang, INT ×1 or ×2 group | reflex exits 1 ("Aborted!") at once, 1 process (stuck worker) left orphaned | identical (venv build-plugins-cli-prevguni) |
| gunicorn, hang, TERM, TERM +2 s to pid | reflex killed (-15), 2 procs (gunicorn master+worker) survive, PORT STILL BOUND | identical |
#7906 fix: PASS. Gunicorn orphaning: pre-existing (changelog says unchanged), reported as low.

### REGRESSION: clean prod shutdown via terminal Ctrl-C now exits 1 and logs `[ERROR] Unexpected exit from worker-1`
No lifespan task, plain app (`BPC_HANG=""`), granian, `reflex run --env prod --frontend-port 3343 --backend-port 3343`:
| signal | new | prev |
|---|---|---|
| SIGINT to process group (what a terminal Ctrl-C does), run a | exit 1, 1× "Unexpected exit from worker-1" | exit 0, no error |
| SIGINT to process group, run b | exit 1, 1× | exit 0, none |
| SIGTERM to process group (systemd KillMode=control-group, `kill -- -PGID`) | exit 1, 1× | exit 0, none |
| SIGINT to reflex pid only | exit 0, none | exit 0, none |
Also with the (non-hanging) lifespan task: new exit 1 + `[ERROR] Unexpected exit`, prev exit 0
(logs/sig_new_nohang_group_INTx1.log vs logs/sig_prev_nohang_group_INTx1.log).
Mechanism (hypothesis from reading granian 2.8.10 `server/common.py`): the worker gets the group signal itself and
exits; granian logs "Unexpected exit" and later `sys.exit(1)` whenever that happens before `shutdown()` has marked the
worker `interrupt_by_parent`. 0.12.1a1's `Granian.shutdown` override runs `on_shutdown` → `begin_cleanup()` →
`descendant_pids(os.getpid())` (a process-tree walk) BEFORE `super().shutdown()`, widening that window so the worker
always wins. CLI-09 (the log line, filed reflex#7266) did not show in prod on prev here; the exit code is new.

## #7886 api_transformer raising before lifespan startup ack (prod, `BPC_TRANSFORMER_RAISE=1`)
- new: `Warning: ASGI app <bpc.bpc.RaisingTransformer ...> raised during lifespan startup. Continuing without its
  lifespan. If this is HTTP middleware, pass non-HTTP scopes through (check scope['type'] before reading
  scope['path']).` + full traceback ending `RuntimeError: BPC transformer boom before lifespan startup ack`
  (logs/transformer_prod_new.log). `/`, `/ping`, `/_health` 200; events work in Chromium (counter 0→2,
  `scripts/nav_probe.py`). PASS.
- prev: only `Info: ASGI lifespan appears unsupported by <...>: RuntimeError(...)`; serves the same.
- (dev mode not run — see NOT_COVERED.)

## #8237 stale stateful_pages.json on backend-only startup (`scripts/marker_test.sh <venv> <app> <port> <bport>`)
metapage made stateful with an `rx.ComponentState` (evaluation creates a state class); `BPC_DROP_META=1` removes it.
- prev (positive control): full prod run → marker `["metapage"]`; `BPC_DROP_META=1 reflex run --env prod
  --backend-only` → `KeyError: 'metapage'`, `[ERROR] Worker crash loop detected, exiting`, never serves.
- new: same steps → backend serves (/ping 200), marker rewritten to `[]`. FIXED.
- Context: re-adding the page and starting backend-only again trusts the `[]` marker (no "Evaluating" lines in
  logs/marker_readd_new.log), so the ComponentState of the re-added page is not registered until a compiling run
  rewrites the marker. Same marker-trust design as before (a marker that MISSES a route was already trusted on prev);
  not reported.

## CLI-16 re-verify (`scripts/cli16_probe.py <venv> <app> 3345 8345 <tag>`, minimal app `cli16app/`)
| | A: 20 Hz pings across hot reload | B: module raising, +10 s / +24 s | C: fixed | D: SIGTERM group +3/+8 s |
|---|---|---|---|---|
| ctrl 0.9.12a1 (venv build-plugins-cli-ctrl-0912a1, granian 2.8.3) | 213 ok / 0 refused | TIMEOUT_NO_REPLY_6s ×2 | 200 in 0.7 s | REFUSED |
| new 0.12.1a1 | 204 ok / 0 refused (max 0.49 s) | CONNECTION_REFUSED 0.00 s ×2 | 200 in 0.8 s | REFUSED, exit 0 |
| prev 0.12.0 | 199 ok / 0 refused | CONNECTION_REFUSED ×2 | 200 in 0.7 s | REFUSED |
CLI-16: still fixed.

## #8272 zip on sys.path + invalidate_caches (Python 3.13.0 and 3.14.11 venvs `build-plugins-cli-py31{3,4}-{new,prev}`)
`scripts/zip_frameinfo_probe.py <tmpdir>`: zip archive on sys.path, imported from, `importlib.invalidate_caches()`,
then `reflex_base.utils.log._exclude_paths_from_frame_info()` (what every first `console.deprecate` calls), with all
modules the function imports pre-imported (otherwise any fresh import refills zipimport's cache by chance and the bug
hides — `scripts/zip_deprecate_probe.py` through the public `console.deprecate` stays green on BOTH versions for that
reason, 2 deprecations + deleted-archive variant).
- prev 0.12.0 on 3.13.0 and 3.14.11: `RAISED KeyError '<tmp>/launcher.zip'` (positive control).
- new on 3.13.0 and 3.14.11: `OK 332/343 roots`. FIXED.

## Tailwind v4 + plugins + css minifier (prod, `BPC_TW=1 BPC_MINIFIER=esbuild`)
- Head order with TailwindV4Plugin added: unchanged (app → plugin A → plugin B), tailwind utilities applied
  (`bg-blue-500` → oklch, `p-4` → 16px), console clean.
- ANOMALY (new feature limitation): with TailwindV4Plugin the esbuild minifier does NOT keep precision:
  `.col-1{flex:none;width:8.33333%}`, `.bpc-custom{padding:.123457rem;transform:rotate(.333333turn)}`, `#c1` 99.984 px,
  although vite.config has `cssMinify: "esbuild"` and esbuild 0.28.2 is installed. Every stylesheet goes through
  `.web/postcss.config.js` → `@tailwindcss/postcss`, whose production optimisation runs Lightning CSS itself.
  The `frontend_css_minifier` doc ("esbuild keeps them as written") does not hold for Tailwind v4 apps. No baseline
  (new setting). Also seen: Tailwind generates its own `.col-1{grid-column:1}` utility next to the Bootstrap-style
  `.col-1` (user-land class collision, not reflex).
- Pre-existing (same as registry ENT-47 root cause): removing TailwindV4Plugin from an app whose .web was built with
  it (`scripts/tw_toggle.sh <venv> <app>`) leaves `.web/postcss.config.js` loading `@tailwindcss/postcss` while the
  package is uninstalled: dev `/styles/__reflex_global_styles.css` 500, browser shows the vite overlay `Failed to load
  PostCSS config ... Cannot find module '@tailwindcss/postcss'`; `reflex export` rc=1 with the same error. Identical
  on prev. Recovery: delete .web.

## Misc context (both versions)
- prod single-port: `/metapage` → `307 /metapage/` (prev identical).
- `reflex init` in an existing app writes AGENTS.md (fetched from
  `https://raw.githubusercontent.com/reflex-dev/agent-skills/aditya/agentsmd/AGENTS.md`, `CANONICAL_URL` in
  reflex_base/constants/config.py — a personal branch of agent-skills) and CLAUDE.md; same on prev.
- Clean prod shutdowns via `srv_stop.sh` (SIGTERM to the group) on new print `[ERROR] Unexpected exit from worker-1`
  in every prod log here; prev logs do not (see the regression above).
