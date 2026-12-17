# shared-redis — #8224 #8138 #8105 #8085; re-verify STATE-48, EVT-04, SESS-05 (0.12.1a1, 2026-12-16)

Work dir: `$SB/apps/shared-redis/`. Ports 3180-3199 / 8180-8199 (fixture Redis 8199, app Redis 8198).
Venvs: `$SB/envs/new` (0.12.1a1), `$SB/envs/prev` (0.12.0), `$SB/envs/driver` (playwright).

## 1. #8224 linked SharedState substates — browser, 3 contexts

App: `sharedapp/` (Room = rx.SharedState with list/backend var/computed vars, RoomSub = substate with
note/counter/computed var, Priv = private rx.State with async computed vars reading RoomSub/Room; forms drive
every handler: link, unlink, set_title, set_backend, add_item, yield_then (different vars before/after yield),
mod_then_unlink, unlink_then_mod, bg_add (background task), set_note, inc, set_secret, set_note_via_priv).
Driver: `drive_shared.py <url> <outdir> <label>` — clients A, B (linked to a room), C (private, later links a
second room). Every client records all ws frames; at the end every received frame is grepped for the other clients'
private markers (`X-PRIVTITLE`, `X-PRIVNOTE`, `X-SECRET`, `X-PRIVBACKEND`, `X-PRIVITEM`, `X-AFTER-UNLINK`) and for
the backend var name. 113 checks.

Rerun (dev, disk manager):
```
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH
EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $W/sharedapp $W/logs/dev-new-disk.log http://localhost:3180/ 400 -- run --frontend-port 3180 --backend-port 8180 --loglevel debug
$SB/envs/driver/bin/python drive_shared.py http://localhost:3180/ out/dev-new-disk dev-new-disk
```
(prev: copy of the app in `sharedapp-prev/`, `EXPECT_VENV=prev`, `$SB/envs/prev`.)

