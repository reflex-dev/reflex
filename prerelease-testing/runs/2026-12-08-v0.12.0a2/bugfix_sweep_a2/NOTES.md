# bugfix_sweep_a2 — 0.12 train changelog bug-fix / performance sweep on 0.12.0a2 (2026-12-08)

Working dir: `W=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/apps/bugfix_sweep_a2`
Venvs (read-only): `E=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa/a2/envs`;
`$E/new` = reflex 0.12.0a2 (+ components a1 train), `$E/ctrl-0.12.0a1` = 0.12.0a1, `$E/prev` = 0.11.0.
Driver: `$E/driver/bin/python` (playwright; Chromium `/opt/pw-browsers/chromium`).
Ports: FE 3720-3739, BE 8720-8739 (Redis on 8739).
Artifacts (this dir): `probes/` (python-level probes), `apps/` (probe apps), `drivers/` (Playwright drivers), `evidence/`.

All commands run with cwd=$W (never inside /home/user/reflex) and `REFLEX_TELEMETRY_ENABLED=false`.

## Log (incremental)

### 1. Python-level probe (no server) — `probes/p_static.py`
Rerun: `cd $W/out && $E/new/bin/python -I $W/probes/p_static.py new` (arg = venv name; guard asserts it). Output: `evidence/p_static.new.txt`.
- #7308/#7017 PASS: `StateValueError: DcState.items uses dataclasses.field(...), which state classes do not support. Use rx.field(...) instead.`
- #7699 PASS: `serialize(Pt(1,'a'), get_type=True)` -> `({'x': 1, 'y': 'a'}, <class 'dict'>)`.
- #7706 PASS: `Component Box received child of type Foo. ...` (no repr); EventSpec child adds note `Bind an event to an event trigger such as on_click, or pass it to on_load ...`.
- #7867 PASS: console.deprecate printed one line per method (`first`, `second`). (Text says "deprecated in version 0.11.0" — correct era for that deprecation.)
- #7887 PASS: `TDState.p['a']` on `P[int]` generic TypedDict compiles, `_var_type=int`.
- #7914 compile PASS: `Array.from({length: Math.ceil((10 - 0) / (step || 1))}, ...)` (zero step -> 1). Runtime checked in probe app.
- #7917 compile PASS: `(flag ? (() => cs.set(5)) : null)?.(_e)`.
- #7957 PASS: classmethod render fn, kw-only and `**kwargs` render fns all compile; `**kwargs` gets no index.
- #7961 PASS: `lambda *args`, `lambda key, **kwargs`, `lambda key, *, flag=1` compile; kw-only without default -> `EventFnArgMismatchError ... Give 'flag' a default value, or move it before the *`.
- #8051 PASS: img/link/script/rx.script render `fetchPriority:"high|low|auto"`; `rx.el.source(width=800,height=400)` attributes; `custom_attrs` width/height; invalid 'urgent' -> TypeError naming Literal.
- #7824 PASS: `rx.toast.provider(hotkey=["altKey","KeyT"])` -> `hotkey:["altKey", "KeyT"]`; a str now fails at build with `TypeError: Invalid var passed for prop Toaster.hotkey, expected type list[str]` (no page crash).
- #7904 compile: ids are per-row Vars `("row-"+item)` in the `_set_value/_set_focus/_blur_focus` event payloads; `rx.set_focus(State.target_id)` accepted. (Input `ref:ref_row_item_rx_state_` is one static name — runtime check below.)
- #8074 PASS: `get_serializer`/`get_serializer_type` lru maxsize 4096.
- #7788 PASS: `Outer.dict(include={'inner_p'})` keeps nested `{'aB': 5, 'cD': 'y'}`.
- #7890 (match) compile PASS: `pySetMatch(tags, [["c","d"],["x"]])`.
- #7866 compile: `split()` / `split('')` -> `pyStrChars(...)`; runtime checked in probe app.

### 2. CLI app `apps/cliapp` (exports, assets, handlers, loglevel)
App: stylesheet `rx.asset("styles/main.css")`, shared asset `rx.asset("icons/logo.svg", shared=True)` (dir in path),
exception handlers in `cliapp/handlers.py` (`from __future__ import annotations`, `exception: AppError`, backend one wrapped with `functools.wraps`), `assets/mod.wasm` (4 KB valid wasm).
Commands (cwd `$W/apps/cliapp`, logs in `$W/logs`):
- `$E/new/bin/reflex export --zip-dest-dir zips` x2 -> #8042 PASS: backend.zip 29207 B both times, contains no zip; #7912 PASS: progress `Compiling 14/14`, `Creating Production Build 4/4` (no N+1/N);
  #7987 PASS: `mod.wasm.gz` in frontend.zip (gzip default format); #8048 PASS: `external/cliapp/cliapp/icons/logo.svg` exported, `.qa-styled{color:#010203}` in built global CSS.
