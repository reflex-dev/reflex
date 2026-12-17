# state_managers: in-process probes of the memory, disk and Redis state managers

The state-manager half of the 0.12.0a4 adversarial pass ("12S" in `../REGISTRY.md`): small scripts that build an
`App` in-process with a fake event namespace, pick a state manager with `SM=memory|disk|redis`, and fire events
through the real event processor. No browser and no `reflex run`, so the whole set takes a few minutes. They cover
lock ownership through contextvars (writes from threads), SharedState linking, background tasks, Redis connection
pooling, expiry and serialization.

Re-verifies (see `../REGISTRY.md`, re-verify row 24): STATE-46 (`t15_executor.py`), STATE-47 (`t14_redis_pool.py`,
`t14b_redis_pool_paced.py`), STATE-48 (`t11_shared_bg_read.py`, `t10_shared_private_clobber.py`). The other probes
track open rows: STATE-43 (`t16`), STATE-49 (`t6`, `t12`), STATE-50 (`t5`), STATE-51 (`t3`), STATE-52 (`t1`),
STATE-53 (`t7`).

The events and uploads probes of the same pass (EVT-21-23, CMP-65) are ad hoc scripts against hand-started servers
on fixed ports and stay in the archive: `git show d8652f871:prerelease-testing/runs/2026-12-09-v0.12.0-adversarial/uploads-state-events/REPORT.md`
says how each was run.

## Files

| file | what |
|---|---|
| `run.sh` | stages `statemgr/` into `$W` (`$SB/apps/state_managers`), starts Redis on 8911 if needed, runs every probe on each manager with a 300 s timeout, keeps each run's full output in `$W/out/<probe>-<manager>.txt` and prints the result lines |
| `statemgr/h.py` | the harness: `make_manager()`, `running()` (an `App` with the event processor started and a fake namespace that records updates), `fire()` (enqueue one event and wait for it); Redis at `QA_REDIS_URL` |
| `statemgr/t0.py` | sanity: one state, a few events, the update count |
| `statemgr/t1_self_modify.py` | `app.modify_state` for the handler's own token from inside that handler (STATE-52) |
| `statemgr/t2_abba.py` | two SharedStates linked in opposite orders by two clients (ABBA) |
| `statemgr/t3_linked_from.py` | `_linked_from` keeps every token ever linked: fan-out cost of one event after `T3_N` joins (STATE-51) |
| `statemgr/t4_bg.py`, `t9_shared_bg.py` | background-task patterns, on plain and linked shared states |
| `statemgr/t5_proxy.py` | a mutable captured outside `async with self` and mutated inside (STATE-50) |
| `statemgr/t6_partial_expiry.py`, `t12_disk_partial.py` | per-substate expiry on Redis / disk purge of a read-only substate (STATE-49) |
| `statemgr/t7_pickle.py` | an unpicklable backend var per manager (STATE-53) |
| `statemgr/t8_shared.py` | link / unlink round trip, direct shared-token access, odd tokens |
| `statemgr/t10_shared_private_clobber.py`, `t11_shared_bg_read.py` | `get_state` of a linked SharedState outside the lock in a background task (STATE-48) |
| `statemgr/t13_fanout.py` | fan-out cost and lock pressure with `N` clients in one room |
| `statemgr/t14_redis_pool.py`, `t14b_redis_pool_paced.py` | the default Redis pool under 400 simultaneous / 1000 paced events and a 240-member room (STATE-47) |
| `statemgr/t15_executor.py` | state writes from `asyncio.to_thread`, `run_in_executor`, a `ThreadPoolExecutor`, `rx.run_in_thread`, and from threads inside background tasks (STATE-46) |
| `statemgr/t16_shared_legacy_token.py` | the 0.11 way of pushing to a SharedState (`rx.BaseStateToken(ident=room, cls=Room)`) (STATE-43) |

## Run

```bash
SB=<scratch> bash run.sh                     # every probe; VENV=<name> picks $SB/envs/<name> (default new)
SB=<scratch> bash run.sh t15_executor.py t14_redis_pool.py
```

The venv needs `reflex` and `redis`. The fixture's version guard (`assert "/envs/" in rx.__file__`) refuses a checkout.

## Expected (0.12.0, re-run 2026-12-10, redis-py 8.2.0; `expected/run-0.12.0.txt`)

Fixed rows (re-verify row 24), all three managers unless noted:

