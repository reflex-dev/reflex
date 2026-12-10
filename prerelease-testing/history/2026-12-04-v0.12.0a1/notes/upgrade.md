# upgrade cluster — reflex 0.11.0 -> 0.12.0a1 (2026-12-04)

Agent notes, written incrementally. Ports 3460-3519 / 8460-8519.
`SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`, work dir `W=$SB/apps/upgrade`
(staged with `prerelease-testing/fixtures/upgrade/bin/stage.sh`; reflex-examples @ ebe19ff).

Local changes to the staged fixture scripts (scratch only): `up/bin/common.sh` `upgrade()` and `up/bin/build_base_venvs.sh`
take `UPG_TOOL=pip` -> base venv built with `uv venv --seed` + `pip install -r requirements.txt reflex==0.11.0` (no `--pre`),
in-place upgrade with `python -m pip install -U ...` (pip's default only-if-needed strategy = what a pip user gets).
Default (uv) path = `uv pip install --prerelease=allow -U ...` (fixture default).
Copies of the modified scripts: `upgrade/scripts/`.

## Status log
- 22:57 start; staged fixtures (note: a first stage call landed in `/apps/upgrade` because of an `export SB=.. W=$SB/..`
  expansion slip; moved to `$W`, an empty `/apps` dir remains).
- 23:05 master sequence started: `$W/master/run_examples.sh` (fd pip, nba pip, upload uv, lorem-stream uv), log `$W/master/run_examples.log`.

## #7958 makemigrations with Enum / JSON defaults (no server)
Probe: `q/mig` (v1 = `Item(name)`, v2 adds `status: Status = Status.B` (Enum), JSON list `default=[]`, JSON dict
`default={"k": 1}`), scripts `q/mig_run.sh <venv>` and `q/mig_upgrade.sh <base-venv> <up-venv>` (one existing row inserted
between v1 and v2).
- fresh 0.12.0a1 (`mig_upgrade.sh new new`): makemigrations v2 rc 0, Enum -> `server_default=sa.text("'B'")`, two
  `Warning: The column 'item.tags' is added without a server default ...` lines, migrate rc 0, old row `(1,'old','B',None,None)`. PASS.
- 0.11.0 (`prev prev`): rc 1, `Alembic failed with CompileError: No literal value renderer ... <Status.B: 'b'>` (the bug #7958 fixes).
- **upgraded app (`prev new`: `reflex db init` + v1 on 0.11.0, then v2 on 0.12.0a1): still rc 1 with the same CompileError
  + 100-line traceback.** The fix lives in the `alembic/env.py` template (`reflex/.templates/alembic/env.py`, rewriter
  `add_column_with_server_default`), which `reflex db init` copies once into the app. An app initialized before 0.12 keeps
  its old `env.py` (sha unchanged after the upgrade) and never gets the fix; nothing tells the user to refresh `env.py`.
  -> ISSUE (regression: no; the fix does not reach upgraded apps).

## Process note (23:02-23:05): one overlap, results discarded
My handoff script failed to stop the first master sequence, so for ~2.5 min the master (`run_examples.sh`: nba, upload,
lorem-stream) and the queue runner (`qrun.sh`: nba) used the same ports 3504/8504 at once, and one `stop_app.sh` killed
the other's server. The master's nba / upload / lorem-stream results from 23:02-23:05 are tainted and NOT used; those apps
are re-run through the queue (one server set at a time). The fd sequence (22:59-23:02) ran alone and is valid.

## PKG-09 / PKG-08 / PKG-05 (fresh installs, no server)
`SPECS="uv311:uv:3.11:db uv312:uv:3.12:db uv313:uv:3.13:db uv314:uv:3.14:db pip311:pip:3.11:db pip312:pip:3.12:db pip313:pip:3.13:db pip314:pip:3.14:db f006pip312:pip:3.12:plain" bash $W/inst/bin/n001.sh; bash $W/inst/bin/dbcli.sh uv311 uv312 uv313 uv314 pip311 pip312 pip313 pip314`
(log `$W/master/pkg.log`, copy in `logs/pkg.log`)
- All 9 installs rc 0; `reflex[db]` on 3.11-3.14 with pip and uv: sqlalchemy 2.1.10, **greenlet 3.5.6**, sqlmodel 0.0.50,
  alembic 1.20.1, pydantic 2.14.4; `import reflex.model` OK; pip check / uv pip check clean.
- dbcli (rx.Model subclass + `reflex db init/makemigrations/migrate/makemigrations noop`): every command rc 0, 0 error
  lines, 1 version file, tables `alembic_version`, `note` on all 8. -> **PKG-09 fixed, PKG-08 fixed** (no sqlmodel cap).
- **PKG-05 changed**: pip (no `--pre`) resolves `reflex-components-radix 0.11.0` (and sonner 0.10.0, plotly 0.10.0,
  dataeditor 0.10.1); only reflex/reflex-base/reflex-components-core move to 0.12.0a1. uv with `--prerelease=allow` gets
  the whole alpha train **plus `redis==8.2.1b2`** (a redis-py beta, because `--prerelease=allow` applies to every package).
  reflex 0.12.0a1 floors radix at `>=0.11.0`, sonner `>=0.10.0`, plotly `>=0.10.0`, dataeditor `>=0.10.1`, so a
  `pip install -U reflex` user keeps those even after the finals ship (pip's only-if-needed strategy). See graph probe below.

## #8025 reflex init into a non-empty dir (no server)
`bash $W/q/init_probe.sh prev|new` (dir `qinit` pre-filled with README.md, requirements.txt, .gitignore "mine",
assets/favicon.ico "myicon", pyproject.toml; case 2 = an existing `qinit/qinit/notes.txt`).
- 0.11.0: overwrote `assets/favicon.ico`; **case 2 deleted the user's `qinit/qinit/notes.txt`** (folder replaced), rc 0.
- 0.12.0a1: favicon kept with `Warning: Kept the existing assets/favicon.ico; the template's copy was not written.`;
  .gitignore merged (user line kept, as on 0.11); README/requirements/pyproject untouched; case 2 rc 1
  `Cannot initialize qinit: qinit already exists in this directory. Move it aside, or pass --name to choose another app
  name.` and nothing written. PASS (fixed vs 0.11.0).

## #7743 REFLEX_HOT_RELOAD_EXCLUDE_PATHS with a missing path
queue job `queue/done/30-hotreload.sh` (backend-only dev on 8476, `REFLEX_HOT_RELOAD_EXCLUDE_PATHS=/nonexistent/qa_missing:<app>/assets`)
- 0.11.0: dies, `FileNotFoundError: [Errno 2] No such file or directory: '/nonexistent/qa_missing'` (path.samefile).
- 0.12.0a1: starts, /ping 200 after 2 s; the missing path is ignored silently (no warning). PASS.

## Graph probe: pip-resolved 0.12.0a1 (radix 0.11.0, sonner 0.10.0, plotly 0.10.0, dataeditor 0.10.1)
App `q/graphapp` (radix `rx.form.field`/`rx.form.control` form A with dict handler, form B same shape with a `TypedDict`
handler, plain `rx.form` C with name= inputs, `rx.toast` + `rx.toast.dismiss(id)`, toast with `action_button_styles`,
`rx.plotly`, `rx.data_editor`). Venvs (own): `upgrade-prevgraph` (uv, reflex==0.11.0 plotly), `upgrade-pipgraph`
(`uv venv --seed` + `pip install reflex==0.12.0a1 plotly`), `upgrade-alphagraph` (uv `--prerelease=allow` with the
alpha siblings pinned + `pydantic<2.15`). Run: queue job `q/graph_job.sh` (dev, 3470/8470), driver `q/drive_graph.py`.
| check | 0.11.0 | 0.12.0a1 pip graph | 0.12.0a1 all-alpha |
|---|---|---|---|
| form B (TypedDict + form.field names) compiles | **no**: `EventHandlerValueError: Form field mismatch for on_submit handler S.submit_b` ... `Fields missing from the form: "email" "msg"` | **no**, same error (#7724 fix is in radix 0.12.0a1 only) | yes, submits `{"email","msg"}` |
| form A (dict handler, form.field names) submit | PASS | PASS (core 0.12 name-only collection works with radix 0.11 controls; no id-deprecation warning) | PASS |
| plain form C | PASS | PASS | PASS |
| toast show / dismiss by id | PASS | PASS | PASS |
| toast `action_button_styles` applied | no (rgb(23,23,23)) | **no** (#7786 fix missing) | yes (rgb(255,0,0)) |
| plotly renders title + 3 points | PASS, Plotly.js 3.7.0 | PASS, **Plotly.js 3.7.0** | PASS, Plotly.js 4.3.0 |
| data_editor canvas renders | PASS | PASS | PASS |
| console errors/warnings, failed requests | 0 / 0 | 0 / 0 | 0 / 0 |
(The data_editor cell-edit check failed on all three: my driver double-clicked outside the viewport. Driver bug.)
Conclusion: the pip graph imports, compiles and runs, and behaves like 0.11.0 for these components; it silently lacks
the 0.12 component fixes (#7724 form.field TypedDict, #7786 toast styles, #8018 toast.dismiss id injection, Plotly.js 4).

## STATE-20 / STATE-21: state saved by 0.11.0 (Redis and disk), then the same app dir started on 0.12.0a1
App `q/sess` (counter + list + substate note + token display). Queue job `q/sess_job.sh` (prod single port 3480,
`REFLEX_API_URL=http://localhost:3480`; Redis `redis-server --port 8519`, `REFLEX_REDIS_URL=redis://localhost:8519 GRANIAN_WORKERS=2`;
disk = `REFLEX_STATE_MANAGER_MODE=disk`), phase script `q/sess_phase.sh`, driver `q/drive_sess.py` (one tab kept open
across stop(0.11.0, venv prev) -> start(0.12.0a1, venv new), then reload, then a new tab). No REFLEX_SECRET_KEY.
| step | Redis | disk |
|---|---|---|
| base 0.11.0 after 3 clicks + note | count 3, items i1,i2,i3, note base-note, token UUID in sessionStorage `token` | same |
| stale 0.11 tab after the 0.12 server comes up | **count 0, items '', note ''**, new token `<hex>.<hex>` written into the OLD `token` key; no error loop | same |
| click in the stale tab | count 1 | count 1 |
| reload (0.12 JS) | **count 0 again**: new JS reads `reflex:ws://localhost:3480/_event:token`, old JS never got the cookie, so a third token | same |
| new tab | count 0 (fresh) | same |
| server log (0.12) | no traceback, no pickle/schema error; `Warning: Frontend version 0.11.0 for session ... does not match` (F-019, known) + temp-key warning | same |
Verdict: resets cleanly by design (no crash, no error loop). Anomaly (low): a tab that stays open across the upgrade
resets twice; whatever the user does in it after the upgrade is lost at the next reload. Browser console: only
websocket connection-refused lines while the server was down, plus one 404 (favicon) on 0.11.0.

## #7970 httpx on a fresh 0.12 install: reflex-examples `github-stats` (and `basic_crud`) import httpx
`github-stats/requirements.txt` is only `reflex>=0.9.2`. Fresh venv `upgrade-ghfresh` (`pip install -r requirements.txt reflex==0.12.0a1`),
`reflex compile` in a copy: rc 1, `ModuleNotFoundError: No module named 'httpx'` at `github_stats/fetchers.py:1`, raw
traceback, no pointer to the changelog/`httpx2`. An in-place `pip -U` keeps httpx 0.29.0, certifi, httpcore installed
(`up/freeze/fd-up.txt`), so the app keeps working in the upgraded dev venv and breaks only in the next fresh deploy.
Expected per the breaking-change note; upstream reflex-examples need `httpx` in requirements.txt (examples repo, not reflex).

## Third-party package sweep (22 packages, `tp/packages.txt`) on 0.12.0a1
`TP_EXTRA='pydantic<2.15' bash $W/tp/bin/build_venv.sh` (uv, `--prerelease=allow`), `tp/probes/import_sweep.py`, `tp/bin/cmp_sweep.py` vs
`tp/expected/import_sweep.json` (0.10.0 baseline). Log `logs/tp_sweep.log`.
- 21/22 SAME. **DIFF reflex-google-auth 0.2.0**: `ImportError: cannot import name 'AsyncClient' from 'httpx'` because
  `--prerelease=allow` resolved **httpx 1.0.dev6** (pulled by reflex-magic-link-auth / reflex-google-recaptcha-v2,
  which declare an uncapped `httpx`; reflex 0.11 used to cap it through its own httpx requirement).
- Plain pip, fresh: `pip install reflex==0.12.0a1 reflex-google-auth==0.2.0` (venv `upgrade-gauth`) ->
  `import reflex_google_auth` fails `ModuleNotFoundError: No module named 'httpx'` (state.py:11 `from httpx import AsyncClient`;
  0.2.0 relied on reflex's httpx). reflex-google-auth **0.2.1** on PyPI already requires `httpx2>=2.12.0`, so the remedy
  is upgrading the package; in-place upgrades keep working because httpx stays installed. Context for #7970 (anomaly).
- reflex-chat 0.0.2a1 prints at import: `The form control with id 'Chat_n1' has no name, so its value is not included in
  the form data. Set name='Chat_n1' to submit it; ...` (#7540 compile warning firing inside a third-party package; the
  user cannot fix it in their app). Not driven end-to-end (time).

## #7905 initial_value: 0.11-style app (`q/cvapp`)
`cd q/cvapp && reflex compile` with venv prev / new.
- 0.11.0: rc 0 (the getters run at compile).
- 0.12.0a1: rc 1, raw traceback ending in the READING getter: `cvapp.py line 16, in shout: return self.display_name.upper()`
  `AttributeError: 'NoneType' object has no attribute 'upper'`. No mention of `display_name`'s `initial_value`, #7905,
  or the fix.
- After changing to `initial_value=""`: the next var fails the same way: `@rx.var(initial_value=[]) def posts(self) -> list[str]`
  read by `return self.posts[0]` -> `IndexError: list index out of range` (raw traceback). Here the initial value already has
  the getter's type, so the changelog's first remedy ("give the initial value the getter's type") does not help; only
  "handle it in the reading getter" does. (Guide cluster reported the raw-traceback part for the `.upper()` sample.)

## reflex-examples in-place upgrades (0.11.0 -> 0.12.0a1)
Recipe per app: `UPG_TOOL=pip bash $W/up/bin/build_base_venvs.sh <key>:<app>` then `UPG_TOOL=pip bash $W/up/bin/seq_fd.sh` /
`UPG_TOOL=pip bash $W/up/bin/seq_app.sh <app>` (pip path), or without `UPG_TOOL` for the uv path. Same venv, app dir, `.web`,
`reflex.lock`, db and Chromium profile across base -> up; then cold (`rm -rf .web`). Logs `$W/up/logs/`, package diffs `$W/up/pkg/`, freezes `$W/up/freeze/`.

### form-designer (reflex[db] + reflex-local-auth 0.5.0, forms, db) — pip -U path (22:59-23:02, ran alone)
- base 0.11.0: full 18/0/2 (login auto-redirect anomalies = app behaviour, pre-existing), entry 14/0/1 (React DOM-nesting
  dev console errors, pre-existing); storage probe: no app writes on first load.
- `pip install -U 'reflex[db]==0.12.0a1'` moved ONLY reflex, reflex-base, reflex-components-core (radix stays 0.11.0 etc.);
  httpx 0.29.0 / certifi / httpcore stay installed. pip check clean.
- up (in place): 12/0/1 + entry 14/0/1, no code change needed. `_auth_token` (LocalStorage) kept -> user stays logged in.
  First load writes the new framework keys `reflex:ws://localhost:8490/_event:token` and `..._event:expires_at` to
  sessionStorage (0.12 routing-token design; my storage probe flags them as "changing writes" — expected by design).
- makemigrations after upgrade: no new revision (2 files). prod: 12/0/1, entry 15/0/0, routes `/edit/form/1` `/form/1`
  `/responses/1` 200, `/nope` 404, `/login` 307. cold: 12/0/1, package.json + .web file list identical to in-place.
- package.json base -> up: react-router + @react-router/{node,dev,fs-routes} 8.4.0 -> 8.5.3, `"overrides": {}` ->
  `{"ws": "8.23.0"}` (#8086); new files `.web/.asset-manifest.json`, `utils/event_results.js`, `utils/helpers/array.js`
  (.web reinitialized on upgrade; `reflex.lock/package.json == .web/package.json` every time).
- server-log after upgrade: `Warning: REFLEX_SECRET_KEY is not set; browser sessions reset when reflex run restarts.`,
  `Warning: Unrecognized session signing key. Backend instances may be using different REFLEX_SECRET_KEY values.` on the
  prod and cold restarts (same browser profile; the cause is the restart with a new temporary key — wording already
  reported by the sessions cluster), blocking-handler warnings now say `(from package reflex_local_auth)`.

### nba (pandas + plotly express + gridjs data_table + radix selects/sliders) — pip -U path (23:07-23:09)
- `media.geeksforgeeks.org` is blocked by the sandbox proxy, so the app's CSV is replaced by a synthetic 120-row
  `nba_local.csv` (generator inline in NOTES history; copy `apps/nba_local.csv`). The driver's grid check expects the real
  data's summary and FAILs identically on every phase (data artifact).
- base 13/1/0, up 13/1/0, cold 13/1/0, identical; 0 unexpected console, 0 page errors, 0 bad requests; #7226 plot titles
  pass. No code change needed. pip -U moved only reflex/base/core (Plotly.js stays 3.7.0 via plotly 0.10.0).
- package.json base -> up: same react-router 8.5.3 + ws override; cold identical to in-place.

### upload (rx.upload, react-dropzone, uploaded_files dir) — uv path (23:09-23:10)
- base 21/0/0, up 21/0/0, cold 21/0/0 (driver `drive_upload.py`; its import had to be fixed from `harness` to `harness_b`,
  a fixture bug: `Run` in `harness.py` has no `expected_bad`). 1 bad request per run = the expected aborted `/_upload`.
  No code change needed (uploads now go through the implicit UploadPlugin + session cookie; same-origin dev ports work).
- uv `pip install --prerelease=allow -U reflex==0.12.0a1` moved the whole alpha train AND `redis 8.2.0 -> 8.2.1b2`
  (a redis-py beta: `--prerelease=allow` applies to every package). Without `--prerelease=allow`, uv refuses the pin
  (`hint: reflex-base was requested with a pre-release marker ... try --prerelease=allow`, pre-existing uv semantics);
  `uv pip install --prerelease=allow reflex==0.12.0a1` WITHOUT `-U` moves only reflex/base/core, like pip -U (dry run).

### lorem-stream (background tasks streaming, pause/resume/kill, reload mid-stream, 2nd tab, duplicated tab) — uv path
- base 0.11.0: 18/0/0.
- up / cold first attempt: driver crashed at check J because `drive_lorem.py` read the client token from
  `sessionStorage.token`; 0.12 keeps it under `reflex:<ws url>:token` ("New routing-token and freshness keys are scoped
  to each backend URL", reflex-base changelog). Driver patched (`token()` reads either key); re-run queued as
  `75-lorem-uv-retry` (results below). Note for downstream: any custom JS/e2e test reading `sessionStorage.getItem('token')`
  gets `null` on 0.12, silently.

### #8086 npm overrides (queue job `q/overrides_job.sh`, dev 3484/8484, blank app from `init_probe.sh`)
- 0.11.0 run: `overrides: {}`. In-place upgrades (fd, nba, upload, lorem): `{}` -> `{"ws": "8.23.0"}` in .web and reflex.lock. PASS.
- Contrived: user edits `reflex.lock/package.json` overrides to `{"lodash": "4.17.21"}` without re-locking -> 0.12 stops:
  `The persisted lockfile is out of sync with the recovered package.json. Delete the .../reflex.lock directory and rerun so
  Reflex regenerates it from scratch.` (clear, actionable; bun: "overrides in package.json changed since bun.lock was saved").
- Contrived: overrides = `["bad"]` in reflex.lock -> bun's own error `"overrides" expects a map of package names to versions`
  and the server exits; Reflex's #8086 warning ("Expected overrides ... to be a JSON object") is never printed because the
  frozen install fails first. Anomaly (low): the changelog's "left in place with a warning" is not what a user sees here.
- Root cause confirmed (#7958 on upgraded apps): in a copy of the upgraded app, `cp $SB/envs/new/lib/python3.12/site-packages/reflex/.templates/alembic/env.py alembic/env.py`
  then `reflex db makemigrations --message v2` -> rc 0, the two NULL warnings, Enum server default; migrate rc 0, row
  `(1,'old','B',None,None)`. `reflex db init` on 0.12 refuses to touch an initialized app ("Database is already initialized"),
  so there is no command that refreshes `env.py`; the other 0.12 env.py improvements (drop-table warning, empty-revision skip,
  `load_app(with_pages=...)`) are equally absent from upgraded apps (290-line 0.12 template vs 239-line 0.11 one).

## How to rerun (stranger's recipe)
```bash
export SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa   # any scratch root with envs/{new,prev,driver}
export W=$SB/apps/upgrade REFLEX_TELEMETRY_ENABLED=false
R=/home/user/reflex-testing/prerelease-testing           # repo worktree (read-only use)
cd $SB && SB=$SB W=$W bash $R/fixtures/upgrade/bin/stage.sh          # NOTE: set SB and W in separate statements
cp $R/runs/2026-12-04-v0.12.0a1/upgrade/scripts/staged-fixture-changes/{common.sh,build_base_venvs.sh} $W/up/bin/
cp $R/runs/2026-12-04-v0.12.0a1/upgrade/scripts/staged-fixture-changes/{drive_upload.py,drive_lorem.py} $W/up/scripts/
mkdir -p $W/q && cp -r $R/runs/2026-12-04-v0.12.0a1/upgrade/q/* $W/q/ && mkdir -p $W/q/logs $W/q/run $W/q/out
cp $R/runs/2026-12-04-v0.12.0a1/upgrade/apps/nba_local.csv $W/up/apps/nba/          # media.geeksforgeeks.org is blocked here
# graph venvs
cd $SB && uv --no-config venv -q --seed --python 3.12 $SB/envs/upgrade-pipgraph && $SB/envs/upgrade-pipgraph/bin/python -m pip install 'reflex==0.12.0a1' plotly
cd $SB && uv --no-config venv -q --python 3.12 $SB/envs/upgrade-prevgraph && uv --no-config pip install --python $SB/envs/upgrade-prevgraph/bin/python 'reflex==0.11.0' plotly
cd $SB && uv --no-config venv -q --python 3.12 $SB/envs/upgrade-alphagraph && uv --no-config pip install --python $SB/envs/upgrade-alphagraph/bin/python --prerelease=allow 'reflex==0.12.0a1' 'reflex-components-radix==0.12.0a1' 'reflex-components-sonner==0.10.1a1' 'reflex-components-plotly==0.11.0a1' 'reflex-components-dataeditor==0.10.2a1' 'pydantic<2.15' plotly
# no-server probes
bash $W/q/mig_upgrade.sh prev new; bash $W/q/mig_upgrade.sh new new; bash $W/q/mig_upgrade.sh prev prev
bash $W/q/init_probe.sh prev; bash $W/q/init_probe.sh new
cd $W/q/cvapp && $SB/envs/new/bin/reflex compile            # #7905 (prev: rc 0)
for v in prevgraph pipgraph alphagraph; do (cp -r $W/q/graphapp $W/q/run/gc-$v && cd $W/q/run/gc-$v && QA_GRAPH_TYPED=1 QA_EXPECT_VENV=upgrade-$v $SB/envs/upgrade-$v/bin/reflex compile; echo $v rc=$?); done
# server jobs, one at a time (each sources $W/up/bin/common.sh): graph, hot reload, sessions (Redis 8519), overrides
for j in graph_job hotreload_job sess_job overrides_job; do (export SB W; cd $SB && bash $W/q/$j.sh); done
# example apps
UPG_TOOL=pip bash $W/up/bin/build_base_venvs.sh fd:form-designer && UPG_TOOL=pip bash $W/up/bin/seq_fd.sh
UPG_TOOL=pip bash $W/up/bin/build_base_venvs.sh nba:nba && UPG_TOOL=pip bash $W/up/bin/seq_app.sh nba
bash $W/up/bin/build_base_venvs.sh upload:upload && bash $W/up/bin/seq_app.sh upload
bash $W/up/bin/build_base_venvs.sh lorem-stream:lorem-stream && bash $W/up/bin/seq_app.sh lorem-stream
# installs
SPECS="uv311:uv:3.11:db uv314:uv:3.14:db pip311:pip:3.11:db pip314:pip:3.14:db" bash $W/inst/bin/n001.sh && bash $W/inst/bin/dbcli.sh uv311 uv314 pip311 pip314
```

## #8018 on the pip-resolved graph (sonner 0.10.0): toast.dismiss id injection still live
App `q/toastapp` (handler `dismiss_user` returns `rx.toast.dismiss(self.tid)`, `tid` typed by the user), driver
`q/drive_toast.py`, job `q/toast_job.sh` (dev 3488/8488, venvs upgrade-prevgraph / upgrade-pipgraph / upgrade-alphagraph).
Payload typed into the input: `x' + (window.__qa_pwned = 1) + '` (a statement-style payload `x');...;('` did not run on
any version; the expression form does).
| venv | sonner | injected script ran | plain id `qa-t1` dismisses |
|---|---|---|---|
| 0.11.0 | 0.10.0 | **yes** | yes |
| 0.12.0a1 pip graph (`pip install reflex==0.12.0a1` / `pip install -U` from 0.11) | 0.10.0 | **yes** | yes |
| 0.12.0a1 all-alpha | 0.10.1a1 | no | yes |
So the security fix the train ships (#8018) does not reach a pip user of reflex 0.12, because reflex floors sonner at
`>=0.10.0`. -> part of the PKG-05 ISSUE.

## reflex-local-auth demo (third-party, dev) on 0.12.0a1
`LA_MODES=dev ML_MODES= bash $W/tp/bin/seq_tp.sh upgrade-tp new`: 38 checks, 2 failed = the known `_validate_fields`
pair; 0 differing checks vs `tp/expected/local_auth-dev.json` (a5), 0 console err/warn, 0 tracebacks; 1 failed request =
the benign dev-only vite `/app/routes/_index.jsx?import` ERR_ABORTED on logout. PASS.

## lorem-stream re-run (patched driver): base 18/0/0, up 18/0/0, cold 18/0/0, 0 unexpected console. No code change needed.

## @rx.dynamic (#8079): `q/dynamic_probe.py`
0.12.0a1: `@rx.dynamic has been deprecated. It will be completely removed in 1.0. (apps/upgrade/q/dynamic_probe.py:15)` at
definition; names no replacement and no deprecation version (guide cluster already noted). 0.11.0: no warning.

### github-stats (rx.LocalStorage, recharts, bg task, widget page) — pip -U path (23:18-23:19), `$W/master/gh.sh`
- base 14/0/2, up(persist) 12/0/2, prod 13/0/1, cold 14/0/2 = the a5 record; anomalies pre-existing (widget dark
  appearance, React "value prop without onChange"). LocalStorage users/stats restored across the in-place upgrade.
  Works after the in-place upgrade only because pip -U leaves httpx 0.29.0 installed (see #7970 section: a fresh 0.12
  venv dies with `ModuleNotFoundError: No module named 'httpx'`, reproduced again in `q/gh_writes_job.sh`).
- server log: 0.11.0 base logged `Warning: Attempting to send delta to disconnected client` x70, 0.12.0a1 x1 (#7921).
  ws frames per drive 681 (0.11.0) vs 412 (0.12.0a1).
- First-load storage probe: `setItem ...user_stats_json_rx_state_` written 434 times with the same value in 8 s on
  0.12.0a1; `q/gh_writes_job.sh` shows 441 on 0.11.0 too -> pre-existing (app/bg-task pattern), not a regression.

## Cleanup (23:22)
- Hygiene slip: the 0.12.0a1 backend-only server of the hotreload job (`reflex run --backend-only --backend-port 8476`,
  pgid 27012) survived its job's kill (the pid file held setsid's pid, not the group) and stayed up 23:05-23:21 on my own
  port 8476; killed by process group at 23:21. It served nothing else (no job used 8476).
- All ports 3460-3519 / 8460-8519 free afterwards; Redis 8519 stopped; queue runner stopped; every `.web` and
  `node_modules` under `$W` deleted.

## VERIFICATION (independent)
Independent adversarial verifier, 2026-12-04 ~23:25-23:40. Own work dir `$SB/apps/verify_upgrade/` (apps copied from `upgrade/q`,
`Q=` in the mig scripts repointed there), own venvs `verify-upgrade-pip` (`uv venv --seed` + `pip install 'reflex==0.12.0a1' plotly`),
`verify-upgrade-pipU` (`pip install 'reflex[db]==0.11.0' plotly`, then `pip install -U 'reflex[db]==0.12.0a1'`),
`verify-upgrade-prevplotly` (uv, `reflex==0.11.0 plotly`, no `--prerelease`). Shared `prev`/`new` read-only; reporter's
`upgrade-alphagraph` used read-only for one compile. Ports 4000/9000 only. Evidence: `upgrade/verify/`.

### ISSUE 0 (sibling floors / pip graph) — RECLASSIFIED: release-policy gap, not a regression; severity low
Commands:
```
cd $SB && uv --no-config venv -q --seed --python 3.12 $SB/envs/verify-upgrade-pip && $SB/envs/verify-upgrade-pip/bin/python -m pip install 'reflex==0.12.0a1' plotly
cd $SB && uv --no-config venv -q --seed --python 3.12 $SB/envs/verify-upgrade-pipU && $SB/envs/verify-upgrade-pipU/bin/python -m pip install 'reflex[db]==0.11.0' plotly && $SB/envs/verify-upgrade-pipU/bin/python -m pip install -U 'reflex[db]==0.12.0a1'
uv --no-config pip install --dry-run [-U] --python $SB/envs/verify-upgrade-prevplotly/bin/python --prerelease=allow 'reflex==0.12.0a1'
cd $SB && bash $V/q/vtoast_job.sh          # verify/vtoast_job.sh: toastapp dev 4000/9000 on prev, verify-upgrade-pip, new
for v in verify-upgrade-prevplotly verify-upgrade-pip upgrade-alphagraph; do (cp -r q/graphapp run/gc-$v && cd run/gc-$v && QA_GRAPH_TYPED=1 QA_EXPECT_VENV=$v $SB/envs/$v/bin/reflex compile); done
```
Results (`verify/pip_graphs.txt`, `verify/uv_dryrun.txt`, `verify/vtoast_job.log`, `verify/graph_formB_compile.txt`):
- Reproduced the graph: fresh pip and pip -U from 0.11.0 both move only reflex/reflex-base/reflex-components-core; radix 0.11.0,
  sonner 0.10.0, plotly 0.10.0, dataeditor 0.10.1 stay. uv `--prerelease=allow` without `-U` = same; with `-U` = whole alpha train (+ redis 8.2.1b2).
- toast.dismiss injection: 0.11.0 `injected_script_ran=True`; pip graph `True`; all-alpha (`new`, sonner 0.10.1a1) `False`. Plain id dismisses on all three.
  Source: sonner 0.10.0 `toast.py:378` `dismiss = f"{toast_ref}.dismiss('{id}')"`; 0.10.1a1 builds `dismiss.call(id)`.
- Form B TypedDict compile: 0.11.0 rc 1 (same `EventHandlerValueError: Form field mismatch ... S.submit_b`), pip graph rc 1, all-alpha rc 0.
- **Not a regression**: every symptom (injection, form B, toast styles, Plotly.js 3.7.0) is identical on 0.11.0; the pip graph
  behaves exactly like 0.11.0. The 0.12 sibling fixes just do not arrive.
- **"Fresh pip users" is alpha-only**: pip skips pre-release siblings unless a specifier names one (`core>=0.12.0a1` does, so
  core moves). Once the finals ship, a fresh `pip install reflex` takes the newest final of every sibling. What stays true after
  the final: `pip install -U reflex` (pip's only-if-needed strategy), and `uv pip install reflex==X` without `-U`, keep the
  0.11-era siblings, because `pyproject.toml:38-47` at v0.12.0a1 keeps the same floors as 0.11.0 (radix>=0.11.0, sonner>=0.10.0,
  plotly>=0.10.0, dataeditor>=0.10.1). That matches the repo's floor policy (floors move only when reflex NEEDS a sibling change),
  and the pip graph works, so nothing is broken. The one actionable piece is the #8018 security fix: raising reflex's floor to
  `reflex-components-sonner>=0.10.1` (the final) makes `pip install -U reflex` pick it up. Not getting Plotly.js 4 (a breaking
  change in plotly 0.11) on pip -U is arguably desirable, not a defect.

### ISSUE 1 (#7958 does not reach apps initialized on 0.11) — NARROWED; severity low-medium; regression no
Commands: `bash $V/q/mig_upgrade.sh prev new`, `... new new`, `... prev prev`; then in `run/migup-prev-new`: `reflex db init`
(env.py present), `mv alembic/env.py alembic/env.py.qa-moved && reflex db init`, `reflex db makemigrations --message v2`,
`reflex db migrate`; legacy control: copy of `migup-prev-prev` with alembic's stock `templates/generic/env.py` as `alembic/env.py`,
then 0.12 `reflex db makemigrations --message v2`.
- Reproduced: prev->new rc 1 with the same `CompileError ... <Status.B: 'b'> with datatype NULL` + traceback, no hint; env.py sha
  unchanged (`f501293b...`); new/new rc 0 (Enum server default, two NULL warnings, row `(1,'old','B',None,None)`); prev/prev rc 1.
- Root cause: the fix lives only in the per-app template (`reflex/.templates/alembic/env.py:128` `add_column_with_server_default`,
  typed literal at :164). `reflex/utils/migrations.py:261` `env_kind()` returns "template" for any env.py carrying the version-less
  `TEMPLATE_MARKER` (:39), and `update_legacy_env()` (:287/:296) replaces only "legacy" (stock alembic) files. So a pre-0.11 stock
  env.py IS auto-replaced by 0.12 and gets the fix (verified: `Info: Updated env.py ...`, makemigrations rc 0), while an env.py
  written by the 0.11.x template (i.e. every DB app that ran any `reflex db` command on 0.11) is treated as current and never refreshed.
- Corrections to the claim: (a) a command DOES refresh it: `mv alembic/env.py <aside> && reflex db init` -> `Created .../alembic/env.py
  from the template. Existing revisions are kept.`, then makemigrations v2 rc 0 and migrate rc 0 (`verify/mig_workaround_and_legacy.txt`).
  That path is documented in `docs/database/overview.md` ("To adopt the current template, move your env.py aside and run reflex db
  init"), though only for hand-edited files, and the #7958 changelog line says nothing about it. (b) The 0.11 -> 0.12 template diff is
  ONLY the #7958 add-column code (77 changed lines); the drop-table warning, empty-revision skip and `load_app(with_pages=...)` are
  already in the 0.11 template, so nothing else is missing from upgraded apps.
- Side note: `reflex db init` on an initialized app logs `Database is already initialized` as an error but exits rc 0.

### ISSUE 2 (#7905 compile failure / IndexError) — RECLASSIFIED: intended, documented breaking change; changelog wording only; severity low; regression no
Commands: `cd run/cv-<v> && $SB/envs/<v>/bin/reflex compile` for prev/new; then `initial_value=""` on new; then guarded getter
`self.posts[0] if self.posts else ""` on new; baseline `run/cvraise-prev` (`verify/cvraise_baseline_app.py`: a getter that does
`self.posts[0]` on an empty list, no initial_value) on prev.
- Reproduced: prev rc 0; new rc 1 `AttributeError: 'NoneType' object has no attribute 'upper'` at `cvapp.py:16 in shout`;
  with `initial_value=""` rc 1 `IndexError` at `first_post: return self.posts[0]`; guarded getter rc 0.
- Not a code defect: the root CHANGELOG lists exactly this under Breaking Changes (#7905: "A getter that calls self.name.upper() on
  @rx.var(initial_value=None) ... now fails to compile"), and `docs/vars/computed_vars.md` states the general rule: "Its getter must
  accept the initial value". The IndexError case follows that rule; only the changelog's first remedy ("give the initial value the
  getter's type") is incomplete wording for containers.
- The raw traceback is pre-existing error shape: on 0.11.0 any computed-var getter that raises during compile gives the same raw
  traceback ending in the getter (`verify/cv_prev_raising_getter_baseline.txt`). Code path: `reflex/compiler/utils.py:242`
  `state(...).dict(initial=True)` -> `reflex_base/vars/base.py:3162` (deepcopy of initial_value) / reading getter via `:3164`.
  A nicer error naming the var whose initial value was substituted would be an enhancement, already reported by the guide cluster.

Cleanup: all servers stopped by process group; ports 4000-4019 / 9000-9019 free; `.web` dirs under `$SB/apps/verify_upgrade` deleted.