- `rm assets/todelete.txt; reflex export --zip-dest-dir newdir/sub --exclude-from-backend .web/backend/stateful_pages.json --exclude-from-backend assets/keep.txt`
  -> #7233 PASS (todelete.txt gone from frontend.zip and .web/public), #8042 PASS (nested nonexistent dir created; `.web/backend/stateful_pages.json` and `assets/keep.txt` excluded).
  ANOMALY (low): that backend.zip (736 KB) packs `zips/frontend.zip` + `zips/backend.zip` left by the earlier export to `zips/` — only the CURRENT dest dir is excluded, so switching `--zip-dest-dir` still nests old exports.
- `REFLEX_FRONTEND_PATH=/myapp reflex export --zip-dest-dir zips` -> #8048 PASS: global CSS imports `./styles/main.css`, built `myapp/assets/__reflex_global_styles-*.css` has `.qa-styled`.
- #7829 PASS: `touch .web/nocompile`, edit about page v1->v2, `reflex export --frontend-only --no-zip` -> about.html says v2, marker removed. Real interrupt: `reflex run` killed (kill -9 pgid) 0.75 s after start left `.web/nocompile`; edit -> v3; `reflex compile` compiled v3 and removed the marker.
- #7714 PASS: dev run `reflex run --frontend-port 3720 --backend-port 8720`, driver `drivers/drive_cliapp.py http://localhost:3720 $W/out/cli_dev_new`:
  no NameError at startup; clicking boom logs `HANDLER-WRAPPER-CALLED backend_handler` + `BACKEND-HANDLER ValueError: boom-from-handler`, toast `handled: boom-from-handler` shown; stylesheet applied (rgb(1,2,3)); shared logo loads (naturalWidth 10); no 4xx, no console errors.
- #7849 PASS: `mv .web away; reflex run --backend-only --backend-port 8720` -> `.web/backend/bundled_libraries.json` written = `["react","@emotion/react","$/utils/context","$/utils/context-registry","$/utils/state","@radix-ui/themes"]` (identical to a full compile's).
- #7960 PASS: rxconfig `loglevel=WARNING` (env QA_CFG_LOGLEVEL=warning): no flag -> only `Warning: QA-APP-WARN-LINE`; `--loglevel info` -> worker prints `Info: QA-APP-INFO-LINE REFLEX_LOGLEVEL=info`; `--loglevel debug` -> Debug lines.

### 3. `reflex rename` — `apps/renme_before_rename` (source) / `apps/renme_after_rename_new` (result on a2) (#7969)
App `renme` with `app_module_import="renme.renme"`, `from renme.renme import State`, `from ..renme import State as S2`, `import renme.renme as appmod`, `from .helpers import label`.
`reflex rename newname` then `reflex compile --dry`: new rc=0 (rxconfig `app_module_import="newname.newname"`, all imports rewritten); 0.11.0 rc=1 `ModuleNotFoundError: Module renme.renme not found` (app_module_import and imports untouched). PASS (fixed vs 0.11.0).
Rerun: `cp -r $D/apps/renme_before_rename $W/apps/renme && cd $W/apps/renme && $E/new/bin/reflex rename newname && $E/new/bin/reflex compile --dry` (same with `$E/prev` for the baseline).

