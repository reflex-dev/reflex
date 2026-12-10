# findings_a2 — 0.12.0a2 re-verification of a1 findings 004, 006, 010-019 + #8030 compile GC + logging (#8115/#8117/#8160)

Agent cluster `findings_a2`. Ports FE 3220-3239 / BE 8220-8239 (Redis on 8239).

```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
SB2=$SB/a2
A1=/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/findings_a2
W=$SB2/apps/findings_a2          # work dir (copies of a1 apps/scripts)
```
Venvs: `$SB2/envs/new` (0.12.0a2, under test), `$SB2/envs/ctrl-0.12.0a1` (a1 control), `$SB2/envs/prev` (0.11.0).
Own venvs (built by me):
- `$SB2/envs/findings_a2-pipU`: `uv --no-config venv --seed --python 3.12 ...; pip install 'reflex[db]==0.11.0'; pip install -U 'reflex[db]==0.12.0a2'`
- `$SB2/envs/findings_a2-dotenv-new`: `uv pip install --prerelease=allow --only-binary :all: -r <freeze of $SB2/envs/new> python-dotenv`

All reflex commands run with `REFLEX_TELEMETRY_ENABLED=false`, servers via `$SB/bin/srv_start.sh` / `srv_stop.sh` (own process group).

## FINDING-010 (mixin warning via deprecated console.warn) — still-broken
`cd $SB && EXPECT_VENV=<venv> $SB2/envs/<venv>/bin/python -I $W/probes/p_mixins2.py` (probe copied verbatim from `$A1/bgstate/probes/`; copy in `probes/`).
- ctrl-0.12.0a1: first line `console.warn has been deprecated in version 0.9.9. use logger.warning(msg) on logging.getLogger(__name__) instead. It will be completely removed in 1.0. (a2/apps/findings_a2/probes/p_mixins2.py:72)` then `Warning: The var `count` in __main__.Ch2 is declared as int by __main__.Par2, but the mixin __main__.MS2 types it as str ...`
- a2 (new): byte-identical first two messages. Still broken.
- 0.11.0: no warning at all (type check is new). Outputs: `out/f010_p_mixins2.{ctrl-0.12.0a1,new,prev}.txt`.

## FINDING-012 (BaseVarShadowsInheritedVarError says 0.11.0) — still-broken
`cd $SB && $SB2/envs/<venv>/bin/python -I $W/probes/probe_static.py`
- ctrl a1 and a2: `BaseVarShadowsInheritedVarError has been deprecated in version 0.11.0. Nothing raises it: a substate may redeclare an inherited var. It will be completely removed in 1.0. (a2/apps/findings_a2/probes/probe_static.py:30)` — identical on a2.
- 0.11.0: no deprecation line (probe later fails at `reflex_base.session` import, rc 1, expected: module new in 0.12). Outputs `out/f012_probe_static.*.txt`.

