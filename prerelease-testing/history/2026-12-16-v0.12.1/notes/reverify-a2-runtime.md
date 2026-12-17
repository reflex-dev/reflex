# Re-verify on 0.12.1a2, group `runtime` (FINDING-003, 007, 009, 014; sanity checks for 013 and 015)

Date: 2026-12-17. Host: macOS, Apple silicon. Ports used: 4140–4143 (prod single-port), Redis 6440, 6441, 6442 (6449 kept empty on purpose).

## Environment
- `a2`: reflex 0.12.1a2, reflex-base 0.12.1a2, reflex-components-core 0.12.1a1, radix 0.12.1a2, redis-py 8.2.1, granian 2.8.10, Python 3.13.
- `new` (positive control, a1): reflex 0.12.1a1, redis-py 8.2.1, granian 2.8.10, Python 3.12.
- `prev` (0.12.0) was used only for the FINDING-015 baseline.
- Before the runs I checked that the fixes are in the a2 wheel: `Granian.shutdown` sets `wrk.interrupt_by_parent = True` (reflex/utils/exec.py:1252), `reflex/utils/_redis_retry.py` exists, the compiler message is at compiler.py:1394, and `SHARER_ROUNDS_WARNING = 10` is in reflex_base/event/context.py.
- Every app, probe and rxconfig asserts `/envs/<EXPECT_VENV>/` in `reflex.__file__`. Everything ran from `$SB/rv/runtime/...`, never from a checkout.

Setup to rerun (the scripts use absolute `$SB/rv/runtime` paths):
```
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
rsync -a <this dir>/ $SB/rv/runtime/ && cp -r $SB/rv/runtime/sig/app_a2 $SB/rv/runtime/sig/app_new && cp -r $SB/rv/runtime/evt/app $SB/rv/runtime/evt/app_new
sed -i '' 's/"a2")}/"new")}/' $SB/rv/runtime/sig/app_new/rxconfig.py   # guard default only; EXPECT_VENV is set by the scripts anyway
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$HOME/.bun/bin:$PATH REFLEX_TELEMETRY_ENABLED=false
```

## 1. FINDING-003: prod group signals (fix #8334)
The original probe `build-plugins-cli/scripts/sig_probe.py` is unchanged apart from `Unexpected` and `worker` added to the log-tail filter. It starts `reflex run --env prod --frontend-port P --backend-port P` in its own session, waits for /ping, sends the signal plan, samples the exit code, the group's process count and the port at +1/3/6/10/15/25 s, then SIGKILLs the group. Worker count is set with `GRANIAN_WORKERS` (memory mode, so 1 by default). The process count before the signal (3 = reflex + granian supervisor + 1 worker, 4 = 2 workers) is recorded in `sig/logs/sig_results.jsonl`.
```
sig/scripts/sig_run.sh new 4140 "" "a1_group_INT_w1 group INT@0 GRANIAN_WORKERS=1" "a1_group_TERM_w2 group TERM@0 GRANIAN_WORKERS=2"
sig/scripts/sig_run.sh a2 4141 "" "a2_group_INT_w1 group INT@0 GRANIAN_WORKERS=1" "a2_group_TERM_w1 group TERM@0 GRANIAN_WORKERS=1" \
   "a2_group_INT_w2 group INT@0 GRANIAN_WORKERS=2" "a2_group_TERM_w2 group TERM@0 GRANIAN_WORKERS=2" \
   "a2_pid_INT_w1 pid INT@0 GRANIAN_WORKERS=1" "a2_group_INT_w1_run2 group INT@0 GRANIAN_WORKERS=1"
sig/scripts/sig_run.sh a2 4141 async "a2_hang_group_INTx2 group INT@0,INT@2 GRANIAN_WORKERS=1" \
   "a2_hang_group_TERMx2 group TERM@0,TERM@2 GRANIAN_WORKERS=2" "a2_hang_pid_INTx2 pid INT@0,INT@2 GRANIAN_WORKERS=1"
```
| case | a1 (control) | a2 |
|---|---|---|
| group SIGINT, 1 worker | exit 1, `[ERROR] Unexpected exit from worker-1` | exit 0, no error (2 runs) |
| group SIGTERM, 1 worker | — | exit 0, no error |
| group SIGINT, 2 workers | — | exit 0, no error |
| group SIGTERM, 2 workers | exit 1, "Unexpected exit" from worker-1 and worker-2 | exit 0, no error |
| SIGINT to the pid only | — | exit 0 |
| hanging cleanup, INT then INT +2 s, group | — | `Forced exit: the cleanup did not finish.`, exit 130, 0 processes left, port free |
| hanging cleanup, TERM then TERM +2 s, group, 2 workers | — | forced exit 143, 0 left |
| hanging cleanup, INT then INT +2 s, pid only | — | forced exit 130, 0 left |

Extra evidence: when `srv_stop.sh` (SIGTERM to the group) stopped the prod+Redis servers in section 4 (9 workers), the a1 log has 6 "Unexpected exit" lines (`evt/out/srv_new_redis_40r.log`) and every a2 log has 0.

