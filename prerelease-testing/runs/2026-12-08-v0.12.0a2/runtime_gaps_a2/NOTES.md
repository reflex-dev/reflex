# runtime_gaps_a2 — reflex 0.12.0a2 (controls: 0.12.0a1, 0.11.0)

Cluster: runtime behaviours the a1 pass left untested (streams / bg state / upgrade gaps).
`SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`, `SB2=$SB/a2`, work dir `W=$SB2/apps/runtime_gaps_a2`.
Venvs (read-only, shared): `$SB2/envs/new` (0.12.0a2), `$SB2/envs/ctrl-0.12.0a1` (a1), `$SB2/envs/prev` (0.11.0), driver `$SB2/envs/driver`.
Ports: FE 3300-3339 / BE 8300-8339; Redis on 8339 (`redis-server --port 8339 --save '' --appendonly no`).
Every server started with `$SB/bin/srv_start.sh` (own process group) and `XDG_CONFIG_HOME=$W/xdg` (bun minimumReleaseAge workaround, copy of `$SB/apps/bgstate/xdg/.bunfig.toml`).
App source in this dir: `rtapp/` (copied from the a1 streams `sapp`, renamed, plus pages `/lock`, `/sup`, `/mt`), drivers in `scripts/`.

## Status log (incremental)
- 03:08 setup. App `rtapp` = a1 `streams/sapp` + `/lock` (LockA/LockB SharedStates; LockB.a_plus_m reads LockA, so every
  LockA event also loads LockB and takes BOTH linked locks), `/sup` (supersedes=True handlers + bg tasks awaiting them),
  `/mt` (per-tab identity: whoami / slow_echo / bg awaited call_script / bg_long). Import-checked on new, prev, ctrl-0.12.0a1.
  Drivers: `scripts/rt_lib.py` (Playwright helpers; `window.__fire` records every result stream's values/settle time),
  `t_lock7776.py`, `t_sup7907.py`, `t_multitab.py`, `t_kill.py`, server start `scripts/start_prod.sh <venv> <appdir> <log> [port] [workers]`.
  Note: in 0.12 the `socket` name in call_script scope is a ref (`socket.current`), as on a1 (state.js identical a1/a2).

### Run recipe (a2 prod + Redis, 3 workers)
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB/a2/apps/runtime_gaps_a2; D=$SB/a2/envs/driver/bin/python
cd $W && setsid redis-server --port 8339 --save '' --appendonly no &
cp -r <DEST>/rtapp $W/run-new        # fresh copy per version: run-new / run-prev / run-a1
$W/scripts/start_prod.sh new $W/run-new $W/logs/prod-new.log          # prints PGID; single port 3300, GRANIAN_WORKERS=3, REFLEX_REDIS_URL=redis://localhost:8339
cd $W/scripts
$D t_lock7776.py http://localhost:3300 $W/out/lock-prod-new-supersede-h3.json supersede 8339 3
$D t_sup7907.py  http://localhost:3300 $W/out/sup-prod-new.json
$D t_multitab.py http://localhost:3300 $W/out/multitab-prod-new.json 4
$D t_kill.py http://localhost:3300 $W/out/kill-worker-prod-new.json $W/shots worker
$D t_kill.py http://localhost:3300 $W/out/kill-full-prod-new.json $W/shots full "kill -9 -- -<PGID>" "$W/scripts/start_prod.sh new $W/run-new $W/logs/prod-new-restart.log > $W/logs/restart-new.out 2>&1"
redis-cli -p 8339 --scan --pattern 'token_manager_socket_record_*'     # orphaned records after a SIGKILL
```

### a2 results (prod + Redis, GRANIAN_WORKERS=3)
- #7776 (`out/lock-prod-new-supersede*.json`): C2 holds tb's lock (LockB.hold 3 s / 8 s); C1 (linked LockA@ta then LockB@tb)
  fires LockA.bump_sup twice; the first takes ta, waits on tb, and is cancelled by the second (supersedes).
  First stream settles at once: resolved, `cancelled=true`, no values. Second completes 0.2 s after the hold ends
  (3.21 s for a 3 s hold); C3 (linked to ta only) `inc` completes right after it (3.22 s): ta was NOT left held.
  While waiting Redis shows `qa-ta-*_lock` / `qa-tb-*_lock` with PTTL ~9.2 s (redis_lock_expiration 10000);
  afterwards no `*_lock` key remains. Later events from C1/C2/C3 on both tokens: 7-14 ms. No unhandled rejection. PASS.
- #7907 supersedes (`out/sup-prod-new.json`): (a) 3 calls 0.3 s apart: #1/#2 streams resolve `cancelled=true` with no
  value at ~305 ms, #3 gets `ret-3`; runs=["done 3"]. (c) chain: both resolve with their value; tail of #1 cancelled.
  (d) bg task awaiting a run that is superseded mid-run gets `CancelledError` (empty message) after 0.3 s.
  (e) bg task awaiting a run that finished before the newer call: OK 'ret-1' (#7907 fix). (f) bg await of a generator
  handler returns None (documented: awaiting gives the return value). No unhandled rejections. PASS.
  ANOMALY (b): 5 back-to-back sync `sret_sync` calls: b1's stream says `cancelled=true` with no value although its body
  ran to completion and its state change was kept (runs=["sync 0","sync 1","sync 3","sync 4"]).
- Multi-tab (`out/multitab-prod-new.json`): 5 tabs (3 in one context, 2 in own contexts) spread over all 3 workers;
  4 rounds x 3 kinds (result stream, 5-value yield stream, bg task awaiting rx.call_script) = 60 results, 0 crossed tabs,
  each tab's MT.got lists only its own 4 entries. PASS.
- SIGKILL one granian worker (the tab's) mid-stream (`out/kill-worker-prod-new.json`): granian logs
  `[ERROR] Unexpected exit from worker-N` and respawns it; all 3 open streams (30 s result stream in tab Q, bg yield
  stream + bg awaited 20 s call_script in tab P) reject within 0.5 s with `Disconnected from the backend (transport close)
  before the event finished.`; socket reconnects to a live worker in <0.5 s; no banner, no reload loop, page usable.
  BUT the tab comes back with a NEW client token (who: tok 5a434d -> 07a357) and fresh state (ticks 4 -> 0).
- SIGKILL the whole process group, restart 10 s later (`out/kill-full-prod-new.json`, shots `shots/full-*.png`):
  streams reject at once (same message); banner "Cannot connect to server: websocket error. Check if server is reachable
  at ws://localhost:3300/_event"; page keeps last UI (ticks=4); restart took 4 s, socket reconnected at 15.2 s, no reload
  loop, no unhandled rejection, page usable. Again a NEW token (9d7a2a -> f17165) and ticks=0: Redis-held state lost.
  Cause: `token_manager_socket_record_<token>` keys of the killed instance stay in Redis (PTTL ~3460 s, instance_id of
  the dead worker); `RedisTokenManager.link_token_to_sid` treats any existing record as a duplicate tab and issues a new
  token. Same code in 0.11.0 -> baseline below.

### Baselines and controls (prod, port 3300; one server set at a time)
- #7776 positive control. 0.11.0 prod + Redis (`out/lock-prod-prev-supersede-h3.json`, server log `QA| LOCK` lines):
  did NOT reproduce. The second bump_sup ran 6 ms after the hold ended. With Redis, 0.11's leaked context manager is a
  generator, which GC finalizes at once (the changelog says the Redis/disk managers freed the lock "later, through
  garbage collection or lock expiry"). So the meaningful control is the memory manager:
  `QA_NO_REDIS=1 $W/scripts/start_prod.sh prev $W/run-prev <log> 3300 1` (REFLEX_STATE_MANAGER_MODE=memory, 1 worker).
  **0.11.0 memory: REPRODUCED.** After the cancel, C1's second bump_sup, C3's inc and every later LockA event (C1, C3)
  never ran (no `QA| LOCK ... RUN` line, UI n=0 in C1/C3 after 25 s waits each); only C2's events on tb ran
  (`out/lock-prodmem-prev-supersede-h3.json`). **a2 memory: fixed.** Second run and C3 inc finish 0.2 s after the
  hold; later events take 3-6 ms (`out/lock-prodmem-new-supersede-h3.json`). a2 Redis: fixed, and no `*_lock` key remains.
- #7907. 0.11.0 (`out/sup-prod-prev.json`, `out/sup-prodmem-prev.json`) has no frontend streams. Its bg-await results
  match a2: (d) CancelledError, (e) OK 'ret-1'. (f) on 0.11 is a TypeError because yielding a str is not allowed there.
  New case (g) (bg task awaits a sync supersedes run, and the frontend fires the same handler 0-4 ms later): OK 'sync-1'
  on 0.11.0 memory and a2 memory. The b1 "cancelled although it ran" anomaly showed only on a2 + Redis. On memory all
  5 calls complete with values. 0.11.0 runs all 5 calls (no latest-wins drop of not-yet-started calls).
- SIGKILL token loss baseline, 0.11.0 + Redis (`out/kill-worker-prod-prev.json`, `out/kill-full-prod-prev.json`):
  same as a2. The tab gets a new token after a worker SIGKILL (d02024 -> bd3703) and after a full SIGKILL + restart
  (fe0291 -> e6e9dc), and its state resets. 0.11 also flashes an "An error occurred. Contact the website
  administrator." toast at the disconnect. a2 does not. => pre-existing.
- Graceful restart (SIGTERM to the process group, restart 10 s later), driver `t_restart_idle.py` (idle tab) and
  `t_kill.py ... term`:
  | case | 0.11.0 | 0.12.0a1 | 0.12.0a2 |
  |---|---|---|---|
  | idle tab (`out/restart-idle-*.json`) | same token, counter 2 kept | - | same token, counter 2 kept |
  | in flight: 0.11-compatible bg loop (`async with self` + sleep, no yield) + 30 s fg handler (`QA_PLAIN=1`, `out/kill-term-plain-new.json`) | (handlers of the full set crash on 0.11) | - | tokens and ticks kept |
  | in flight: bg task awaiting a 20 s `rx.call_script` only (`QA_ONLY=script`) | n/a (feature new) | - | token kept |
  | in flight: bg task that YIELDS VALUES (`MT.bg_long`, `QA_ONLY=long`) | n/a (yielding a value is a TypeError on 0.11) | **new token, ticks 4 -> 0** (`out/kill-term-long-a1.json`) | **new token, ticks 4 -> 0** (`out/kill-term-long-new.json`) |
  Mechanism: after the graceful shutdown, Redis still has `token_manager_socket_record_<that tab's token>` with the old
  instance id and PTTL ~3540 s, while the record of the other tab (Q, no bg task) is gone. The reconnecting tab is
  treated as a duplicate and gets a new token. (`out/redis-orphan-socket-records.txt` lists the 12 orphans left at the end.)
- Benign/adjacent: granian/pyo3 panics at every SIGTERM shutdown on BOTH 0.11.0 and 0.12 (`thread 'tokio-rt-worker'
  panicked ... Cannot drop pointer into Python heap without the thread being attached`). Shutdown still completes.
  "Lock for token <full client token>... held too long" warnings print the full client token (known from a1).

### Rerun commands for the controls
```
# 0.11.0 / a1 copies: cp -r <DEST>/rtapp $W/run-prev ; cp -r <DEST>/rtapp $W/run-a1
QA_NO_REDIS=1 $W/scripts/start_prod.sh prev $W/run-prev $W/logs/prod-prev-mem.log 3300 1     # memory manager, 1 worker
$D t_lock7776.py http://localhost:3300 $W/out/lock-prodmem-prev-supersede-h3.json supersede 8339 3 ; grep 'QA| LOCK' $W/logs/prod-prev-mem.log
$D t_restart_idle.py http://localhost:3300 $W/out/restart-idle-new.json "kill -TERM -- -<PGID>" "$W/scripts/start_prod.sh new $W/run-new <log> > <out> 2>&1"
QA_ONLY=long $D t_kill.py http://localhost:3300 $W/out/kill-term-long-new.json $W/shots term-long "kill -TERM -- -<PGID>; for i in \$(seq 1 20); do kill -0 -- -<PGID> 2>/dev/null || break; sleep 0.5; done; kill -9 -- -<PGID> 2>/dev/null; true" "$W/scripts/start_prod.sh new $W/run-new <log> > <out> 2>&1"
QA_PLAIN=1 $D t_kill.py ... term-plain ...      # 0.11-compatible in-flight handlers
redis-cli -p 8339 --scan --pattern 'token_manager_socket_record_*' | xargs -n1 redis-cli -p 8339 pttl
```

### Not covered (timebox, ~95 min used)
- Item 5 (upgrade rollback 0.12.0a2 -> 0.11.0 -> 0.12.0a2 on one Redis, and mixed-version backends behind a proxy): not run.
- Item 6 (prod runs of nba / upload / lorem-stream on a2, tp_components reflex-global-hotkey / reflex-chat end to end): not run.
- Item 7 (#7583 render counts in a prod build): not attempted. The a1 `drive_rcount.py` DevTools-hook approach may also
  work on a prod build, because React's production build still calls `__REACT_DEVTOOLS_GLOBAL_HOOK__.onCommitFiberRoot`.
- #7776 "raised exception while taking linked locks" and "many tabs hammering one shared token" variants were not run.
  The supersede trigger was the deterministic one.
- The b1 anomaly was not run on a1 + Redis. Whether a bg task yielding an EVENT (not a value) on 0.11.0 also leaves an
  orphaned socket record at graceful shutdown was not tested, so the regression status of that issue is "unknown".

### Cleanup
All servers were stopped by process group, Redis 8339 was stopped, and every `.web` under `$W` was deleted.
Ports 3300-3339 / 8300-8339 are free.

## VERIFICATION (independent)

Verifier: separate agent, own work dir `$SB2/apps/verify_runtime_gaps_a2` (fresh copies `run-new` / `run-prev` of `rtapp/`),
own ports (prod single port 3940, Redis 8959), own processes. Venvs: `$SB2/envs/new` (0.12.0a2), `$SB2/envs/prev` (0.11.0),
both granian 2.8.10. Evidence in `verify/` (scripts, per-run JSON, panic map, Redis MONITOR trace). Everything stopped, `.web` deleted.

### Commands
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; V=$SB/a2/apps/verify_runtime_gaps_a2; D=$SB/a2/envs/driver/bin/python
cd $V && setsid redis-server --port 8959 --save '' --appendonly no &
verify/start_prod_verify.sh new $V/run-new $V/logs/p-new1.log          # = reporter's start_prod.sh on 3940 / Redis 8959, GRANIAN_WORKERS=3
(setsid redis-cli -p 8959 monitor > $V/logs/monitor-term-long-new.txt &)
# Issue 0, reporter's repro unchanged except ports:
cd $V/scripts && QA_ONLY=long $D t_kill.py http://localhost:3940 $V/out/term-long-new.json $V/shots term-long \
  "kill -TERM -- -<PGID>; for i in \$(seq 1 20); do kill -0 -- -<PGID> 2>/dev/null || break; sleep 0.5; done; kill -9 -- -<PGID> 2>/dev/null; true" \
  "verify/start_prod_verify.sh new $V/run-new $V/logs/p-new2.log > $V/logs/p-new2.out 2>&1"
# Issue 0, per-worker attribution: 6 tabs (own contexts) spread over the 3 workers, `ps -L` thread map taken before SIGTERM,
# SIGTERM the group (it exits by itself in ~2 s, no SIGKILL needed), restart, compare each tab's token; maps the
# "thread 'tokio-rt-worker' (<tid>) panicked" line of the killed server's log to a worker pid.
QA_BG=long  PREVLOG=<log of running server> verify/loop_sigterm.sh new  $V/run-new  newlong   4 <PGID>   # every tab runs MT.bg_long (yields values)
QA_BG=plain PREVLOG=...                      verify/loop_sigterm.sh new  $V/run-new  newplain  3 <PGID>   # MT.bg_plain (no yield), 0.11-compatible
QA_BG=plain PREVLOG=...                      verify/loop_sigterm.sh prev $V/run-prev prevplain 4 <PGID>
QA_BG=evt   PREVLOG=...                      verify/loop_sigterm.sh prev $V/run-prev prevevt   4 <PGID>   # MT.bg_evt: 0.11-compatible bg task yielding rx.console_log every 1 s
#   (bg_evt was added to the verifier's copies only, inside class MT just above bg_plain; see verify/ for the body)
# Issue 1:
$D t_kill.py http://localhost:3940 $V/out/kill-worker-new.json  $V/shots worker     # a2
$D t_kill.py http://localhost:3940 $V/out/kill-worker-prev.json $V/shots worker     # 0.11.0 (server started with `prev`)
redis-cli -p 8959 --scan --pattern 'token_manager_socket_record_*' | xargs -n1 redis-cli -p 8959 pttl
```

### ISSUE 0 (graceful restart + yielding bg task -> new token): RECLASSIFIED, pre-existing, not tied to the bg task
- Reporter's repro on a2, run 1 (`verify/term-long-new-run1.json`): tab P (running `bg_long`) KEPT its token (03ac22) and
  ticks=4. The idle tab Q (725168, on another worker) got a NEW token (ff72d7) on reconnect. Redis MONITOR
  (`verify/monitor-term-long-new-run1-socket-records.txt`): at SIGTERM only P's record is DELeted; Q's record (instance
  39abdd3e) is never deleted, and the new server sees `EXISTS` = 1 and SETs a fresh token. That shutdown's log has the granian/pyo3
  panic `thread 'tokio-rt-worker' (30896) panicked ... Cannot drop pointer into Python heap without the thread being attached`.
  Run 2 (`verify/term-long-new-run2.json`): no panic in the killed server's log; P and Q both kept token and ticks.
- Attribution (`verify/sigterm-*.json`, `verify/panic-per-server-log.txt`). In every run, the tabs that lost their token
  are exactly the tabs on the worker whose thread panicked at shutdown. Tabs on the other workers keep their token, even
  when they run the same bg task:
  | version, in-flight work in all 6 tabs | runs with a shutdown panic | tokens lost |
  |---|---|---|
  | a2, `bg_long` (yields values) | 4/4 | only tabs on the panicking worker (3, 4, 1, 1 tabs) |
  | a2, `bg_plain` (no yield, 0.11-compatible) | 1/3 | 1 tab, on the panicking worker |
  | a2, idle (`sigterm-multi-new-1.json`) | 0/1 | none |
  | 0.11.0, `bg_plain` | 0/4 | none |
  | **0.11.0, `bg_evt` (bg task yielding `rx.console_log` each second)** | **2/4** | **1 and 3 tabs, on the panicking worker(s)** |
  The reporter's own logs agree: the two term-long runs that lost a token (`prod-new-restart5.log`, `prod-a1.log`) each had the
  panic, and term-plain / term-script (no token loss) had none.
  Their P and Q also shared one worker in those controls.
- Verdict: the trigger is a worker that exits at SIGTERM without running reflex's lifespan cleanup. Granian 2.8.10 panics in
  one worker's tokio thread at shutdown, more often while background tasks keep emitting. `disconnect_all()` never runs there
  (`reflex/app_mixins/lifespan.py:256`), and no per-socket DEL is issued. That worker's `token_manager_socket_record_*`
  keys survive with their 1 h TTL, and `RedisTokenManager.link_token_to_sid` (`reflex/utils/token_manager.py:353-364`
  @ v0.12.0a2; identical at 0.11.0 token_manager.py:345) treats each leftover as a duplicate tab and issues a new token.
  Every tab on that worker is affected, not just the tab running the yielding task. Present on 0.11.0 with a
  0.11-compatible event-yielding bg task, so the regression status is **no** (pre-existing). It is the same defect as ISSUE 1,
  reached through an unclean graceful shutdown. Severity: medium as one root cause with ISSUE 1. On its own it is low/medium:
  it is intermittent and needs Redis + multi-worker + in-flight bg work at deploy time.

### ISSUE 1 (SIGKILLed worker -> new tokens, orphaned records for 1 h): CONFIRMED, pre-existing
- a2 (`verify/kill-worker-new.json`): P and Q both on worker 6967. After SIGKILL granian logs `Unexpected exit from worker-3`
  / `Respawning`. P 3c2b71 -> ee9be4 with ticks 4 -> 0, Q 4642eb -> ea1bd1. Both old `token_manager_socket_record_*` keys remain
  (PTTL 3554807 / 3556027 ms). The old state keys (`<tok>_reflex___state____state.rtapp___rtapp___mt`, ...) are still in Redis
  but unreachable.
- 0.11.0 (`verify/kill-worker-prev.json`): the same. P 76e8cf -> 0583a0 (ticks 1 -> 0), Q 849136 -> d759e2. Two orphaned records
  with PTTL ~3555 s.
- The full-group SIGKILL variant was not rerun (timebox). The worker variant has the same mechanism, which the reporter's
  `kill-full-prod-{new,prev}.json` shows on both versions.
- Root cause: `reflex/utils/token_manager.py:353-364` (v0.12.0a2). Any existing record => "Duplicate exists somewhere" =>
  new token. The check ignores whether the record's `instance_id` is still alive (no heartbeat / liveness key per instance).
  The only cleanup is `disconnect_token` / `disconnect_all` in a clean lifespan shutdown (`reflex/app_mixins/lifespan.py:247-258`).
  Records expire only after `redis_token_expiration` (3600 s).
