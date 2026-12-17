# events-locking — reflex 0.12.1a1 vs 0.12.0 (2026-12-16, macOS, Chromium via Playwright 1.66)

Scope: #8252 #6126 #8276 #8078 #8271 #8234 #8242; re-verify STATE-46/47, EVT-06, EVT-02.
Venvs: `$SB/envs/new` (0.12.1a1), `$SB/envs/prev` (0.12.0), `$SB/envs/driver`. Ports 3140/8140 (dev), 3141 (prod, one port),
redis 8159 (+8158 briefly). Every script asserts the venv it runs in (`EXPECT_VENV`).

## Layout
- `app/` — one Reflex app (`evlock`), pages `/lock /disc /click /big /mount /filtered /co`. New-only pieces are guarded
  by `NEW = hasattr(rx, "get_token_manager")`, so the same source runs on 0.12.0. It appends JSON lines to
  `$EVLOCK_OUT/{disc,big,mount,fe_exc,tasks,stats}.log` (server-side ground truth for the drivers).
- `probes/` — in-process probes on the `state_managers` fixture harness (`h.py`): `p8252_lock.py`, `p8252_stream.py`,
  `p8276_coro.py`, `p_shapes.py`, `p_kwpartial.py`, raw-websocket `p_evt02.py`, `p8078_fuzz.py`. Results in `probes/out/`.
- `drivers/` — Playwright drivers (`drv.py` records console, page errors, failed requests, websocket frames):
  `d_click.py d_lock.py d_disc.py d_big.py d_big2.py d_misc.py d_never.py d_tasks.py`. Results in `drivers/out/`.
- `logs/` — server logs of each run; `runout/` — the app's JSON-line logs per run.

## Rerun
```bash
SB=<scratch>; W=$SB/apps/events-locking; export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$HOME/.bun/bin:$PATH
redis-server --port 8159 --bind 127.0.0.1 --save '' --appendonly no &
# in-process (no server): each prints one line per scenario
cd $W/probes; export PYTHONUNBUFFERED=1 REFLEX_TELEMETRY_ENABLED=false QA_REDIS_URL=redis://127.0.0.1:8159
for v in new prev; do for sm in memory disk redis; do EXPECT_VENV=$v SM=$sm $SB/envs/$v/bin/python p8252_lock.py; done; done
EXPECT_VENV=new SM=redis SCEN_TIMEOUT=26 $SB/envs/new/bin/python p8252_lock.py never_exits
EXPECT_VENV=new SM=redis $SB/envs/new/bin/python p8252_stream.py
EXPECT_VENV=new SM=memory $SB/envs/new/bin/python p8276_coro.py
EXPECT_VENV=new $SB/envs/new/bin/python p_shapes.py > out/shapes-new.txt     # same with prev, then diff
EXPECT_VENV=new $SB/envs/new/bin/python p_kwpartial.py
# dev server (copy app/ to app_prev/ for the prev venv: its .web differs)
EXPECT_VENV=new EVLOCK_OUT=$W/runout/new-dev $SB/bin/srv_start.sh $SB/envs/new $W/app $W/logs/new-dev.log \
  http://localhost:3140/ 400 -- run --frontend-port 3140 --backend-port 8140 --loglevel debug
cd $W/drivers; export FP=3140 TAG=new EVLOCK_OUT=$W/runout/new-dev DRV_OUT=$W/drivers/out
for d in d_click d_lock d_disc d_big d_misc d_tasks; do $SB/envs/driver/bin/python $d.py; done
$SB/envs/driver/bin/python ../probes/p_evt02.py 8140 http://localhost:3140
# prod + Redis (7 granian workers): drivers/run_srv.sh <new|prev> <label> 3141 [ENV=VAL ...]
./run_srv.sh new new-prod-redis 3141
export BASE=http://localhost:3141 TAG=new-prod-redis EVLOCK_OUT=$W/runout/new-prod-redis
for d in d_lock d_disc d_misc d_big d_never; do $SB/envs/driver/bin/python $d.py; done
$SB/envs/driver/bin/python ../probes/p8078_fuzz.py 3141 http://localhost:3141
./run_srv.sh new new-prod-lim200k-poll 3141 REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE=200000 EVLOCK_TRANSPORT=polling
LIMIT=200000 TAG=new-lim200k-polling EVLOCK_OUT=$W/runout/new-prod-lim200k-poll $SB/envs/driver/bin/python d_big2.py
# registry fixture (needs PYTHONUNBUFFERED=1 here: the probes end with os._exit and lose buffered stdout otherwise)
SB=$SB W=$W/state_managers_new VENV=new QA_REDIS_URL=redis://127.0.0.1:8159 PYTHONUNBUFFERED=1 \
  bash $SB/../tp/prerelease-testing/fixtures/state_managers/run.sh t15_executor.py t14_redis_pool.py t14b_redis_pool_paced.py
```

