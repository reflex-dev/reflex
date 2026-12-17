# lowimpact-runtime — verdicts for E2, E3, E4, R2, R3, S1, H1, H2 (0.12.1a1 vs 0.12.0)

No finding in this group needs a fix before 0.12.1. No PR opened.

Published packages only (`$SB/envs/new` = 0.12.1a1, `$SB/envs/prev` = 0.12.0), ports 3560-3561 / 8561, Redis 6390-6392.
Probes, drivers and trimmed outputs: `RUN/lowimpact-runtime/` (`probes/`, `drivers/`, `out/`). Line numbers are the
same on `v0.12.1a1` and main. Everything I started is stopped; `.web/` dirs deleted.

| finding | regression? | severity (mine) | verdict |
|---|---|---|---|
| E2 never-exiting shared block | behavior change, documented | low | DOCUMENT (reword changelog), DEFER a diagnostic warning |
| E2b starvation by back-to-back blocks (new, found here) | yes, narrow | low | DEFER (file) |
| E3 `rx.memo` pointer-event prop | no | low | DEFER |
| E4 socket events with extra args | no | low | DEFER (all socket handlers, not only `client_error`) |
| #8234 "bytes" wording | new feature nit | cosmetic | DEFER |
| R2 ~10 s to fail during a Redis outage | yes (timing, from #8138) | low | DEFER; #8327 does not change it |
| R3 keyspace notifications after a Redis restart | no | low by default, medium with oplock | DEFER + DOCUMENT the server-side setting |
| S1 upload without `Reflex-Backend-Url` | no (falls back to 0.12.0 behavior) | low | NOT A BUG |
| H1 only the first raising computed var reported | no (by design, #8011) | low | NOT A BUG (optional debug log) |
| H2 client nav to a route whose computed var raises | no | low | DEFER |

## E2 — a task that never leaves `async with self`, not awaited by its handler

**Evidence.** Browser, prod + Redis, 8 workers (`drivers/d_never2.py`, `out/never2-new.json`): on 0.12.1a1 the click
after `never_exits` is sent on the socket and not applied within 45 s; a second tab is unaffected; a reload recovers.
In-process (`probes/p_e2b.py`, `out/e2b-*.txt`), time until the tab's next event runs:

| scenario | 0.12.0 memory | 0.12.0 Redis | 0.12.1a1 memory | 0.12.1a1 Redis |
|---|---|---|---|---|
| `never`: task's block never exits | stalled | 9.8 s (lock expiry; the task's writes are never stored) | stalled | stalled |
| `handler_never`: the handler itself never returns | stalled | stalled | stalled | stalled |
| `long15`: one 15 s block, then exits | 14.8 s | 9.8 s, the task's writes silently lost | 14.7 s | 14.7 s, event fails with `LockExpiredError` |
| `ticker_out`: loop, sleep outside the block | 0.0 s | 0.0 s | 0.0 s | 0.0 s |
| `ticker_yield` / `ticker_yield0`: loop, any await between blocks | 0.0 s | 0.0 s | 0.0 s | 0.0 s |
| `ticker_in`: 40 back-to-back blocks, sleep inside, no await between | 0.3 s | 0.3 s | 19.8 s | 19.8 s, then `LockExpiredError` |

**Root cause.** #8252: a regular handler's `modify_state(shared=True)` lets the tasks it starts enter the state as
sharers (`reflex_base/state/node.py:836`), and the event waits for every sharer in
`EventContext._finish_inline_tasks` (`reflex_base/event/context.py:501`, `await asyncio.wait(pending)` at :535, no
bound). The event's task therefore never ends, and the per-token queue only dispatches the next event from the done
callback of the previous one (`event_processor.py:1294` `_finish_task` → :1183 `_dispatch_next_for_token`). The Redis
lock expiry is never reached: the next event is not waiting on Redis, it was never started. On 0.12.0 the handler
returned, the task then took the Redis lock itself, and the lock expired under it.

The original in-process probe (`p8252_lock.py never_exits`) reported "completed after 10 s" on both versions because
its handler returns before the task registers as a sharer; with one `await` in the handler (or a request id, as from
a browser) the task shares the lock and the stall is deterministic.

**Classification.** Behavior change, intended and in the changelog ("The event's result and the client's next event
now wait until every such task has left its `async with self` block, even one the handler did not wait for"). Low.
- What 0.12.0 "recovered" with was a Redis lock expiring under a live writer: the task's changes were dropped with
  no error. Memory and disk never recovered.
- A never-exiting shared block now behaves exactly like a handler that never returns, which stalls the tab on every
  version and every manager (`handler_never` row), also without a warning.
- For a finite long block the new behavior is the safer one: same wait as memory mode, and an explicit
  `LockExpiredError` naming the fix instead of a silent loss.

**Recommendation: DOCUMENT, no code change for 0.12.1.** Do not restore the expiry "recovery". Suggested addition to
the #8252 changelog entry on the train branch: "With Redis, an event kept open this way past `redis_lock_expiration`
fails with `LockExpiredError` and its changes are not stored."
A warning is worth having but is not a 0.12.1 item: it should cover any event that holds a client's queue for long
(a slow handler as much as a sharer), and adding a timer to `_finish_inline_tasks`, which every event passes
through, on the day of the final carries more risk than the diagnostic is worth. DEFER as an enhancement
("event X of client T has been running N s; later events of this client wait").

### E2b — back-to-back blocks keep the event open (new)

`ticker_in`: a fire-and-forget task that re-enters `async with self` with no `await` between blocks registers as a
sharer again (synchronously, `node.py:836`) before the handler's `asyncio.wait` wakes, so the drain loop in
`_finish_inline_tasks` never sees an empty set. The tab's events wait for the whole loop (forever for `while True`),
in memory mode too; with Redis the event then ends in `LockExpiredError` and its stored changes are lost. 0.12.0
interleaved other events every 0.3 s. One `await` between blocks (even `asyncio.sleep(0)`) avoids it.
Regression, narrow pattern (0.12.0, the only release that interleaved them, was tagged 2026-12-10), low.
**DEFER (file):** stop sharing with blocks entered after the handler returned, so they queue for the lock as on
0.12.0. That touches the inline-run interplay in the drain loop, so it is not a last-day change.

## E3 — `rx.memo` prop typed `rx.EventHandler[rx.event.pointer_event_spec]` delivers nulls

**Evidence.** Compiled output on 0.12.1a1 (`.web/app_components/evlock/evlock.jsx`): inside the memo the prop is
called with the already converted object, `onPressRxMemo({"client_x": _e?.["clientX"], "alt_key": _e?.["altKey"], …})`,
and the call site applies the same spec to that object again, reading `clientX`, `altKey`, … from it. Keys the spec
renames arrive null; `button`, `buttons`, `detail` survive. Recorded results identical on both versions
(`events-locking/drivers/out/click-{new,prev}.json`, `memoptr_m4/m5`).
**Classification.** Pre-existing, low: wrong data, no error; only memo props whose spec renames keys.
**Recommendation: DEFER.** The fix is in how a memo forwards an event prop (raw event in, spec applied once), not small.

## E4 — `client_error` with extra positional args logs a traceback; "bytes" wording

**Evidence.** Raw websocket (`probes/p_e4.py`), 0.12.1a1 prod: four tracebacks, one per frame:
`on_client_error() takes from 2 to 3 positional arguments but 5 were given`, the same for
`["client_error",{…},2]`, **and** `on_event() takes 3 positional arguments but 5 were given`,
`on_ping() takes 2 positional arguments but 4 were given`.
**Root cause.** python-socketio passes every element of the packet as a positional argument; the namespace handlers
have fixed signatures (`reflex/app.py:3048`, :3188, :3197).
**Classification.** Pre-existing, low. It is every socket handler, so widening `on_client_error` alone would not
stop a client from writing tracebacks to the log (the rate limits in `on_client_error` do not cover it either).
**Recommendation: DEFER** one arity guard for the namespace.

Wording: `reportEventTooLarge` (`packages/reflex-frontend/src/utils/state.js:1025`) always says "bytes"; on the
websocket transport `messageSize` counts code points, and the hydration message next to it (:1829) already picks the
unit. Cosmetic, **DEFER** (one-line change plus its vitest expectation).

## R2 — ~10 s to fail an event during a Redis outage

**Evidence.** `probes/p_r2.py` (Redis killed, then one `modify_state`):
- 0.12.1a1: 9.30 s = acquire 4.35 s + release 4.95 s (10.17 s in a second run), `ConnectionError` chained on `ConnectionError`.
- 0.12.1a1 with the client built as #8327 builds it (`FailFastRetry` from `fix/redis-retry-skip-auth-errors`, same
  backoff and retries): 10.06 s = 5.05 + 5.01. **#8327 does not change it**: it only stops retrying
  `AuthenticationError`/`AuthorizationError`; a refused connection is still retried in both calls.
- 0.12.0: 0.00 s (same two calls, no retry).

**Root cause.** `StateManagerRedis._lock` (`reflex/istate/manager/redis.py:1355-1364`): when `_wait_lock` fails, the
`except BaseException` path awaits `_release_lock` (:1361) before re-raising, and with #8138's retry policy
(`reflex/utils/prerequisites.py`, 8 retries, cap 1 s) that second command spends a full budget of its own. Its error
replaces the acquire's (same type and message).
**Classification.** Timing regression introduced by #8138, low: the event fails either way, about 5 s later than the
PR describes, and it stays at or just above the 10 s default lock expiration rather than below it.
**Recommendation: DEFER.** The release has a reason to exist (an acquire whose reply was lost may have set the
lock), so the fix is to give acquire and release one shared budget or run the release off the failing path, not to
drop it. Not a one-liner, and nothing is lost meanwhile.

## R3 — keyspace notifications are never re-enabled after a Redis restart

**Evidence.** `probes/p_restart_notify.py`, `probes/p_r3.py`:
- After a restart `notify-keyspace-events` is empty and stays empty; a cross-worker waiter falls back to the poll
  (1.007 s instead of 0.91 s here), identical on 0.12.0.
- With `REFLEX_OPLOCK_ENABLED` every contended acquisition waits the full hold time: 4.02 s instead of 0.91 s
  (`out/r3-oplock-new.txt`).
- How the subscriber behaves: 0.12.1a1 with a 1 s outage reconnects in place (`_subscribe_lock_updates` runs once,
  the pubsub resubscribes itself); with an 8 s outage, and on 0.12.0 always, the task restarts but skips the setting.

**Root cause.** `_enable_keyspace_notifications` returns early once `_redis_notify_keyspace_events_enabled` is set
(`redis.py:1118`), and it is only called when `_subscribe_lock_updates` starts (:1058). A restarted or failed-over
server has lost the runtime setting (`CONFIG SET` is neither persisted nor replicated).
**Classification.** Pre-existing. I rate it low in the default configuration, not medium: releases inside one
process are signalled locally, so only cross-worker contention is affected, and the cost is the poll interval
(`lock_expiration / 10`, 1 s by default; `redis.py:1316`). Medium only with the opt-in oplock, where the wait is the
full hold time (default 5 s). No correctness impact. It does matter more with #8138, whose purpose is to ride
through a failover without restarting the app.
**Recommendation: DEFER + DOCUMENT.** Dropping the cached flag is trivial but only covers outages longer than the
retry budget; the in-place reconnect, which is the #8138 case, needs a connect callback on the pubsub connection
(`connection.register_connect_callback`) and a test against a restarting server. Until then: set
`notify-keyspace-events` in the Redis server configuration (already required where `CONFIG SET` is refused) — worth
one line in the self-hosting docs or the #8138 release note.

## S1 — upload without the `Reflex-Backend-Url` header

Not re-run; confirmed in source against the recorded evidence (`sessions-urls/NOTES.md` §4).
**Root cause.** `_upload_router_data` returns no router data without a valid header
(`reflex_components_core/core/_upload.py:585`). The handler's `self.router.session.backend_url` then keeps the value
the state already holds (the one the client's socket reported), while `BackendEndpointVar._decode` reads only the
event's own router data and falls back to the configured url (`reflex_base/vars/sequence.py:1872-1878`).
**Classification.** Only a non-browser client or a frontend older than 0.12.1 sends no header, and the url it gets
is the configured one, which is what 0.12.0 returned for every upload. Low.
**Recommendation: NOT A BUG.** If consistency is wanted later, `_decode` could fall back to the state's session value.

## H1 — only the first raising computed var is reported per hydration

Not re-run (my driver step failed and I did not retry); confirmed in source.
`_report_hydration_error` sends `errors[0]` to telemetry and the backend exception handler and discards the rest
(`reflex/state.py:2154-2172`); the docstring gives the reason (dependent vars raise for the same cause and are
computed again for follow-up deltas). 0.12.0 failed the whole page load.
**Recommendation: NOT A BUG** (design of #8011). Optional later: log the other distinct errors at debug level.

## H2 — client-side navigation to a route whose computed var raises

**Evidence.** Re-run on 0.12.1a1 dev (`drivers/d_h.py`): full load `/item/1` → hydrated `true`, `item:1`; click to
`/item/bad` → URL changes, `is_hydrated` `false`, still `item:1`; full load of `/item/bad` → hydrated, `item:`.
Recorded as identical on 0.12.0 (`hydration-computed/results/hc-prev-dev.json` s19-s22); not re-run on prev.
**Root cause.** #8011 tolerates a raising var only while building the hydration snapshot; the navigation event
recomputes the var in an ordinary event delta, which fails the event (the PR's documented limit).
**Classification.** Pre-existing, low.
**Recommendation: DEFER.**