## FINDING-016 (sibling floors, toast.dismiss injection, form-field warning under radix skew) — fixed
Graphs: control `$SB/envs/upgrade-pipgraph` (a1 pip graph: reflex 0.12.0a1, radix 0.11.0, sonner 0.10.0, plotly 7.2.0) and
`$SB/envs/pip-upgrade` (same a1 graph, no plotly). a2: my own `$SB2/envs/findings_a2-pipU` (pip 0.11.0 then `pip install -U 'reflex[db]==0.12.0a2'`, then `pip install plotly`):
reflex/base 0.12.0a2, core/radix 0.12.0a1, sonner 0.10.1a1, plotly-comp 0.11.0a1, dataeditor 0.10.2a1, lucide 1.1.3a1 — the whole train (identical to the orchestrator's `$SB2/envs/pip-upgrade`).
Apps copied to `f016/` (toastapp, graphapp from `$A1/upgrade/q/`, bmapp + drive.js from `/mnt/project-files/qa-0.12.0a1/form_field_warning/`).
- graphapp `cd <copy> && QA_GRAPH_TYPED=1 reflex compile`: ctrl rc=1 `EventHandlerValueError: Form field mismatch for on_submit handler `S.submit_b``; a2 rc=0. Logs `f016/graph-{ctrl,a2}.compile.log`.
- bmapp `reflex compile`: ctrl prints `Warning: The form control with id 'BookmarkEditorTitle' has no `name`, so its value is not included in the form data...`; a2 pip graph prints no such warning. Logs `f016/bm-{ctrl,a2}.compile.log`.
- toastapp dev on 3220/8220 (`$SB/bin/srv_start.sh <venv> <copy> <log> http://localhost:3220/ -- run --frontend-port 3220 --backend-port 8220`, then `$SB2/envs/driver/bin/python f016/drive_toast.py http://localhost:3220/ toast-<tag>`):
  ctrl `injected_script_ran=True plain_id_dismissed=True`; a2 `injected_script_ran=False plain_id_dismissed=True`.
- Benign: `reflex compile` on a fresh (uninitialized) app prints the SitemapPlugin "enabled by default" warning twice (before and after init) — same on a1.

## FINDING-018 (#7905 raw traceback; initial_value=[] IndexError) — still-broken (unchanged, by design)
App `f018/cvapp` (copy of `$A1/upgrade/q/cvapp`). `cp -r f018/cvapp <copy>; cd <copy> && REFLEX_TELEMETRY_ENABLED=false $SB2/envs/<venv>/bin/reflex compile`
- ctrl a1: rc=1, 79-line traceback ending `cvapp.py", line 16, in shout` / `AttributeError: 'NoneType' object has no attribute 'upper'`.
- a2: rc=1, identical (only reflex.py/app.py line numbers moved: reflex.py:945->959, app.py:2300->2341).
- variant `initial_value=""` (sed on the decorator): a1 and a2 rc=1 `IndexError: list index out of range` at `first_post: return self.posts[0]`.
- 0.11.0: rc=0. Logs `f018/cv-*.log`, `f018/cv2-*.log`.
- Also serves as the #8030 "compile that raises still reports the error and exits non-zero" check for a getter error (see #8030 section).

## FINDING-017 (#7958 fix never reaches a 0.11-template alembic/env.py) — still-broken
`bash $W/f017/mig_upgrade.sh <base> <up>` (copy of `$A1/upgrade/q/mig_upgrade.sh`, venv root changed to `$SB2/envs`; app `f017/mig`).
- `prev ctrl-0.12.0a1`: makemigrations v2 rc=1 `sqlalchemy.exc.CompileError: No literal value renderer is available for literal value "<Status.B: 'b'>" with datatype NULL`; env.py sha f501293b54cdc3d2 unchanged.
- `prev new` (a2): identical, rc=1, env.py sha unchanged f501293b54cdc3d2.
- `new new`: rc=0, `status` added with `server_default=sa.text("'B'")`, row `(1, 'old', 'B', None, None)`.
Outputs `f017/mig_prev_ctrl-0.12.0a1.txt`, `f017/mig_prev_new.txt`, `f017/mig_new_new.txt`.
Side note (same as a1): after the failed makemigrations, `reflex db migrate` returns rc 0 (nothing to apply) — the failure is easy to miss in a script that only checks the last command.

## FINDING-019 (core sdist rebuild loses core/upload.pyi) — still-broken (core not re-released)
PyPI: reflex-components-core newest is still 0.12.0a1 (wheel + sdist uploaded 2026-12-04T20:46); no a2.
`UV_CACHE_DIR=$W/f019/uvcache uv --no-config pip install --python $SB2/envs/findings_a2-sdistcore/bin/python --prerelease=allow --no-binary reflex-components-core 'reflex-components-core==0.12.0a1' 'reflex-base==0.12.0a2'`
(build env: hatch-reflex-pyi 0.10.0) -> 35 `.pyi` under reflex_components_core, `core/upload.pyi` missing (only `_upload.py`, `upload.py`); the published wheel in `$SB2/envs/new` has 36. Log `f019/sdist.log`.

## FINDING-004 (#7144: `load_dotenv()` REFLEX_* ignored) — still-broken (intended), a2 adds NO warning
App `f004/denv` (copy of `$A1/guide/apps/denv`, `.env` Redis port changed to 8239) + `f004/drive_denv.py`. Redis: `redis-server --port 8239 --save '' --appendonly no`.
Venvs: ctrl `$SB/envs/dotenv-new` (a1 + python-dotenv), a2 `$SB2/envs/findings_a2-dotenv-new` (freeze of `$SB2/envs/new` + python-dotenv 1.2.4), prev `$SB/envs/dotenv-prev`.
`$SB/bin/srv_start.sh <venv> <copy> <log> http://localhost:3221/ -- run --frontend-port 3221 --backend-port 8221`, then `$SB2/envs/driver/bin/python -I f004/drive_denv.py http://localhost:3221/`.
- ctrl a1 dev: `env_REFLEX_DB_URL=sqlite:///from_dotenv.db`, `env_REFLEX_REDIS_URL=redis://localhost:8239`, `cfg_db_url=null`, `cfg_redis_url=null`, `db_session="ValueError: No database url configured"`, `state_manager=StateManagerDisk`, no db file.
- a2 dev: byte-identical result. Server log normalized-diff vs a1: no new warning or info line (only traceback line numbers of the blocking-detector report differ). APPMOD line in both CLI and worker process: env set, config None.
- 0.11.0 dev: `cfg_db_url=sqlite:///from_dotenv.db`, `cfg_redis_url=redis://localhost:8239`, `db_session=ok`, `StateManagerRedis`, `from_dotenv.db` created.
- Prod not re-run (a1 showed dev and prod identical; the a1->a2 diff touches no config loading).
- Benign/adjacent: the blocking-event-loop detector (`Event handler S.probe is blocking the event loop ... while importing reflex.model`) prints a stack; on a2 the sampled stack ends inside the detector's own GC callback `reflex_base/event/processor/blocking.py:142 _time_collection` (a1's sample ended in importlib). blocking.py is identical in a1 and a2: sampling artifact. Logs `f004/denv-*.dev.log`, driver output `f004/denv-*.dev.drive.txt`.