### 4. client_ip (#7880) and websocket origin warning (#7892) — prod behind a header-injecting proxy
`drivers/hdrproxy.py` (asyncio TCP proxy; injects the headers in a JSON file into the first request of every connection, so also into the websocket upgrade).
```
echo '{"X-Forwarded-For": "203.0.113.7:51234"}' > $W/out/hdrs.json
setsid $E/driver/bin/python $D/drivers/hdrproxy.py 3722 3721 $W/out/hdrs.json &
REFLEX_TRUSTED_PROXY_HOPS=<0|1|2> REFLEX_API_URL=http://localhost:3722 REFLEX_SECRET_KEY=qa-<64 hex> \
  $SB/bin/srv_start.sh $E/new $W/apps/cliapp $W/logs/run_prod_hops<N>.new.log http://localhost:3721/ -- run --env prod --frontend-port 3721 --backend-port 3721 --loglevel debug
cd $D/drivers && NO_PROXY=localhost,127.0.0.1 $E/driver/bin/python drive_ip.py http://localhost:3722/ $W/out/hdrs.json "<XFF>" ...
```
hops=1: `203.0.113.7:51234`->203.0.113.7; `[2001:db8::1]:443`->2001:db8::1; `[2001:db8::2]`->2001:db8::2; `::ffff:198.51.100.9`->198.51.100.9; `garbage-value`, `1.2.3.4:99999`, `fe80::1%eth0` -> peer 127.0.0.1 (debug log `Ignoring X-Forwarded-For entry '...': not an IP address.`); `198.51.100.1, 10.0.0.5:80`->10.0.0.5.
hops=2: `198.51.100.1, 10.0.0.5:80`->198.51.100.1; `[2001:db8::5]:8080, ::ffff:10.1.1.1`->2001:db8::5; single entry -> 127.0.0.1. hops=0: always 127.0.0.1. #7880 PASS.
#7892 PASS (hops=1, proxy also injects `X-Forwarded-Proto: https`, page on http://localhost:3722): ws 403 and one warning per worker: `Rejected an event websocket from origin 'http://localhost:3722': in prod mode the backend accepts only its own origin (request Host 'localhost:3722', X-Forwarded-Host None trusted, X-Forwarded-Proto 'https' trusted); the page was loaded over http but the trusted X-Forwarded-Proto says https, so fix the reverse proxy's X-Forwarded-Proto or serve the page over https. This warning is logged once per worker.` (`evidence/origin_warning_7892.txt`). Benign: python-engineio adds its own `http://localhost:3722 is not an accepted origin.` line right after.