| run | result |
|---|---|
| new, dev, disk | **113/113**, 0 leaks, 0 frames to B for an event of A that changes no shared var |
| prev 0.12.0, dev, disk | 81/113: link does not show the room's substate, substate edits do not sync, pre-yield change lost, A's write after `_unlink()` lands in the ROOM and reaches B (`A-AFTER-UNLINK` in 4 of B's frames = privacy leak on 0.12.0), switch R1->R2 leaves substate private, 1 idle fan-out frame |

Note: other linked clients receive the shared changes of an event when the event ends (both versions), not at each
`yield`; the driver's first version expected the intermediate value on B. Not a finding.
| new, dev, memory (`REFLEX_STATE_MANAGER_MODE=memory`) | **113/113**, 0 leaks |
| new, dev, Redis (1 worker) | **113/113**, 0 leaks |
| new, prod, Redis, 8 workers (default cap `MAX_BACKEND_WORKERS=8`) | **113/113**; rerun with `Priv.pid`: 114/114 twice, A and B on different workers in run 1 (A 87523, B 87520) — fan-out crosses workers |
| prev 0.12.0, prod, Redis, 8 workers | 83/114, same leak (`A-AFTER-UNLINK` in 3 of B's frames) |

Prod rerun: `REFLEX_SECRET_KEY=<48 chars> REFLEX_REDIS_URL=redis://127.0.0.1:8198 REFLEX_API_URL=http://localhost:8181 EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $W/sharedapp <log> http://localhost:8181/evt/ 600 -- run --env prod --frontend-port 8181 --backend-port 8181`, then the driver on `http://localhost:8181/`.
Results JSON + console per client in `out/<run>/`.

Stress (`drive_stress.py`, prod + Redis 8 workers, new): A toggles link/unlink 8x while B adds 20 items and C sets
the substate note 20x on the same room; then A reload / relink / unlink. **30/30 twice**, 0 leaks, room holds exactly
B's 20 items and C's last note, A's private values intact. Server log clean.

Server logs: only "Lock for token ... was held too long" (the `yield_then` handler sleeps 1 s under the room lock, expected)
and, on dev, one "Attempting to send delta to disconnected client" per run (B's reload). Browser consoles: only
"Disconnect websocket on page navigation". No 4xx/5xx.

## 2. state_managers fixture (re-verify row 24: STATE-46/47/48)

`cp -r fixtures/state_managers $W/fx; PYTHONUNBUFFERED=1 SB=$SB W=$W/sm-new QA_REDIS_URL=redis://127.0.0.1:8199 VENV=new bash $W/fx/run.sh`
-> `statemgr/run-0.12.1a1.txt`. **Fixture issue**: most probes end with `os._exit(0)`, so with stdout redirected to a
file their block-buffered output is lost (run.sh printed only t0/t13 the first time). `PYTHONUNBUFFERED=1` fixes it;
run.sh should export it.

Diffed against `expected/run-0.12.0.txt` (timings normalized): identical except timing-dependent delta orderings in t5
(same stored values) and faster numbers. STATE-46 (t15), STATE-47 (t14 400/400, t14b 1000/1000 at 500/2000/5000/s,
240-member room received=240, 0 fan-out failures), STATE-48 (t10/t11 `ImmutableStateError` "Room is linked to a shared
state, which a background task can only get inside `async with self`." on memory/disk/redis, private x=5 intact,
unlink/relink/inc fine): all still fixed. Open rows unchanged (t1 DEADLOCK, t3 2000 is_token_connected, t6/t12
STATE-49, t5 STATE-50, t7 STATE-53, t16 STATE-43). t13 Redis burst of 20: drained in 5.8 s with no "held too long"
warnings (0.12.0: 11.1 s with 10 warnings) — improved.

## 3. #8105 oplock with ':' in the ident — `probes/p_oplock.py`

`cd probes; PYTHONUNBUFFERED=1 QA_REDIS_URL=redis://127.0.0.1:8199 $SB/envs/<v>/bin/python p_oplock.py` (knob:
`REFLEX_OPLOCK_ENABLED=true`, `REFLEX_OPLOCK_HOLD_TIME=4`; the probe sets them). Note: a fresh manager takes no lease
until its keyspace subscriber is up, so the probe calls `_ensure_lock_task_subscribed()` first (without that neither
version leases and the test proves nothing). Result: 0.12.0 waits the full 4 s hold for `user:42`, `tenant:a:b:c`,
`x:y` (0.003 s for a plain ident); 0.12.1a1 ~0.003 s for all. No lost update (locked read n=2). **Fixed.**
Browser tokens are UUID-like and shared-state idents are percent-encoded (`%3A`), so in a normal app ':' only comes
from server code using `BaseStateToken(ident=...)`.

## 4. #8138 Redis retry/backoff

### 4a. Browser, prod + Redis (AOF, appendfsync always), 8 workers — `drive_redis_restart.py <url> <out> <gap> <label>`
`/redis` page: counter `RC.inc`, background task `RC.run_bg` (40 ticks x 0.5 s). Driver: 3 clicks, start bg, kill -9
Redis, 3 clicks during the outage, restart Redis after GAP, 2 more clicks, reload + 1 click.
Env: `RDIR=$W/redisdata RPID=$W/redis8198.pid` (the driver owns Redis 8198).

| outage | new 0.12.1a1 | prev 0.12.0 |
|---|---|---|
| 2 s | **all 3 outage clicks applied after restart (n=6 at once), bg task continues (ticks 4->24), no toast, no server error**; final n=8/8 | all 3 outage clicks lost + bg task dies, toast "An error occurred. Contact the website administrator." at once, 4 backend exceptions; final 5/8 |
| 10 s | first outage click fails (toast ~9.2 s into the outage), the other 2 are applied after restart; bg task dies (UI keeps "running"); final 7/8; 2 backend exceptions | all 3 lost + bg dies at once; final 5/8 |
| 60 s | all 3 clicks and bg fail, one toast every ~10 s (the events queue behind each other); app recovers without restart, new clicks + reload work | (not run) |

Backend exception on new: `ConnectionError` raised from `_lock` -> `_release_lock` (redis.py:1361/1407), chained on
the acquire's `ConnectionError`.

### 4b. In-process timings — `probes/p_redis_errors.py`, `probes/p_dead_modify.py`
- Refused / auth / NOAUTH: new retries ~4.5-5 s, prev raises at once; WRONGTYPE raises at once on both.
  `AuthenticationError` and `AuthorizationError` subclass redis-py's `ConnectionError`, so the new retry policy retries
  them — contrary to the changelog "other redis errors are raised at once". `reflex run --env prod` with a wrong password
  exits after 8.1 s (prev 2.6 s), same message. -> ISSUE B (low).
- `modify_state` with Redis down: new raises after ~9.5 s (two full retry budgets: the acquire, then `_release_lock` in
  `_lock`'s `except BaseException` path, whose error masks the acquire's), prev 0.01 s. The PR describes 3.2-6.4 s per
  command "below the default redis_lock_expiration" (10 s). -> ISSUE C (low).

### 4c. Keyspace notifications after a Redis restart — `probes/p_restart_notify.py` (adjacent, pre-existing)
`PYTHONUNBUFFERED=1 OPLOCK=0|1 $SB/envs/<v>/bin/python p_restart_notify.py` (owns Redis on 8197).
Reflex sets `notify-keyspace-events` once per manager (`_redis_notify_keyspace_events_enabled` flag) and never again;
a restarted (or failed-over) Redis comes back with it empty. Lock-release notifications stop, so a waiter falls back to
polling every lock_expiration/10 (1.0 s instead of 0.9 s here), and with oplock enabled every contended token waits the
FULL hold time (4.0 s instead of 0.9 s) until the app restarts. Same on 0.12.0. -> ISSUE D (medium for oplock users).

### 4d. Sentinel
No Sentinel URL support in reflex (no `sentinel` in reflex / reflex-base / docs); the PR relies on a proxy (HAProxy)
that follows Sentinel. Not run.

## 5. #8085 disk manager atomic writes — `probes/p_disk_kill.py`, `probes/p_disk_window.py`
`cd probes; WORKDIR=$W/diskwork SEED=7 $SB/envs/<v>/bin/python p_disk_kill.py $SB/envs/<v>/bin/python 25` and
`WORKDIR=$W/diskwork $SB/envs/<v>/bin/python p_disk_window.py $SB/envs/<v>/bin/python 8`.
Random kill -9 (115 rounds on prev, 25 on new): never corrupt on either (the truncate window is tiny). Targeted kill
(as soon as the target `.pkl` is seen shorter than full): **prev 8/8 rounds leave a 0-byte .pkl that fails to load
(`StateSchemaMismatchError: ... EOFError`) and the substate silently resets; new 8/8 clean, the target is never partial.
Fixed.** Leftover temp files: a kill between open and write leaves a 0-byte `.<hash>.pkl.<uuid>.tmp` (1 in 25 random
rounds); the purge removes `.tmp` only after the token expiration, and `reflex run` wipes `.states/` at start
(`reset_disk_state_manager`), so a crash matters only for a worker that dies inside a running session (dev reload /
respawn). Not a finding.

## 6. EVT-04 — `drive_evt04.py <url> 6 <out.json>`
Prod + Redis, default workers (8). 6 contexts each start 1 bg progress loop (5 deltas) + 5 concurrent bg counters
(100): **6/6 tabs got progress 5 / counter 100 in 2.5 s**, handled by 3 distinct worker pids (`out/evt04-new.json`).
Still fixed.

## 7. SESS-05 — replicas with different keys behind strict round robin
Fixture `sessions/` pieces, my ports: static export of `sessions/app` with `REFLEX_API_URL=http://localhost:3190`;
two `--backend-only` replicas (8182 key `qa-a...`, 8183 key `qa-b...`, `GRANIAN_WORKERS=1`,
`REFLEX_REDIS_URL=redis://127.0.0.1:8198/2`, `REFLEX_DEPLOY_URL=http://localhost:3190`); `drivers/rr_proxy.py --port 3190
--static <export> --up :8182 --up :8183` (venv `$SB/envs/shared-redis-rr` with aiohttp); `d_gate1.py
http://localhost:3190/ --idle 60 --reloads 1|2` (launch patched to Playwright's bundled Chromium).
Output (`sess/G6_020_new_r*.json`) identical to `fixtures/sessions/expected/f020-0.12.0.txt`: 2 session POSTs and 0
socket opens per tab in the first 8 s and in the 60 s idle window, 0/5 clicks lost, reload -> fresh session (other key,
expected), totals 8 / 10 POSTs (one 401), proxy log 18 session POSTs / 16 socket opens. **Still fixed.**

## Cleanup
All servers (srv_stop), the rr proxy and every Redis I started (8197/8198/8199) stopped; ports 3180-3199 / 8180-8199
answer nothing. `.web/`, `.states/`, disk-probe dirs and AOF data deleted.
