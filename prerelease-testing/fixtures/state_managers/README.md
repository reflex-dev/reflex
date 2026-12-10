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