## 2. FINDING-007: Redis authentication errors are retried (fix #8327)
Password Redis: `redis-server --port 6440 --bind 127.0.0.1 --save '' --appendonly no --requirepass rightpw`, then
`ACL SETUSER offuser off '>offpw' '~*' '+@all'`, `ACL SETUSER noperm on '>nopw' '~*' '-@all'` and `LPUSH wt a`. Nothing listens on 6449.
`cd redis && EXPECT_VENV=<v> $SB/envs/<v>/bin/python p_auth.py` (a copy of `shared-redis/probes/p_redis_errors.py` with more cases) times `prerequisites.get_redis_sync().ping()` and `get_redis()` ping per case: `out_auth_{new,a2}.txt`.

| case | a1 sync / async | a2 sync / async |
|---|---|---|
| refused (nothing on the port) | 4.72 / 4.42 s, ConnectionError | 4.76 / 4.77 s (still retried, as intended) |
| wrong password | 5.16 / 4.24 s, AuthenticationError | **0.00 / 0.00 s** |
| no password (NOAUTH) | 5.20 / 4.63 s | **0.00 / 0.00 s** |
| unknown ACL user | 4.86 / 4.61 s | **0.00 / 0.00 s** |
| disabled ACL user (`off`) | 5.32 / 4.69 s | **0.00 / 0.00 s** |
| ACL user without permissions (NOPERM → NoPermissionError, a ResponseError) | 0.00 / 0.00 s | 0.00 / 0.00 s |
| WRONGTYPE | 0.00 / 0.00 s | 0.00 / 0.00 s |
| injected `AuthorizationError` inside `Connection._connect` (synthetic) | 5.00 s / 5.10 s | **0.00 s** / 5.08 s, raised as ConnectionError |

**AuthorizationError:** a plain redis-server cannot produce one. It answers a wrong or unknown ACL user with WRONGPASS (AuthenticationError) and a missing permission with NOPERM (NoPermissionError). redis-py raises `AuthorizationError` only from its OCSP check in `redis/ocsp.py`, which only the sync SSL connection uses. To exercise the fix anyway I injected the error at the retried socket-connect step:
- Sync client: fails at once on a2 and takes 5 s on a1. This is fixed, and it is the only path that can really raise the error.
- Async client: redis-py 8.2.1's `redis/asyncio/connection.py` `connect_check_health` re-wraps any `_connect` exception as a plain `ConnectionError` before the outer `connect()` retry sees it. reflex's `FailFastRetry` therefore cannot recognise it, and it is retried for about 5 s on both versions.

Real auth errors arrive in the handshake (`on_connect`) and fail fast in both clients. The async gap is reachable only by injection, since redis.asyncio has no OCSP, so I did not count it as a finding. Debug trace: the run printed it with `traceback.print_stack`, and the dbg script was not kept.

End to end, `reflex run --env prod --frontend-port 4142 --backend-port 4142` with `REFLEX_REDIS_URL` set (sig app; elapsed includes startup):
| URL | a1 | a2 |
|---|---|---|
| `redis://:wrongpw@127.0.0.1:6440` | rc 1 after 7.6 s | rc 1 after 2.4 s and 2.1 s |
| `redis://nosuchuser:x@...:6440` | — | rc 1 after 2.0 s |
| `redis://127.0.0.1:6449` (refused) | rc 1 after 7.4 s | rc 1 after 7.0 s (retry kept) |

The message is unchanged: `Unable to connect to Redis: invalid username-password pair or user is disabled.` (`redis/prodrun_*.log`). The earlier pass measured prev at 2.6 s, so a2 is back to prev's timing.

## 3. FINDING-009: `enable_state=False` error text (fix #8332)
`nostate/run_ns.sh <v> state_in_page state_in_memo_comp state_in_app_wrap state_in_rx_memo lib_state_rendered static` and `nostate/run_ns.sh a2 prod state_in_page`. The fixture is copied from `vars-compiler/nostate` with only `SB=` changed. It runs `reflex compile --no-rich`, and the logs are in `nostate/out/`.
- a1: rc 1, `reflex_base.utils.exceptions.ReflexRuntimeError: To access rx.State in frontend components, at least one subclass of rx.State must be defined in the app.`
- a2, all 5 state-reading scenarios, dev and prod: rc 1, full message:
  `reflex_base.utils.exceptions.ReflexRuntimeError: To access rx.State in frontend components, the app must enable state: remove enable_state=False from rx.App().`
- `static` (no state reads, with literal "useStateContext(" text): rc 0 on both, so there is no false positive.
- Unchanged from a1: the error is printed as a raw traceback that ends in `compiler.py:1396 _check_no_state_reads`.