## Results

### #8252 — tasks of a regular handler entering the state (PASS, no regression)
In-process, memory / disk / redis (`probes/out/p8252-{new,prev}-*.txt`):

| scenario | 0.12.0 | 0.12.1a1 |
|---|---|---|
| handler awaits a task that `async with self` (also gather, nested tasks, `to_thread` in the block, `get_state(Other)`, task raising, task cancelled + cleanup block, generator with yields, chained return) | **deadlock** (8 s timeout) in 10 scenarios | all complete; stored and client values exact |
| unawaited task holding the block 1 s; next event | waits 0.95 s | waits 0.95 s |
| task entering the state after the handler returned; while another regular event holds the lock | ok, n=11 | ok, n=11 |
| regular sharers racing 2 background events (`race_bg`) | deadlock | n=15 = 10 (background, exact) + 5 (see note) |
| background handler: 3 sibling tasks x 10 read-modify-write blocks | 30 | 30 (siblings still take turns) |
| background handler inside `async with self` awaiting a task that enters `async with self` | deadlock | deadlock (unchanged, both) |
| handler raising while a task is in its block | error after 0.05 s | error after 0.30 s (waits for the block), write kept |

Note (by design, "as on 0.11"): tasks SHARING a regular handler's lock do not take turns. 3 tasks x 10 blocks of
`v = self.n; await asyncio.sleep(0); self.n = v + 1` give n=10 on 0.12.1a1 (30 in a background handler). 0.12.0
deadlocked here, so nothing that worked is lost.

Browser (`drivers/out/lock-*.json`): dev+memory and prod+Redis (7 workers) on new: every case completes, intermediate
values of a progressing task reach the page as each block exits (1,2,3,4 at ~0.5 s steps), `share_long` (10) +
`bg_slow` (10) = 20 exact in both orders, console/network clean. 0.12.0 dev: the first click on `await_task` hangs the
tab for good (the fixed bug).

Never-exiting block not awaited by its handler (`d_never.py`, `p8252_lock.py never_exits`):
- memory: the tab is stuck on both versions.
- prod + Redis: 0.12.0 applies the next click after 9.6 s (the Redis lock expires); 0.12.1a1 does not within 30 s (the
  click is sent, its handler never runs), and works again after a reload. Changelog documents the wait. LOW, see issues.
`p8252_stream.py`: fire-and-forget streaming tasks behave the same server-side on both versions (including the
pre-existing loss of the stored state when one block outlives the 10 s Redis lock expiration).

### #6126 — disconnect watchers (PASS)
`d_disc.py`, dev LocalTokenManager and prod RedisTokenManager with 7 workers (`drivers/out/disc-*.json`):
tab close, reload, full navigation and a dropped websocket each fire `when_token_disconnects` and
`when_session_disconnects` once and end the documented loop; client-side navigation fires nothing; after a reload or a
reconnect a new call returns an unset event (same token, new sid); a duplicated tab gets its own token, and closing it
does not fire the first tab's watchers. 25 / 30 open-arm-close cycles: 25/25 and 30/30 of each event fired,
`_token_disconnect_events` and `_sid_disconnect_events` back to 0. Task count grows only by engine.io
`AsyncSocket._send_ping` tasks, identically on 0.12.0 (`d_tasks.py`: 1→12 new, 3→12 prev after 30 tabs).

### #8271 — `detail` on pointer events (PASS)
`p_shapes.py`: 178 handler shapes x triggers x components; compiled output identical to 0.12.0 except the added
`["detail"] : _e?.["detail"]` and the #8078 shapes that used to be refused. No arity or type-check change.
`d_click.py`: 41 cases identical at runtime apart from `detail` (1 click, 2 double click, 3 triple, 0 keyboard /
programmatic / context menu). `MouseEventInfo`/`PointerEventInfo` gain a REQUIRED `detail: int` key (type-level only).

