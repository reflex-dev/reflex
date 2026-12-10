# Adversarial probe: uploads, state managers, events (reflex 0.12.0a4)

Date: 2026-12-09. Target: train branch `r/pre-2026.12.04-47424220534` at b8ba5b1, PyPI `reflex==0.12.0a4`
(reflex-base 0.12.0a4, reflex-components-core 0.12.0a2), Python 3.12, compared with `reflex==0.11.0`.
Investigation only: no PRs, no issues. Known findings (FINDING-001..041, issues #8189-#8200) are left out.
Repro scripts are next to this file in `uploads/`, `statemgr/` (harness `h.py`, `SM=memory|disk|redis`) and `events/`.

## Recommended before final

### A. State writes from a worker thread raise `ImmutableStateError` (MEDIUM-HIGH, regression)
Found independently by the state and the event investigations, re-run by me.

```python
class S(rx.State):
    n: int = 0
    def _load(self): self.n += 1          # blocking helper that writes state
    @rx.event
    async def go(self):
        await rx.run_in_thread(self._load)  # also loop.run_in_executor, ThreadPoolExecutor, threading.Thread
```

| Pattern | 0.12.0a4 | 0.11.0 |
|---|---|---|
| `asyncio.to_thread(self._load)` | ok | ok |
| `rx.run_in_thread(self._load)` | ImmutableStateError | ok |
| `loop.run_in_executor(None, self._load)` | ImmutableStateError | ok |
| `ThreadPoolExecutor.submit/map` | ImmutableStateError | ok |
| `threading.Thread(target=self._load)` | error in the thread, handler finishes, write lost | ok |
| background task: `async with self: await rx.run_in_thread(self._load)` | ImmutableStateError | ok |

Message: "S is read-only outside of the event that holds its lock. Use `async with self` to modify state." The handler
does hold the lock, and the advice cannot be followed from sync code. Cause: `_check_writable`
(`reflex_base/state/proxy.py:197-224`) finds the owner through a contextvar, and executor threads do not copy the
context; `rx.run_in_thread` (`reflex/utils/misc.py:89`) uses `run_in_executor`. The #7313 breaking note says nothing
about threads, and the dev blocking monitor tells users to move blocking work to a thread pool.
Repro: `SM=memory python statemgr/t15_executor.py`, `events/t8_threads.py` (0.11: `t8_threads11.py`).
Fix shape: make `rx.run_in_thread` run the function in `contextvars.copy_context()` (one line, documented public API);
for raw executors and threads either allow the write when the calling thread has no EventContext and the tree's lock
is held, or keep it and add a thread-specific message plus a line in the #7313 breaking note / upgrade guide.
Call: fix `rx.run_in_thread` and the note before final.

### B. redis-py 8 caps the default pool at 100 connections; Reflex assumes "uncapped" (HIGH impact, not a 0.12 code regression)
redis-py 8.0.0 changed the async pool default from 2**31 to 100. Reflex allows `redis >=6.4,<9.0`, so a fresh install
resolves 8.2.0. `get_redis()` (`reflex/utils/prerequisites.py:512`) calls `Redis.from_url(url)` with no cap when
`REFLEX_REDIS_MAX_CONNECTIONS` is unset, and its docstring calls that uncapped. 0.11.0 on redis-py 8 behaves the same.

| Scenario | redis-py 8.2.0 | redis-py 7.4.0 |
|---|---|---|
| 400 clients, one event each, same tick | 100 ok, 300 `MaxConnectionsError: Too many connections` | 400 ok |
| 1000 clients at 2000/s | 177 ok, 823 errors | 1000 ok |
| 1000 clients at 500/s | 1000 ok | 1000 ok |
| SharedState room, 240 linked clients, one message | 99 updated, 141 fan-out failures (only a warning in the log) | 240 updated |

Repro: `REFLEX_REDIS_URL=redis://localhost:8911 SM=redis python statemgr/t14_redis_pool.py` (re-run by me: 100 ok / 300 errors),
`t14b_redis_pool_paced.py`. Fix shape: pass an explicit `max_connections` on the default path, or default to a
`BlockingConnectionPool`. Call: one-line fix, worth taking for final since Redis is the production setup.

### C. Background task reading a linked `rx.SharedState` outside `async with self` corrupts the private copy (MEDIUM, regression)
```python
room = await self.get_state(Room)   # background task, outside the lock, Room is linked
v = room.x
async with self: ...
```
Memory and disk: the read returns the client's private copy (5 while the shared value is 99); entering `async with self`
then overwrites the private copy with the shared data and leaves it read-only. After `_unlink()` every write to that
state raises `ImmutableStateError`, even from a plain handler, and re-linking to the same token is a silent no-op.
Redis: the same line raises `ReflexRuntimeError: Cannot link shared state outside of _modify_linked_states context.`
0.11.0 raised a clear `ImmutableStateError ... Use async with self` on every manager.
Repro: `SM=memory|disk|redis python statemgr/t11_shared_bg_read.py`, `t10_shared_private_clobber.py` (re-run by me on memory, both versions).
Where: `reflex_base/state/node.py:840-860` (`_twins_in`), `:903`; `reflex/state.py:1622-1634`; `reflex/istate/shared.py:359`.
Fix shape: fail an unlocked `get_state` of a linked shared state the same way on all managers, and never swap a kept
instance in for a linked state in `_twins_in`. Call: fix if cheap; otherwise first patch release.

### D. Cheap hardening worth considering
- **Unknown event name logs the whole Event** (MEDIUM, pre-existing): `event_processor.py:1250` logs `entry.event`, which
  holds `router_data.headers` with Cookie and Authorization, the client token and the payload. In 0.12 the Cookie header
  carries the new HttpOnly session credential (inferred; the repro used a made-up cookie). Trigger: a stale tab after a
  deploy renamed a handler. Fix: log the event name and txid only. `events/t6_cookie_log.py`.
- **0.11-style shared-state push is silent after #8180** (LOW-MEDIUM): `app.modify_state(rx.BaseStateToken(ident="lobby", cls=Room), ...)`
  writes an orphan state, no error, no client update. A warning when `token.cls` is a SharedState and the ident is not
  `reflex-shared/...` would catch upgraders. `statemgr/t16_shared_legacy_token.py`.

## Not blocking (pre-existing unless noted)

State managers
- Redis: each substate key has its own TTL, refreshed only on write, so an active session loses substates it only reads
  (e.g. auth) after `redis_token_expiration` (1 h default). Disk has the same shape through mtime purge. `t6_partial_expiry.py`, `t12_disk_partial.py`. Good candidate for the next patch.
- Redis: a mutable captured outside the lock and mutated inside `async with self` sends a delta but is not saved
  (`t5_proxy.py`); one sub-case (list of another substate fetched outside the lock) raised in 0.11 and is silent in 0.12.
- `SharedState._linked_from` never forgets tokens: one event costs one `is_token_connected` check per token ever linked (`t3_linked_from.py`).
- `app.modify_state` for the handler's own token from inside its handler deadlocks on all managers (`t1_self_modify.py`).
- Unpicklable backend var: works with memory, logs only `Error processing write queue` on disk and loses the tree on restart, raises on Redis (`t7_pickle.py`).

Events
- Events with a non-string `name` leak one entry in `event_processor._futures` each, forever (20k messages: +72 MB), plus a traceback per message (`t2_hostile.py`).
- No per-token queue cap; queued events of a disconnected client stay queued (50k `slow` events: 46,757 still queued 8 s after disconnect) (`t3_flood.py`).
- python-socketio buffers binary attachments without limit (one socket: 78 to 427 MB) (`t5_rawws.py`). Upstream.
- New in 0.12, LOW: an awaited `rx.call_script` that starts during a reconnect blip raises `BrowserDisconnectedError` at once, while in-flight calls get the grace period (`pw_scriptloop.js`).
- Queued foreground events start and are cancelled during shutdown / hot reload (`t7_shutdown.py`).

Uploads (all LOW; #8181 held up)
- Sanitizer: 300k fuzzed names checked against Windows path rules (`uploads/fuzz.py`): no drive, root, `..`, colon, control
  character or device name survives; nothing escapes the upload dir. Leading-drive names lose two characters as in 0.11
  ("9:30 notes.txt" becomes "30 notes.txt").
- Documented chunked handler (docs/library/forms/upload.md) keeps one open file per filename until the upload ends, and the
  streaming parser has no part-count cap (Starlette's buffered parser caps at 1000 files). A 2.2 MB request with 20,000
  empty parts held 19,971 descriptors and hit `OSError: Too many open files`; with the usual 1024 limit about 110 KB is
  enough (`uploads/t_dos.py fds N`). Fix: cap file parts in `_UploadChunkMultipartParser` and close the previous handle in the docs example.
- `/_upload` returns 500 with a traceback for a handler without an upload parameter (`UploadValueError`) and for a chunked
  handler request without Content-Type (`KeyError`) (`uploads/t_basic.py`). Same family as FINDING-014.
- A chunked upload whose body ends without the closing boundary is accepted as complete (202).
- Bound upload args are not type-checked (`field: str` received a dict).
- Client disconnect cancels a running buffered handler and keeps its partial state writes; identical in 0.11.0 (`uploads/t_cmp.py`).

## Held up
- Uploads: oversized part headers and non-file fields are rejected (no memory growth with 300 MB); mid-upload disconnect
  cancels chunked handlers and closes their files; late or malformed args give 400; served files get `nosniff` and
  `attachment` (html, svg), symlinks and encoded `..` give 404; session check on every path.
- #8176 changes only the lockfile's filelock (dev tooling) and the tagless-checkout fallback version; no runtime surface.
- State: disk filename is `md5(token)`, so the token cannot steer the path; no key collisions; link / unlink / room switch
  keep private and shared values apart; concurrent increments from background tasks, regular events and two clients on a
  shared room are all kept; a shared token is rejected as a client token even with mode `off`.
- Events: private and undecorated-internal names are not callable; another client's token without its cookie gets a fresh
  token; malformed and deeply nested payloads cost one exception each; `result` spoofing needs the 122-bit id; offline
  clicks replay exactly once; chained and yielded events keep order; shutdown with background tasks takes 1.4 s.

## Limits of this pass
- State repros ran in-process with `REFLEX_SESSION_TOKEN_MODE=off` and a fake event namespace; no browser.
- No multi-worker Redis run, no oplock paths, no Python 3.13+/3.14t, no Windows run of the sanitizer (checked with `ntpath` / `PureWindowsPath`).