## 4. FINDING-014: back-to-back `async with self` (warning #8339; the bug is deferred)
In-process, on the original `p_e2b.py` harness (`h.py` from events-locking): `cd evt && PYTHONUNBUFFERED=1 SM=<memory|redis> QA_REDIS_URL=redis://127.0.0.1:6442 EXPECT_VENV=<v> $SB/envs/<v>/bin/python p_014.py <scenario>`.
The `ticker_in` scenario is the original repro: a fire-and-forget task with 40 rounds of `async with self: ticks += 1; await asyncio.sleep(0.5)` and no wait between blocks. `p_014.py` adds a logging handler that captures every WARNING or higher record.

| scenario | SM | a1 | a2 |
|---|---|---|---|
| ticker_in (original) | memory | next event after 19.7 s, 0 warnings | next event after 19.8 s, **exactly 1 warning** |
| ticker_in | redis | 19.8 s, first event LockExpiredError, 0 warnings | 19.8 s, LockExpiredError, **exactly 1 warning** |
| + `await asyncio.sleep(0.01)` between blocks | memory | 0.2 s, 0 warnings | **0.2 s, 0 warnings**, task completes 40/40 |
| + `await asyncio.sleep(0.01)` between blocks | redis | 0.2 s, 0 warnings | **0.2 s, 0 warnings**, no LockExpiredError |
| + one `await asyncio.sleep(0)` between blocks | memory | 19.8 s, 0 warnings | 19.7 s, 1 warning |
| + one `await asyncio.sleep(0)` between blocks | redis | 19.8 s, LockExpiredError | 19.8 s, LockExpiredError, 1 warning |

The full warning text on a2 (logger `reflex_base.event.context`):
> An event is still waiting after 10 `async with self` blocks of task(s) USER-W, and the client's next event waits for it. A task that enters the state again right after leaving it keeps the event open: wait between the blocks, for example with `await asyncio.sleep(0.01)` (a single `await asyncio.sleep(0)` is not enough), or run long-running work in a background event.

Real prod server, default log level, Chromium (`evt/app` = ev14, `evt/drive_ev14.py`, `evt/drive_ev14_reload.py`). Start with
`$SB/bin/srv_start.sh $SB/envs/a2 $SB/rv/runtime/evt/app <log> http://localhost:4143/ 400 -- run --env prod --frontend-port 4143 --backend-port 4143`, with `EXPECT_VENV=a2 REFLEX_API_URL=http://localhost:4143`, `EV14_GAP` (unset means no wait; `0.01`), `EV14_ROUNDS` (default 30) and optionally `REFLEX_REDIS_URL=redis://127.0.0.1:6442`.
The driver clicks `start`, then `inc` 0.3 s later, and times until `#n` shows 1.
| server | a2 result |
|---|---|
| memory, no gap, 30 rounds | inc applied after 14.8 s; backend log has 1 `Warning: An event is still waiting after 10 ... task(s) EV14-WORKER ...` |
| memory, gap 0.01 | inc after 0.2 s; 0 warnings |
| Redis (9 workers), no gap, 30 rounds | inc after 14.7 s; 1 warning; `LockExpiredError` traceback in the log |
| Redis, gap 0.01 | inc after 0.2 s; 0 warnings, no errors |
| Redis, no gap, 40 rounds (+ reload) | inc after 19.8 s; live ticks 40, **ticks 0 after reload** (task writes lost); 1 warning; 1 LockExpiredError; no toast; browser console clean |
| a1, Redis, no gap, 40 rounds (+ reload) | identical numbers; 0 warnings; 1 LockExpiredError |

FINDINGS.md says for FINDING-014: "One `await asyncio.sleep(0)` between blocks avoids it." That holds only for a block with no await inside (`ticker_yield0`). For the original repro (`ticker_in`, which awaits inside the block) one `sleep(0)` does not help on a1 or a2. The new warning text says so correctly, and `sleep(0.01)` works.

## 5. Sanity checks (expected unchanged)
- FINDING-013, never-exiting block under Redis (`cd evt && WAIT=25 SM=redis QA_REDIS_URL=redis://127.0.0.1:6442 EXPECT_VENV=<v> python p_e2b.py never`): a1 and a2 both give `next event STALLED > 25s; first event done=False`, so this is unchanged. A block that outlives the 10 s lock ends in `LockExpiredError` and its writes are lost on both versions (section 4, 15 s and 20 s runs).
- FINDING-015, `cd redis && PORT=6441 EXPECT_VENV=<v> python p_dead_modify.py` (owns Redis 6441, kills it, then one `modify_state`): prev 0.01 s; a1 9.19 s; a2 9.52 s and 8.99 s. The error is `ConnectionError` with context `ConnectionError`, so this is unchanged (deferred).

## Cleanup
I stopped every server I started by its process group: 11 sig_probe runs were SIGKILLed by the probe, and 6 srv_start runs were stopped with `srv_stop.sh`. I also stopped the 3 Redis instances (6440, 6441 self-owned, 6442). Nothing is listening on 4140–4159, 9140–9159 or 6440–6449. The only reflex server still running (port 4100, pid 10426) was not started by this group. I deleted the `.web/` directories.