### #8078 — event callbacks as arguments (PASS; one behavior change)
New shapes work in the browser: called/uncalled handler, positional and keyword partial, forward to a second event,
`rx.call_script(callback=cb)`, `cb("direct")`. `p8078_fuzz.py` (52 hostile callback payloads over a raw websocket):
no crash, no hang, no JS breakout (values JSON-escaped, `<` as `<`, dicts through `JSON.parse`); invalid
callbacks fall back to the raw value with a logged warning.
Keyword-partial change (`p_kwpartial.py`, `d_click.py` inputs `i_kw*`): see issues.

### #8234 — events over the message limit (PASS)
`d_big.py` / `d_big2.py`, dev and prod, default 1 MB and `REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE=200000`, websocket and polling:
- boundary exact: a frame of exactly the limit is delivered and handled; limit+1 is refused in the browser. 0.12.0
  with the same payloads: the server drops exactly the ones the new client refuses (no false positive), with the
  websocket closed and reopened / HTTP 400 and nothing shown.
- refusal: console error, toast ("The data is too large to send." + the full message in dev / "Send less data at
  once, or contact the website administrator." in prod), `frontend_exception_handler` called once with the RangeError.
  App stays connected, later events in the same chain still run, textarea keeps its value.
- websocket counts code points (600 k `é` or emoji pass, 2.4 MB of UTF-8), polling counts UTF-8 bytes; both match the
  server. JSON escaping is counted (600 k `"` → refused).
- form submit, `rx.clipboard` paste (synthetic paste event), `rx.call_script` callback all covered; a 3 MB `rx.upload`
  passes; awaited `rx.call_script` over the limit raises `BrowserResultSerializationError` as on 0.12.0.
- wording nit: the message says "bytes" on the websocket transport, where the unit is characters.

### #8242 — cold tabs without Web Locks (PASS, fix confirmed)
`d_misc.py`, prod + Redis, `navigator.locks` removed by an init script, two tabs navigated at the same instant, 8 rounds:
0.12.0 loses one tab's `on_mount` state in 7/8 rounds (mounts shown `1,0`; the server ran both); 0.12.1a1 8/8 correct.
With Web Locks present both versions 4/4. (Dev mode shows 2 mounts per tab on both: StrictMode.)

### #8276 — leaked coroutines (PASS)
`p8276_coro.py`: 0.12.0 warns "coroutine 'AsyncComputedVar.__get__.<locals>._awaitable_result' was never awaited"
for `repr(state)` and a failing `dict()`, and after a forgot-await `TypeError` installs a process-wide filter that
hides a later, unrelated forgotten `asyncio.sleep`. 0.12.1a1: no warning in any step, no filter added, the unrelated
forgotten await warns. Prod server run with `PYTHONWARNINGS=default` through all drivers: no "never awaited" line.

### Re-verified
- STATE-46 / STATE-47: still fixed; fixture output identical to `expected/run-0.12.0.txt` (redis-py 8.2.1).
- EVT-06: still fixed (dev and prod+Redis): `secret-0` → tick (withheld) → open gate → `secret-1`; close, 2 ticks,
  reopen → `secret-3`. A `def get_delta` in a State body is refused on both versions
  (`EventHandlerShadowsBuiltInStateMethodError`), so the app patches it onto the class.
- EVT-02: still fixed: `client_error` with no payload / null / str / list → one debug line, no traceback.
  Adjacent, both versions: `["client_error",1,2,3]` raises `TypeError: on_client_error() takes from 2 to 3
  positional arguments but 5 were given` with a traceback in the server log.

## Issues (details in the final report)
1. LOW, behavior change: keyword-partial trigger argument moves to the first unbound parameter.
2. LOW, prod+Redis only: a never-exiting shared block no longer recovers after the Redis lock expiry.
3. LOW, not a regression: `rx.memo` prop typed `rx.EventHandler[rx.event.pointer_event_spec]` delivers null fields.
4. LOW, not a regression: `client_error` with extra positional arguments logs a traceback.

## Not covered
Cross-instance token adoption for the disconnect watchers (needs two backend instances with expiring Redis records),
a real network outage (only a closed websocket), pyright on user code building `MouseEventInfo` dicts, reflex-otel's
`onEventRejected` span, WebKit/Firefox, >1 MB binary attachments in events.