## FINDING-006 (#7870 call_script scope) — still-broken (docs only; unchanged)
App `f006/sapp` = `$A1/streams/sapp` + an appended `/mini` page matching `v_mini.py` (`#mini_ready`, `.mini_out` foreach; the a1 `verify/mini_page.py` used other ids). Scripts `f006/scripts/` (t4_scope.py, qa_lib.py, scope_names.json, v_mini.py from `$A1/streams/`).
`$SB/bin/srv_start.sh $SB2/envs/<v> <copy> <log> http://localhost:3222/ -- run --frontend-port 3222 --backend-port 8222`; `cd f006/scripts && $SB2/envs/driver/bin/python t4_scope.py http://localhost:3222 <out.json>`; `... v_mini.py http://localhost:3222`.
- ctrl a1: `defined: 54 of 172`; env.EVENT / getBackendURL / new Cookies() / io / event_queue / useEffect / eventLoop / uploadFiles -> `ReferenceError: <name> is not defined`.
- a2: `defined: 54 of 172`; t4 JSON byte-identical to a1. /mini: env, cookies, io, useEffect -> console `[log] _call_script ReferenceError: ...`, no callback; `event.name` -> `undefined`; `event` -> `[object PointerEvent]|PointerEvent`; `token` -> `string`.
- 0.11.0: `defined: 125 of 172`; env.EVENT -> `ws://localhost:8222/_event`; `event.name` -> `_call_script`.
- Docs at tag v0.12.0a2: still only reflex-base CHANGELOG.md:92 under Performance; no Breaking Changes line in root or base; `event` meaning change undocumented.
Outputs `f006/t4_*.json|out`, `f006/v_mini_*.txt`.