- **STATE-46** (`t15`): `asyncio.to_thread` and `rx.run_in_thread` write state from a worker thread, also inside a
  background task's `async with self`; a raw `run_in_executor` or `ThreadPoolExecutor` raises `ImmutableStateError`
  "S is read-only outside the event that holds its lock. If this runs in a worker thread, start it with
  `rx.run_in_thread` or `asyncio.to_thread` ...".
- **STATE-47** (`t14`, `t14b`, Redis): the app's client is a `BlockingConnectionPool` with `max_connections` 50;
  400 simultaneous first events all succeed, 1000 events arriving at 500, 2000 and 5000 per second all succeed, and
  one message in a 240-member room reaches all 240 with no fan-out failure.
- **STATE-48** (`t10`, `t11`): `get_state` of a linked SharedState outside the lock in a background task raises
  `ImmutableStateError` "Room is linked to a shared state, which a background task can only get inside
  `async with self`" on every manager; the client's private copy keeps its value (x=5), and unlink / relink / inc
  behave normally afterwards.

Open rows, as recorded on 0.12.0:

- STATE-52 (`t1`): `DEADLOCK (timeout 4s)` on every manager. STATE-51 (`t3`, 2000 joins): one event by the only
  connected client costs 2000 `is_token_connected` calls and `_linked_from` keeps 2001 tokens. STATE-49: `t6` loses
  the read-only `Auth.user` on Redis after the 3 s expiry (memory / disk keep it); `t12` restarts the disk manager with
  `user=''`. STATE-50 (`t5`): on Redis the mutable captured outside the lock is sent as a delta but not stored
  (memory / disk store it). STATE-53 (`t7`): memory and disk raise nothing and lose the value on restart; Redis raises
  `StateSerializationError`. STATE-43 (`t16`): the 0.11-style token writes an orphan state with no error and no
  update; `shared_state_token` reaches the member.
- `t2` (ABBA): no deadlock on memory and disk; on Redis it finished without a deadlock in one run and hit
  `LockExpiredError` after the 10 s lock expiry in another, so read its Redis line as timing-dependent.
- `t13` (200-member room) on Redis: one event reaches all 200; a burst of 20 messages from 20 members stores all 21
  but takes 11 s to drain, with "Lock ... was held too long" warnings (the blocking pool queues; compare STATE-45).
- `t4` / `t9`: background-task counts are exact everywhere (150, 30, and R=55 on the shared room: 16 after one refused
  `bg_other` write, then 18 + 20 + 1); on Redis, `b_fetch_inside_reuse` raises `ImmutableStateError` where memory and
  disk allow it. `t9`'s concurrent step used to build its events with `[...]*3`, which repeats the same coroutine
  objects so `gather` ran each once (R=25 against a label of 64); it now builds one coroutine per event.

Harness change from the a4 pass: `h.py` used to build the Redis manager on `Redis.from_url`, redis-py's own pool
(capped at 100 connections on redis-py 8), which made `t13` fail on Redis with "Too many connections" on 0.12.0. It now
uses `prerequisites.get_redis()`, the client an app gets, so the Redis results describe a real app on each version.

## 0.12.1 additions: Redis failure modes and `async with self` hand-off (1210/F-007, F-013, F-014, F-015, F-017)

Ports: Redis 8911 (shared with `run.sh`), password Redis **8912**, self-owned Redis **8913** (the probe starts and
kills it), refused port **8914** (must stay empty), prod server **3830**. Needs `redis-server` and `redis-cli` on
`PATH`; every password is a dummy (`rightpw`, `offpw`, `nopw`).