### 5. Probe app `apps/sweep1` (dev, then prod + Redis) — pages /vars /events /memo /grid /block /queue
Needs `PYTHONPATH=$D/apps/qa_pkg_root` (simulated installed package `qa_pkg` outside the app root for #7920).
Dev: `PYTHONPATH=$W/apps/qa_pkg_root $SB/bin/srv_start.sh $E/new $W/apps/sweep1 $W/logs/sweep1_dev.new.log http://localhost:3720/ -- run --frontend-port 3720 --backend-port 8720 --loglevel debug`
Driver: `cd $D/drivers && NO_PROXY=localhost,127.0.0.1 $E/driver/bin/python drive_sweep1.py http://localhost:3720 $W/out/s1_dev_new [vars events memo grid block queue]`
Output: `evidence/s1_dev_new_vem.txt`, `evidence/s1_dev_new_gbq.txt`, prod: `evidence/s1_prod_new.txt`.
- #7866 PASS: `"a😀b🎉".split()` -> `a|😀|b|🎉` (also `split("")`); `split("b")` -> `a😀|🎉`; `length()` 4.
- #7914 PASS: `Var.range(0,10,State.step)`: step 2 `[0,2,4,6,8]`, step 0 -> `[0..9]` (stride 1), 3 `[0,3,6,9]`, -3 -> `[]`; `range(10,0,step)` with -3 `[10,7,4,1]`, with 0 `[]`. 0.11.0 control: the same page fails to compile `VarTypeError: Cannot convert Var 'sweep1.sweep1.RangeState.step' to bool` (`array_range_operation(start, end, step or 1)`).
- #7887/#8022 PASS: `P[int]["a"]` renders 1 -> 42 after assignment, `P[str]` assignment and a `NotRequired` key left out (module with `from __future__ import annotations`) -> no crash, no type warning in the server log.
- #7783 PASS: unannotated `d = {}`, `t = ()` assigned `{"k":1}` / `(1,2)` -> rendered.
- #7890 PASS: handler `take(s: set[tuple[int,int]], fs: frozenset[str], tp: tuple[int,str])` from JS arrays -> `set:[(1, 2), (3, 4)]|frozenset:['a', 'b']|tuple:(1, 'z')`; `set[int]` given `[[1],[2]]` -> arrives as `list`. `rx.match(set)` matches `{"c","d"}` after the server re-sends it as `{"d","c"}`; switches to `match-x`.
- #7944 PASS (basic): bool var child `false`->`true`, dict var child `{"z":9}`; no console errors.
- #8051 PASS in DOM: `<img fetchpriority="high">`.
- #7957 PASS: `rx.foreach(items, FState.row)` (classmethod, item+index) -> `a-0 b-1 c-2`; instance method `Renderer("P:").render` -> `P:a-0 ...`.
- #6162/#7878/#8074 PASS (correctness of deltas): list/dict/set/tuple/nested dict-of-list/datetime/Decimal/Enum/dataclass/list-of-dataclass/Optional all render the expected values after two mutation rounds (append, del, pop, discard, nested item set, new key, reassign). Assigning `[1,"x"]` to `list[int]` still logs `Expected field 'DeltaState.li' to receive type 'list[int]', but got [1, 'x']`.
- #7961 PASS: `on_change=lambda *args: ...` and `lambda value, **kwargs: ...` fire (3 chars -> n=3).
- #7904 PASS: per-row `rx.set_value(f"row-{item}", "")` clears only its row (`['', 'r2', 'r3']`); `set_focus` row1/row3 focus the right input; `rx.set_focus(State.target_id)` focuses row-r2.
- #7946 PASS: `rx.call_script(shared.global_set.call(...))` sets the named client state; `rx.call_script(shared.global_value, callback=...)` returns it; `echoed.push(shared.global_value.to(str) + "!")` works.
- #7917 PASS: `on_click=rx.cond(State.flag, cs.set(5), None)` with flag false: no TypeError, value stays 0; after toggle -> 5.
- #7941 PASS: `rx.window_event_listener(on_key_down=lambda key, mods: State.record(key, State.mode, cs.value))` records `q:m1:cs-a` then, after changing both the state var and the client state, `w:m2:cs-b`.
- #7903 PASS: prod: load -> `item-x,item-y,item-z,match-a` (no cond-mount); show -> `cond-mount`; hide -> `cond-unmount`; mode b -> `match-b`; add item -> `item-w`. Dev shows every entry twice (React StrictMode mount/unmount/mount) — expected. Compile warns helpfully that the foreach item with lifecycle events is keyed by index.
- #7884 PASS: click cell (num,row0) + Delete -> no browser TypeError; `on_delete` receives `{'current': {'cell': [1, 0], ...}}` and `on_cell_edited` gets `1,0=None` (cleared). #7823 PASS: column of unknown type `mystery` shows `fallback-1/2` (screenshot `evidence/grid_after_delete.png`). Noise: glide logs `Warning: column.type is undefined for column.title=weird` ~12x per load (console.log).
- #7920 PASS (`evidence/block_excerpt.txt`): app handler `time.sleep(0.5)` -> `... is blocking the event loop at sweep1/sweep1.py:386 in slow_app (threshold: 0.200s)` + `Stack when the threshold was reached`; first import of a slow module -> `... at sweep1/sweep1.py:391 in import_slow while importing sweep1.slowmod ... Import sweep1.slowmod at the top of a module ... asyncio.to_thread(importlib.import_module, 'sweep1.slowmod')`, stack ends at `slowmod.py line 3` with no importlib frames; package handler `qa_pkg` -> `(from package qa_pkg) ... reported once per process`, stack starts at the handler, second click not reported.
- #7968 PASS: `gc.collect()` of 0.30 s in a handler -> no warning; `gc 0.279s + sleep 0.15s` -> no warning; the first click's warning (building 3M lists) reports `0.367s in total`, less than allocation+GC.
- #7777 PASS: /queue on_load returns 1500 chained `tick` events (20 ms each); reload after ~3 s cancels the backlog (ticks stop at 142), then `bump` x2 -> n=2, no RecursionError in the log (dev and prod+Redis).

### 6. Prod + Redis, 4 granian workers (#7938, #7945, #8054)
```
setsid redis-server --port 8739 --save '' --appendonly no &
PYTHONPATH=$W/apps/qa_pkg_root GRANIAN_WORKERS=4 REFLEX_REDIS_URL=redis://localhost:8739 REFLEX_API_URL=http://localhost:3721 REFLEX_SECRET_KEY=qa-<64 hex> \
  $SB/bin/srv_start.sh $E/new $W/apps/sweep1 $W/logs/sweep1_prod_redis.new.log http://localhost:3721/ -- run --env prod --frontend-port 3721 --backend-port 3721
```
sweep1 has QA API routes (`api_transformer`): `/qa/poke?token=` (modify_state with SYSTEM session, `QState.poked += 1`, returns worker pid) and `/qa/info` (pid, `gc.get_freeze_count()`, state manager, `_cached_states_locks`/`_local_leases` sizes).
- #7938 PASS: `drive_7938.py http://localhost:3721 30` (poke after first state arrives) and `drive_7938_tight.py ... 20` (poke as soon as the token exists): 0/50 lost, pokes served by all 4 workers.
- #7945 PASS: `/qa/info` per worker: freeze_count 119134/119156/119182/119158 (each worker froze its own heap). 0.11.0 baseline: 100840 in every worker (forked from a frozen parent). uvicorn/gunicorn not tried (not installed in the shared venvs).
- #8054 PASS: `GRANIAN_WORKERS=1 REFLEX_OPLOCK_ENABLED=true REFLEX_OPLOCK_HOLD_TIME=2s`, `drive_8054.py http://localhost:3721 12`: right after 12 tabs `cached_locks 2, leases 2`; +3 s and +6 s: `0, 0`. (No positive control run on an older version.)
- All sweep1 pages re-driven in prod+Redis (`evidence/s1_prod_new.txt`): same results as dev, no 4xx/5xx except the usual `/favicon.ico` 404.

### 7. ISSUE (pre-existing): reload during a long event chain in prod + Redis with several workers gives the tab a NEW client token, losing its state
`drivers/drive_queue_reload.py <url> yes|no`: load /queue, bump twice (n=2), click arm, reload (on_load returns 1500 chained 20 ms events),
wait 3 s, reload again while the chain runs, then read the token (sessionStorage) and state.
- a2, 4 workers: token replaced and state reset (n 2 -> 0, ticks 136 -> 0) in 3 of 5 runs (2 in the first session, 1 of 3 in the repeat, log `logs/sweep1_prod_redis_w4b.new.log`).
- a2, `GRANIAN_WORKERS=1`: 0/1 (token kept, ticks 137). a2 dev (single worker): token kept.
- a1 (ctrl), 4 workers: 1 of 4 runs. 0.11.0, 4 workers (pages using 0.12-only APIs removed): 2 of 5 runs. 0.11.0 control without the backlog (`no`): 0 of 4 runs (8 reloads).
So pre-existing; the backlog cancel of #7777 works (the client keeps working), but the reloaded tab sometimes comes back as a "duplicate tab" with a fresh token, presumably because the previous socket is still registered in Redis on another worker. Nothing is logged.

### Not run / skipped
#7408 (plotly: `plotly` python package not installed in the shared venvs), #7947 (`reflex deploy` needs a hosting login), #7734 (JSON log `trace_flags` needs OpenTelemetry SDK; findings_a2/downstream cover reflex-otel), #7759 (needs a malformed upload chunk from the server), #8060 (CORS Vary), #7060 (disk state manager idle write scan: perf only), #7849 with reflex-enterprise, #7945 with uvicorn/gunicorn, #8048 "shared asset that could not be symlinked is read from its source", #7944 with a custom Var type that has hooks in `to_string()`.

## VERIFICATION (independent)
Verifier working dir `V=$SB2/apps/verify_bugfix_sweep_a2` (own copies of `sweep1`, `qa_pkg_root`, plus a minimal app `qreload`), ports 4031 (prod, FE=BE) and Redis 9039. No reporter process or `.web` reused. Evidence: `verify/` (minimal app `verify/qreload/`, driver `verify/drive_qr_verify.py`, analyzer `verify/race_from_monitor.py`, driver output `verify/out/`, filtered `redis-cli monitor` logs `verify/monitor/`).

### ISSUE 0 (reload during a long event chain, prod + Redis, several workers, gets a new client token): CONFIRMED, pre-existing (0.11.0 and a1), medium
Commands (all `REFLEX_TELEMETRY_ENABLED=false` via srv_start.sh; client side `NO_PROXY=localhost,127.0.0.1`):
```
setsid redis-server --port 9039 --save '' --appendonly no &
setsid sh -c "redis-cli -p 9039 monitor | grep --line-buffered token_manager_socket_record > $V/logs/monitor_<tag>.txt" &
# reporter's app, a2
PYTHONPATH=$V/qa_pkg_root GRANIAN_WORKERS=4 REFLEX_REDIS_URL=redis://localhost:9039 REFLEX_API_URL=http://localhost:4031 REFLEX_SECRET_KEY=qa-<64 hex> \
  $SB/bin/srv_start.sh $E/new $V/sweep1 $V/logs/sweep1_prod_w4.a2.log http://localhost:4031/ -- run --env prod --frontend-port 4031 --backend-port 4031 --loglevel debug
cd $V/drivers && $E/driver/bin/python drive_queue_reload.py http://localhost:4031 yes          # reporter's driver, 1x
cd $V/drivers && $E/driver/bin/python drive_qr_verify.py http://localhost:4031 5 yes 2          # same steps, 5 fresh contexts
# minimal app (verify/qreload: only the /queue page, on_load returns 1500 x 20 ms ticks, shows the worker pid), same env vars without PYTHONPATH,
# venv $E/new (a2), $E/prev (0.11.0), $E/ctrl-0.12.0a1 (a1); wait URL http://localhost:4031/queue/ (/queue is a 307)
cd $V/drivers && $E/driver/bin/python drive_qr_verify.py http://localhost:4031 <runs> yes|no <reloads>
$E/driver/bin/python -I race_from_monitor.py $V/logs/monitor_<tag>.txt
```
Results (runs whose token changed on a reload):
| version / app / workers | chain | result |
|---|---|---|
| a2 / sweep1 / 4 | yes | reporter's driver 1/1 (`reload 1 ... token=6578a0011c3a {'ticks': '132', 'n': '2'}` -> `reload 2: token=28b8f39e084d {'ticks': '0', 'n': '0'}`); verifier driver 3/5 |
| a2 / qreload / 4 | yes | 2/5 |
| a2 / qreload / 4 | no | 0/5 (0 of 15 reloads, 10 of them moved to another worker) |
| a2 / qreload / 1 (`GRANIAN_WORKERS=1`) | yes | 0/5 |
| a1 / qreload / 4 | yes | 1/6 |
| 0.11.0 / qreload / 4 | yes | 0/6 then 5/8 (5/14) |

Mechanism, from the Redis MONITOR (`verify/monitor/`, `race_from_monitor.py` output): every token change is a connect that ran `EXISTS token_manager_socket_record_<T>` on worker B while worker A, which still owned the old socket, had not yet sent its `DEL`. A's `DEL` arrives 0.087-0.234 s AFTER B's `EXISTS` in all 12 cases (a2 sweep1 +0.234/+0.119/+0.108/+0.102 s; a2 qreload +0.133/+0.132; a1 +0.139; 0.11.0 +0.143/+0.087/+0.134/+0.134/+0.139). Every reload that kept its token had the old `DEL` 0.004-0.140 s BEFORE the new `EXISTS`. On an idle worker the margin is ~30-120 ms (the reload->new connect gap is only ~50-250 ms in prod on localhost); a worker busy with the chain processes the old socket's disconnect late, and a new socket that lands on a different worker loses the race. A reload that lands on the same worker never changes token (in-loop FIFO), hence 0/5 with one worker. B then takes the duplicate-tab branch: mints a new token, emits `new_token` (seen as a second `42/_event,["new_token",...]` frame in the browser), and the tab hydrates a fresh state. Nothing is logged at `--loglevel debug` (server log has no warning or debug line for the duplicate decision; browser console only the benign `/favicon.ico` 404).
Refutation attempts that failed: not a host/proxy quirk (localhost throughout, page and API on the same origin, client-side NO_PROXY only); not API misuse (plain `on_load` returning a list of events); not documented behavior (the duplicate-tab replacement is meant for a duplicated tab, a reload keeps its sessionStorage token, and `docs/` at v0.12.0a2 has nothing on reload getting a new token); not an artifact of the sweep1 app (the minimal app reproduces); not new (same `EXISTS` -> new token code in 0.11.0 `reflex/utils/token_manager.py:338-346`, reproduced there 5/14).
Scope note: the event chain only makes the old worker late; any reason the owning worker handles the disconnect >~100 ms after the new connect (CPU-heavy or loop-blocking handlers, load) gives the same result. Over a real network the reload->connect gap is larger, so the race should be rarer than on localhost but not absent. 0.11.0 shows a second, different symptom in the same scenario: when the token is kept, the reloaded tab's hydrate waits behind the remaining backlog (`ticks 0, n 0, pid ''` 3 s after reload 2, token unchanged); that is the #7777 bug fixed in 0.12, not a token change, so count 0.11.0 token changes from the token/monitor, not from `n`.
Root cause guess: `reflex/utils/token_manager.py:350-364` (installed a2; `RedisTokenManager.link_token_to_sid`) treats any existing Redis socket record for the token as a live duplicate tab and mints a new token, without checking whether the recorded sid on the other instance is still connected; the old owner removes that record only from a fire-and-forget task scheduled in `reflex/app.py:3049-3079` (`on_disconnect` -> `disconnect_token`, `DEL` at `token_manager.py:422`). The decision is silent (`app.py:3423-3425` emits `new_token` without a log line).