## FINDING-011 (ImmutableStateError hint wrong for an rx.get_state result under Redis) — still-broken
App `f011/bgapp` = `$A1/bgstate/src/bgapp` patched with `f011/verify_patch.py` (result == `$A1/bgstate/verify/bgapp.verify-new.py`); driver `f011/verify_drive.py`.
Redis on 8239. Prod, single port 3223, 2 granian workers:
`cd $SB && GRANIAN_WORKERS=2 REFLEX_REDIS_URL=redis://localhost:8239 REFLEX_API_URL=http://localhost:3223 REFLEX_SECRET_KEY=qa-<64 hex> EXPECT_VENV=<v> $SB/bin/srv_start.sh $SB2/envs/<v> <copy> <log> http://localhost:3223/ -- run --env prod --frontend-port 3223 --backend-port 3223`
then `cd $SB && $SB2/envs/driver/bin/python -I f011/verify_drive.py http://localhost:3223 <out.json>`.
- ctrl a1 (positive control reproduces): `V0 same token: rx.get_state is self.get_state -> False`; `VA hint `async with self` then write rx.get_state(own token) result: ImmutableStateError: Other is read-only outside of the event that holds its lock. Use `async with self` to modify state.`; `VA `async with s`: ok`.
- a2: identical lines (whole get_state_flow and verify_hint arrays equal). Only console error: one 404 `Failed to load resource` (favicon, benign); no failed requests.
Outputs `f011/verify-prod-redis-{ctrl-0.12.0a1,new}.json`.

## FINDING-013 / 014 / 015 (forms_upload, all pre-existing) — still-broken on a2, identical to a1
Work dir `fu/` (apps fxnoid, upapp, wrapapp + drivers from `$A1/forms_upload/{apps,verify,scripts}`); `cd fu && head -c 1000 /dev/urandom > files/a.bin && head -c 3000000 /dev/urandom > files/big3.bin`; `./cpapp.sh <app> <copy>` per version.
- **013** `srv_start.sh $SB2/envs/<v> fu/fxnoid_<v> <log> http://localhost:3224/ -- run --frontend-port 3224 --backend-port 8224 --loglevel debug`; `$SB2/envs/driver/bin/python fu/drive_fxnoid.py http://localhost:3224/ <out.json> fu/files/a.bin fu/files/big3.bin`.
  a1 and a2 identical: name-only and id==name file inputs deliver `<bytes len=1000>`; the 3 MB submit never reaches the handler (count stays 2), the websocket closes and reopens at ~30 s, nothing in console or the debug server log; the next small submit works (count 3). Outputs `fu/out/fxnoid_{ctrl-0.12.0a1,new}.json`.
- **014** `srv_start.sh ... fu/upapp_<v> ... -- run --frontend-port 3224 --backend-port 8224`; `$SB2/envs/driver/bin/python fu/empty_filename_variants.py http://localhost:3224 http://localhost:8224 <out.json>`.
  a1 and a2 identical: httpx `('', b'hello')` -> 500; raw `filename=""` -> 200; raw no filename param -> 500; `filename="x.txt"` -> 200. Server log `UploadValueError: Uploaded file is not an UploadFile.hello`. Outputs `fu/out/empty_variants_*.json`.
- **015** `WRAP_MODE=<wrap|memo> REFLEX_API_URL=http://localhost:8225 srv_start.sh $SB2/envs/<v> fu/wrap_<m>_<v> <log> http://localhost:8225/ping -- run --env prod --backend-only --backend-port 8225`; `curl --noproxy '*' -s -o /dev/null -w '%{http_code}' -X POST localhost:8225/_upload`.
  a1 and a2: wrap -> 404, no `upload_is_used` marker; memo -> 400 (served), marker `.web/backend/upload_is_used` written.