| file | what | IDs |
|---|---|---|
| `run_redis_events.sh [auth dead restart b2b open]` | stages `statemgr/` into `$W`, runs the in-process probes below with `$SB/envs/${VENV:-new}`, one output file per case in `$W/out/`, prints the result lines | |
| `statemgr/r_auth.py` | time until `get_redis_sync()` / `get_redis()` raise, for a refused port, wrong password, NOAUTH, unknown and disabled ACL users, NOPERM, WRONGTYPE, and an AuthorizationError injected into the connect | 1210/F-007 (#8327) |
| `statemgr/r_dead_modify.py` | one `modify_state` after its own Redis (8913) is killed | 1210/F-015 (open) |
| `statemgr/r_restart_notify.py` | a lock waiter across a Redis kill + restart (`OPLOCK=0/1`): poll interval and `notify-keyspace-events` after the restart | 1210/F-017 (open) |
| `statemgr/e_back_to_back.py <case>` | a fire-and-forget task doing 40 `async with self` blocks (0.5 s inside) back to back; `ticker_in` (no gap), `ticker_in_sleep001` (`await asyncio.sleep(0.01)` between blocks), `ticker_in_sleep0` (one `sleep(0)`): time until the next client event runs, count of "still waiting" warnings | 1210/F-014 (#8339) |
| `statemgr/e_open_block.py never` | a block that never exits: does the next event stall? | 1210/F-013 |
| `ev14/run_ev14.sh [venv]` | F-014 on a real prod server (`ev14/app`, Chromium through `$SB/envs/driver`): memory and Redis, with and without `EV14_GAP=0.01`, Redis 40 rounds + reload; then `authfail`: `reflex run --env prod` against a wrong password, an unknown user and a refused port | 1210/F-014, F-007 |

```bash
SB=<scratch> bash run_redis_events.sh                 # all groups, VENV=new; ~3 min
SB=<scratch> bash run_redis_events.sh auth b2b        # a subset
SB=<scratch> bash ev14/run_ev14.sh new                # ~4 min; needs $SB/envs/driver (playwright)
```

Expected. All recorded on **0.12.1a2** (redis-py 8.2.1) unless marked; the final carries the same state-manager and
Redis code, but these were not re-run on it:

- `auth`: refused still retried, about 4.2–4.8 s sync and async. Wrong password, NOAUTH, unknown ACL user, disabled
  ACL user: **0.00 s** sync and async, `AuthenticationError` (`invalid username-password pair or user is disabled.`;
  NOAUTH: `HELLO must be called with the client already authenticated, ...`). NOPERM (`NoPermissionError`) and
  WRONGTYPE (`ResponseError`) 0.00 s. Injected AuthorizationError: sync 0.00 s, async ~5.1 s as `ConnectionError`.
  That is informational: redis-py's async `connect_check_health` re-wraps it, and no real server raises it. Positive
  control 0.12.1a1: the four auth cases take 4.2–5.3 s (retried).
- `dead` (F-015, **open**): one `modify_state` takes 9.52 s / 8.99 s and raises `ConnectionError` chained on
  `ConnectionError` (0.12.1a1 9.19 s; 0.12.0 0.01 s). A fix shows a time near 0.
- `restart` (F-017, **open**, recorded on 0.12.1a1, same on 0.12.0): after the restart `notify-keyspace-events` is
  empty, so a waiter falls back to polling (1.0 s instead of 0.9 s); with `OPLOCK=1` it waits the full 4.0 s.
- `b2b` (F-014): `ticker_in` (memory and Redis): the next event runs after ~19.8 s with **exactly 1** warning; Redis
  also logs a `LockExpiredError`. The warning (logger `reflex_base.event.context`):
  > An event is still waiting after 10 `async with self` blocks of task(s) USER-W, and the client's next event waits
  > for it. A task that enters the state again right after leaving it keeps the event open: wait between the blocks,
  > for example with `await asyncio.sleep(0.01)` (a single `await asyncio.sleep(0)` is not enough), or run
  > long-running work in a background event.

  `ticker_in_sleep001`: 0.2 s, 0 warnings, all 40 ticks written. `ticker_in_sleep0`: 19.7–19.8 s, 1 warning (one
  `sleep(0)` does not help a block that awaits inside). Positive control 0.12.1a1: same times, **0** warnings. The
  hold itself is by design (deferred), only the warning was added.
- `open` (F-013): `next event STALLED > 25s; first event done=False`, memory and Redis (unchanged, by design).
- `ev14` (prod server): memory no gap: `inc` after 14.8 s, 1 warning (`task(s) EV14-WORKER`); memory gap 0.01: 0.2 s,
  0 warnings; Redis no gap: 14.7 s, 1 warning, 1 LockExpiredError; Redis gap: 0.2 s, 0 warnings, no errors; Redis
  40 rounds + reload: 19.8 s, live ticks 40, **ticks 0 after reload** (the task's writes are lost when its lock
  expires: known, by design), 1 warning, 1 LockExpiredError, no toast. 0.12.1a1: identical numbers, 0 warnings.
- `authfail`: wrong password and unknown user exit **rc=1 after about 2.0–2.4 s**, refused after about 7 s, each with
  `Unable to connect to Redis: invalid username-password pair or user is disabled.` (refused: `Unable to connect to Redis: Error 61 connecting to 127.0.0.1:8914. Connection refused.`; the errno and its text differ on Linux).
  0.12.1a1: rc 1 after 7.6 s for the auth cases.

Known: the first `reflex run` of `ev14` on a fresh copy installs `node_modules` (~1 min); the ACL `noperm` user
exists only for `auth`.