## #8030 (compile defers full GC; compile/export skip exit collections) — pass
Generator `gc/gen_bigapp.py <dir> <n_pages> [--bad]` (system `python3 -I`, text only): per page its own State subclass (vars, computed var, list for nested `rx.foreach`, `rx.cond`), an `@rx.memo` component with typed `rx.Var` params, a `rx.ComponentState` (`Counter.create`), a radix table; every 10th page is a dynamic route `/d<i>/[pid]` that reads `P<i>.pid`. `gc/timev.py` stands in for `/usr/bin/time -v` (not installed): wall, CPU and `ru_maxrss` of the child tree.
Commands (per venv `<v>` in new, ctrl-0.12.0a1; copies `gc/big-<v>`, `gc/big600-<v>`):
`cd <copy> && REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=<v> python3 -I gc/timev.py <out.time> -- $SB2/envs/<v>/bin/reflex compile`, same with `reflex export` (zip).
| app | run | a2 wall / in-process "compiled in" / peak RSS | a1 wall / "compiled in" / peak RSS |
|---|---|---|---|
| 160 pages | warm #2 | 3.50 s / 3.158 s / 127.8 MB | 5.43 s / 3.561 s / 126.9 MB |
| 160 pages | warm #3 | 3.57 s / 3.221 s / 127.4 MB | 5.61 s / 3.852 s / 127.0 MB |
| 600 pages | #1 (incl. init) | 13.89 s / 13.334 s / 343.4 MB | 22.59 s / 16.590 s / 342.2 MB |
| 600 pages | #2 | 13.34 s / 12.987 s / 310.7 MB | 21.52 s / 15.763 s / 309.7 MB |
| 160 pages export | #1 | 10.75 s / 556 MB (incl. vite) | 11.98 s / 551 MB |
So a1 spends ~1.9 s (160 p) / ~5.8 s (600 p) after "compiled successfully" collecting at exit; a2 ~0.35 s. Compile itself ~10-18 % faster. Peak RSS unchanged. (Shared 4-CPU box; another agent was running; single runs, noise ~±0.5 s.)
- Output identity: compiled `.web/app` trees a1 vs a2 identical (`diff -r -q`, 162 route files). Exported `frontend.zip`: 926 files each, identical listing modulo vite content hashes; after stripping hashes (`gc/norm_tree.py`) only `assets/reflex-env-*.js` (`REFLEX_VERSION:0.12.0a2` vs `0.12.0a1`) and the manifest's `version` hash differ. `backend.zip`: only `requirements.txt` (version pin) differs.
- Bad component (`gen_bigapp.py ... 160 --bad`: `rx.foreach(P1.n, rx.text)` over an int): a2, a1 and 0.11.0 `reflex compile` all rc=1 with the same 51-line output ending `ForeachVarError: Could not foreach over var ... of type <class 'int'>` / `Happened while evaluating page 'broken'`; a2 `reflex export` on it rc=1, same error, no zip written. FINDING-018's getter error also exits rc=1 identically on a1/a2.
- Dev hot-reload loop (`gc/hotreload_drive.py`, big app + `gc/gcinfo_page.py` appended: a `/gcinfo` page whose on_load reports the backend worker's `gc.get_threshold()`, `gc.get_freeze_count()`, VmRSS): dev 3225/8225, 5 appends to `bigapp.py` (each reload gives a new worker pid; /p5 and /p7 render before/after).
  a2: worker RSS 73 MB (round 0) then 143 MB flat for rounds 1-5; thresholds `[700, 10, 10]` (restored) every round; process-group total 773 -> 835 -> 574-579 MB (node/vite drops after first HMR), no growth, no console errors.
  a1: identical shape (74 -> 143 MB flat; group 732 -> 563-568 MB).
- Benign (pre-existing, intended): the dev backend worker reports `gc.get_freeze_count()` ~84 400 on BOTH a1 and a2. Source: `reflex/utils/exec.py:1131` freezes the heap before forking workers (copy-on-write; same code in 0.11.0 exec.py:1102) and `exec.py:547` in prod; `_skip_exit_collections` (reflex.py:930) only runs in compile/export. Not a finding.
- Not tested: CPython 3.14.0-3.14.4 (incremental GC branch `_INCREMENTAL_GC`): only 3.14.6 is available here.

## Logging #8115 / #8117 / #8160 — terminal and --json pass; one LOW issue (L-1)
App `log/logapp` (dev, FE 3226 / BE 8226): module does `logging.basicConfig(filename=<out>/root.log, level=DEBUG)`, gives `myapp` a DEBUG FileHandler (`myapp.log`) and adds the user's FileHandler to the `reflex` logger (`user_reflex.log`, level from `LOGAPP_RH_LEVEL`). Button `#emit` logs debug/info/warning/error on `myapp` (extra order_id) and on `reflex.userplugin` (extras order_id, a non-JSON `obj`, and spoofed `level`/`logger`/`timestamp`/`pid`), and shows the worker's reflex logger level/handlers. Variant `log/logapp_rxcfg`: same app, plus a DEBUG-level FileHandler on `reflex` attached in `rxconfig.py` (`user_reflex_cfg.log`).
Run: `bash log/run_log.sh <venv> <tag> <NOTSET|DEBUG> -- <reflex run args>` (start, `log/drive_log.py` in Chromium, stop, `log/summarize_log.py`); `LOGAPP_SRC=logapp_rxcfg bash log/run_log.sh ...` for the variant. Full matrix output `log/matrix.txt`, per-run dirs `log/out/<venv>/<tag>/` (terminal.log, myapp.log, user_reflex.log, root.log).
Results, a2 vs a1 vs 0.11.0 (all identical unless stated):
- `--loglevel warning`: terminal shows only RXPLUG-WARNING/ERROR (+ a2/a1's extra `REFLEX_SECRET_KEY is not set` warning); `--loglevel info` adds RXPLUG-INFO; `--loglevel debug` adds RXPLUG-DEBUG and ~46 `Debug:` lines (0.11: 45). No record below the CLI level on the terminal.
- `--json --loglevel info`: every line valid JSON (a2 15, a1 15, 0.11 6), 0 non-JSON lines. a2 `reflex.userplugin` keys `[level, location, logger, message, obj, order_id, pid, timestamp]` — extras included, `obj` rendered via str (`"<Obj not-json>"`), spoofed `level/logger/timestamp/pid` extras lose to the canonical keys. a1/0.11: canonical keys only. Granian (`_granian`, `_granian.serve`) lines: canonical keys only on a2 and a1 (0.11 prints no granian lines). `reflex.console` lines have no `location` key (all versions).
- Benign, pre-existing (all versions): at `--loglevel warning --json` two `"level": "info"` lines still appear (`App running at: ...`, `Backend running at: ...` from `reflex.console`) — the startup banner bypasses the level.
- `myapp` logger + root basicConfig: identical on all versions in every mode (myapp.log 6 lines incl. MYAPP-DEBUG, root.log 11 lines; no reflex records reach root.log: propagation cut as before). No duplicates.
- User handler on `reflex` attached in the APP MODULE: NOTSET or DEBUG level -> receives exactly CLI-level+ records on a2, a1 and 0.11 (`user_reflex.log` 3 lines at info, 2 at warning). The worker's reflex logger level stays at the CLI level (the min() runs before the app module is imported).
- **L-1** User DEBUG handler attached in `rxconfig.py` (`LOGAPP_SRC=logapp_rxcfg bash log/run_log.sh <v> rxcfg-info NOTSET -- --loglevel info`):
  a2: worker reports `reflex=DEBUG eff=DEBUG handlers=[('RichConsoleHandler','INFO'),('FileHandler','DEBUG'),('FileHandler','NOTSET')]`; `user_reflex_cfg.log` 149 lines (95 reflex DEBUG + 7 reflex_base DEBUG) and the app module's NOTSET handler `user_reflex.log` 90 lines (52 DEBUG, incl. RXPLUG-DEBUG). Terminal unchanged (no Debug lines).
  a1: `reflex=INFO`; user_reflex_cfg.log 7 lines, user_reflex.log 3 lines, no DEBUG. 0.11.0: `reflex=INFO`; 6 and 3 lines, no DEBUG.
  So on a2 one handler's own level (set where reflex can see it at configure time) lowers the shared `reflex` logger for the whole process: every other handler on it that has no level of its own (the default for `addHandler(FileHandler(...))`) silently starts receiving DEBUG records, and the same handler attached one file later (app module) gets nothing below the CLI level. The changelog line describes the first effect for the otel bridge only. Evidence `log/out/{new,ctrl-0.12.0a1,prev}/rxcfg-info/`.

## Reproducing from this directory
Scripts hardcode the work dir `W=$SB2/apps/findings_a2` (e.g. `log/run_log.sh`, `f017/mig_upgrade.sh`). Rebuild it with
`mkdir -p $W && cp -r $DEST/* $W/` (then `cd $W/fu && head -c 1000 /dev/urandom > files/a.bin && head -c 3000000 /dev/urandom > files/big3.bin` after `mkdir -p $W/fu/files`), and for `gc/`: `python3 -I $W/gc/gen_bigapp.py $W/gc/bigapp 160` (and `bigapp600 600`, `bigappbad 160 --bad`).
Venvs `$SB2/envs/findings_a2-pipU`, `findings_a2-dotenv-new`, `findings_a2-sdistcore` are recipes in the header.

## Cleanup
All servers were started with `$SB/bin/srv_start.sh` and stopped with `srv_stop.sh <pgid>` right after each driver; Redis on 8239 shut down (`redis-cli -p 8239 shutdown nosave`); ports 3220-3226 / 8220-8226 / 8239 verified free at the end. `.web` dirs, unzipped exports and the sdist uv cache deleted from `$W`.

## VERIFICATION (independent)
Verifier for `findings_a2`, 2026-12-08. Own work dir `VV=$SB2/apps/verify_findings_a2` (copies of `log/` and `f016/` from this directory; none of the reporter's processes or `.web` dirs reused). Ports FE 3960-3963 / BE 8960-8961 (prod single-port 3962/3963), all verified free before and after. Evidence in `verify/` (here).

### L-1 / ISSUE 0 (DEBUG handler on `reflex` attached in rxconfig.py lowers the logger; NOTSET handlers get DEBUG): reclassified, intended and documented #8115 behavior; low, docs-only
Commands (runner = `run_log.sh` with W -> `$VV/log` and ports 3226/8226 -> 3960/8960, copy at `verify/log/vrun_log.sh`):
```
cd /tmp && LOGAPP_SRC=logapp_rxcfg bash $VV/log/vrun_log.sh <new|ctrl-0.12.0a1|prev> rxcfg-info NOTSET -- --loglevel info
cd /tmp && REFLEX_ENABLE_FULL_LOGGING=true REFLEX_LOG_FILE=$VV/log/full-<v>.log bash $VV/log/vrun_log.sh <prev|new> fulllog-info NOTSET -- --loglevel info
cd /tmp && bash $VV/log/vrun_log.sh new appmod-debug-info DEBUG -- --loglevel info
# prod: same app, `run --env prod --frontend-port 3963 --backend-port 3963 --loglevel info`, REFLEX_API_URL=http://localhost:3963
```
Results (`verify/log/verify_summary.txt`, `verify/log/out/<v>/<tag>/`):
- Reproduced exactly. a2 dev: `reflex=DEBUG eff=DEBUG`, `user_reflex_cfg.log` 149 lines (95 reflex DEBUG + 7 reflex_base DEBUG), NOTSET `user_reflex.log` 90 lines (52 DEBUG incl. RXPLUG-DEBUG), terminal unchanged. a1: `reflex=INFO`, 7/3 lines. 0.11.0: `reflex=INFO`, 6/3 lines. a2 prod: same (`reflex=DEBUG`, NOTSET log 99 lines, 55 DEBUG). Not mode-specific.
- It is the documented feature, not a defect. The a2 reflex-base changelog says "the `reflex` logger passes the lowest level any of its handlers sets, while the terminal sink filters at the CLI log level itself", and `docs/api-reference/observability.md` (v0.12.0a2, lines ~146-149) says "the CLI lowers the `reflex` logger to whichever of the two levels is lower". When a logger passes DEBUG, a handler with no level gets DEBUG: that is how stdlib logging works for a handler that sets no level. To keep a handler at INFO, give it level INFO.
- The NOTSET side effect predates a2. On **0.11.0** with `REFLEX_ENABLE_FULL_LOGGING=true` (app-module NOTSET handler, `--loglevel info`) the worker reports `reflex=DEBUG` and the user's NOTSET `user_reflex.log` gets 98 lines (52 reflex DEBUG + 6 reflex_base DEBUG, incl. RXPLUG-DEBUG). a2 does the same (86 lines, 50 DEBUG). The cause has been in the code since 0.11: `log.py` sets the logger to DEBUG under full logging. What a2 adds is a second trigger, a leveled handler that is present when `configure()` runs.
- Where the handler is attached decides whether it counts (confirmed): a DEBUG handler attached in the app module leaves a2 at `reflex=INFO`, and the handler receives only 3 INFO+ lines. `configure()` computes the min() once (`packages/reflex-base/src/reflex_base/utils/log.py:752-757` @ v0.12.0a2). `ensure_configured()` (log.py:763-782, called from `config.py:482`) re-runs it only when the json, full-logging or sink state changes. A handler added later never lowers the logger. The shipped bridge does not depend on this timing: `reflex_otel/instrumentor.py:287-288` (v0.12.0a2 tree, not yet in reflex-otel 0.2.1 on PyPI) lowers the logger itself when it attaches. Only a user's own leveled handler depends on attach time.
- Verdict: reclassified, from a regression to a documentation gap (low). The changelog line "a handler attached with a lower level of its own ... receives records the terminal does not print" holds only for a handler attached before the CLI or worker configures logging (rxconfig.py) or one that lowers the logger itself. The changelog does not say that the lowered level also reaches the logger's handlers that set no level. Suggested wording only. No code change is needed for release.

### FINDING-016 (sibling floors; toast.dismiss injection; false form-field warning under radix skew): fix-holds
Positive control first, `$SB/envs/upgrade-pipgraph` (a1 pip graph: core 0.12.0a1, radix 0.11.0, sonner 0.10.0):
```
cd $VV/f016/v/graphapp-ctrl && REFLEX_TELEMETRY_ENABLED=false QA_GRAPH_TYPED=1 $SB/envs/upgrade-pipgraph/bin/reflex compile   # rc=1, EventHandlerValueError: Form field mismatch for on_submit handler `S.submit_b`
cd $VV/f016/v/bmapp-ctrl && REFLEX_TELEMETRY_ENABLED=false $SB/envs/upgrade-pipgraph/bin/reflex compile                        # rc=0, 1x "has no `name`" warning
$SB/bin/srv_start.sh $SB/envs/upgrade-pipgraph $VV/f016/v/toastapp-ctrl <log> http://localhost:3961/ -- run --frontend-port 3961 --backend-port 8961
NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python $VV/f016/drive_toast.py http://localhost:3961/ toast-ctrl-verify            # injected_script_ran=True plain_id_dismissed=True
```
a2, on my own fresh pip graph `$SB2/envs/verify_findings_a2-pipU` (`uv --no-config venv --seed --python 3.12`; `pip install 'reflex[db]==0.11.0'`; `pip install -U 'reflex[db]==0.12.0a2'`; then `pip install plotly` for graphapp). It resolves the whole train: reflex/base 0.12.0a2, core/radix 0.12.0a1, sonner 0.10.1a1, plotly-comp 0.11.0a1, code 0.11.1a1, and so on (`verify/f016/venv-build.log`).
- graphapp `QA_GRAPH_TYPED=1 reflex compile`: rc=0, "App compiled successfully". bmapp `reflex compile`: 0 "has no `name`" warnings.
- toastapp dev 3961/8961: `injected_script_ran=False plain_id_dismissed=True`.
- Bypass, prod (`run --env prod`, port 3962) with 7 quoting payloads (`'`, `"`, `\'`, backtick/`${}`, U+2028, `</script>`, `') ;`): `verify/f016/drive_toast_multi.py`. None ran (`pwned=None`), and the plain id still dismisses. The only console error is a 404 (favicon).
- Bypass, resolution: `pip install --dry-run 'reflex[db]==0.12.0a2'` without `-U` over 0.11.0 picks the full train. `uv pip install -U --prerelease=allow` over 0.11.0 picks the full train, and so does adding `reflex-enterprise==0.9.15`. Without `--prerelease=allow`, uv refuses: `reflex-base==0.12.0a2` is a transitive pre-release, which is standard uv behavior and does not produce a skewed graph. A frozen 0.11 `requirements.txt` with only `reflex` bumped also fails, with "reflex>=0.12.0a2 depends on reflex-components-sonner>=0.10.1a1 ... you require reflex-components-sonner==0.10.0" (`verify/f016/venv-uv.log`). No installer path I tried yields the a1 skew.
- Verdict: fix-holds. Root: `reflex-0.12.0a2` METADATA floors every `reflex-components-*` at its train a1 (radix>=0.12.0a1, sonner>=0.10.1a1, core>=0.12.0a1; #8130).

Cleanup: all servers stopped by process group (`srv_stop.sh`). Ports 3960-3963 / 8960-8961 are free. No Redis was started.
