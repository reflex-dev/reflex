# Findings — reflex 0.12.1a1 pre-release testing (2026-12-16)

**Method.** Every check ran against packages installed from PyPI into isolated venvs, never against the checkout:
- `new`: reflex[db]==0.12.1a1 and its train.
- `prev`: 0.12.0, with every sibling held to the 0.12.0 era.
- `new-ent` / `prev-ent`: the same two, plus reflex-enterprise[mcp]==0.10.0.

Features were exercised end to end in real apps driven by Playwright/Chromium, in dev and prod, with the memory and Redis state managers. Every claimed issue was baselined on 0.12.0. Twelve exploration clusters ran, each with a reserved port range: Fable 5.2 medium for the trickiest areas, Opus 5.5 medium/high for the rest. After them:
- one verifier per finding-bearing cluster;
- two lower-impact validators (Fable medium for runtime/state, Opus medium for compiler/CLI);
- fix agents for the regressions.

Codex gpt-6.3-astra reviewed the fix PRs independently. Per-cluster summaries are in `reports/`, and raw evidence (apps, drivers, probes, logs) is in each `<cluster>/` directory.

**Departure from independence.** The orchestrator re-scoped some fixes after maintainer decisions:
- C1 (#8328): the behaviour change is deferred to 0.13.
- #8327: reworked to a private module, with its own news fragment.

Both PRs were then reviewed by Codex.

## Versions under test
- From `r/pre-2026.12.16-49950470818` @ `1ab833f30` (tag `v0.12.1a1`):
  - reflex, reflex-base and reflex-components-core 0.12.1a1;
  - reflex-components-radix 0.12.1a1, reflex-components-sonner 0.10.2a1, reflex-components-dataeditor 0.10.3a1, reflex-components-plotly 0.11.1a1;
  - reflex-otel 0.2.2a1.
- Finals released from main just before the train: reflex-hosting-cli 0.2.9, reflex-workflow 0.2.1, reflex-feedback 0.1.0.
- `check_release_versions.py --ref v0.12.1a1`: 22/22 published (wheel and sdist).
- All 64 changed Python files are byte-identical between the tag and the install. The 7 changed frontend files are identical to `reflex_base/.templates/web`.
- Downstream: reflex-enterprise 0.10.0 (PyPI).
- Environment: macOS (Darwin 27.2, arm64), 10 CPUs and 16 GB RAM. Node 22.22.3, Python 3.11–3.14, Playwright 1.66 Chromium, Redis 7, granian 2.8.10.

## Executive summary
**What works.** Every headline changelog item was verified in the browser, and all of them pass:
- #8187 `router.session.backend_url` and server-side URL resolution: 42 hostile values, no cross-client exposure, and parity across websocket, REST and MCP in rxe.
- #8252: tasks share their handler's lock. Ten deadlock scenarios from 0.12.0 now complete.
- #8224 SharedState linking: 113/113 on every manager with no leaks; prev scored 81/113 and leaked.
- #6126 disconnect watchers.
- #8011 and #8269: hydration with a raising computed var, and route-arg dependencies, which are about 30x faster.
- #8078 and #8271 (events).
- #8234: oversized events are refused.
- StringVar operations: 707/707 cases match Python; prev had 104 differences.
- #7882 duplicate routes, #7630 `enable_state`, #8285 deterministic compile.
- Radix and sonner component changes.
- The CSS minifier, scroll restoration and plugin head order.
- #7906: a repeated Ctrl-C forces the exit.
- Vite 8.3.8, both fresh and upgraded in place.
- 7 reflex-examples apps upgrade with no change.
- The rxe 0.10.0 demos.

**What blocked the release, and its fix status.** One HIGH regression and four MEDIUM regressions; all have open fix PRs labelled `release-train`.
- FINDING-001 (HIGH): reflex-enterprise apps with AuthPlugin and a dynamic route crash at startup. Fixed by #8336.
- FINDING-002 (MEDIUM): the `reflex` wheel keeps old floors on the re-released leaf packages. Fixed by #8329.
- FINDING-003 (MEDIUM): in prod, Ctrl-C or SIGTERM to the process group exits 1. Fixed by #8334.
- FINDING-004 (MEDIUM): untyped submit buttons inside a dialog close no longer submit. Fixed by #8328, which defers the change to 0.13.
- FINDING-005 (MEDIUM): with an older opentelemetry-sdk, reflex-otel claims the SDK is not installed, and there is zero telemetry. Fixed by #8330.

**Severity histogram (actionable findings):** 1 high, 4 medium, 18 low. In addition, 8 claims were refuted or reclassified (listed below).

Index:
- FINDING-001: rxe AuthPlugin + dynamic route crashes at startup (HIGH, regression) — #8336
- FINDING-002: `reflex` keeps old floors on re-released leaf packages (MEDIUM, regression of PKG-05) — #8329
- FINDING-003: prod group SIGINT/SIGTERM exits 1 with "Unexpected exit from worker-1" (MEDIUM, regression) — #8334
- FINDING-004: untyped submitters in `rx.dialog.close` / `alert_dialog.action` stop submitting (MEDIUM, regression, maintainer-deferred) — #8328
- FINDING-005: older opentelemetry-sdk reported as "not installed"; zero telemetry (MEDIUM, regression) — #8330
- FINDING-006: inline `rx.toast.provider` loses Radix theme tokens (LOW, regression, narrowed) — #8326
- FINDING-007: Redis authentication errors retried with backoff (LOW, regression) — #8327
- FINDING-008: PostCSS pin below Vite 8.3.8's range, so a second copy is installed (LOW, regression) — #8331
- FINDING-009: `enable_state=False` error asks for an `rx.State` subclass the app already has (LOW, newly reachable) — #8332
- FINDING-010: `reflex cloud scan` uploads `reflex.db` (LOW, pre-existing, privacy) — #8333
- FINDING-011: reflex-otel instrumentation floors unsatisfiable with api>=1.37 (LOW, regression) — #8330
- FINDING-012: `StringVar.replace` no longer expands `$1`/`$&` (LOW, documented break; release-note wording)
- FINDING-013: a block that never exits `async with self` stalls the tab under Redis (LOW, documented behaviour change)
- FINDING-014: back-to-back `async with self` blocks with no await keep the event open (LOW, regression, narrow)
- FINDING-015: about 10 s to fail an event during a Redis outage (LOW, timing regression from #8138)
- FINDING-016: keyword-partial trigger argument binds to the first unbound parameter (LOW, documented by #8078)
- FINDING-017: keyspace notifications are not re-enabled after a Redis restart (LOW; MEDIUM with oplock; pre-existing)
- FINDING-018: the esbuild CSS minifier loses precision with TailwindV4Plugin (LOW, new setting, doc overclaims)
- FINDING-019: `path_ops.rm` leaves `.web/node_modules` mode 0200, so every later init fails (LOW, pre-existing)
- FINDING-020: `reflex init` fetches AGENTS.md from a feature-branch URL (LOW, pre-existing)
- FINDING-021: rxe AuthPlugin dynamic route renders without the route arg (`/post/7` shows "post") (LOW, pre-existing, downstream)
- FINDING-022: other pre-existing low issues: V2, D1, D2, E3, E4, H2, PKG-16, gunicorn orphans, stale Tailwind postcss config, "bytes" wording (see the end of this file)

## Re-verification table
| registry id | what | positive control | new result | cluster |
|---|---|---|---|---|
| SESS-01 / SESS-06 / SESS-16 | session / proxy / fixation | 0.12.0 reproduces | fixed | sessions-urls |
| SESS-09 | — | 0.12.0 | changed: now warns | sessions-urls |
| STATE-46 / STATE-47 | lock sharing deadlocks | 0.12.0 deadlocks | fixed | events-locking, shared-redis |
| EVT-06 / EVT-02 | event ordering / args | 0.12.0 | fixed | events-locking |
| EVT-04, STATE-48, SESS-05 | Redis state / token | 0.12.0 | still fixed | shared-redis |
| HYD-01 / 02 / 08 / 09 | hydration | 0.12.0 fails page load | fixed | hydration-computed |
| STATE-05, STATE-11..19 | var operations | 0.12.0 (104 diffs) | fixed | vars-compiler |
| CMP-31, CMP-11 | components | 0.12.0 | fixed | components |
| CLI-16 | backend refuses while module broken | 0.9.12a1 times out | fixed | build-plugins-cli |
| PKG-08 / PKG-09 | db / migrations | 0.12.0 | fixed | db-harness-breaking |
| PKG-05 | sibling floors | — | **regressed** (FINDING-002) | packaging, upgrade |
| PKG-16 | core sdist drops `upload.pyi` | 0.12.0a1 same | still broken; self-heals at final | packaging |
| ENT-16 / DOC-14 | REST/MCP leak client_token/session_id | 0.12.0 | fixed | enterprise |
| ENT-29, ENT-30, ENT-42 | AG Grid coldefs / cross-tab logout / SSRM | 0.12.0 | fixed | enterprise |
| ENT-26 | POST `/_reflex/mcp` without slash gives 405 | — | unchanged (open) | enterprise |

## FINDING-001: rxe AuthPlugin app with a dynamic route crashes at startup (HIGH)
- Cluster: `enterprise` | Regression vs 0.12.0: yes | Verifier: CONFIRMED (fix agent reproduced it and confirmed the root cause on both sides)
- Repro: `cp -R enterprise/src/dynroute <tmp> && cd <tmp>/dynroute && CI=true REFLEX_TELEMETRY_ENABLED=false $SB/envs/new-ent/bin/reflex compile --dry`. The app is 25 lines: `rxe.Config` with AuthPlugin and pages `/` and `/post/[pid]`. The `vauthd` fixture and `probes/addvar_probe.py` fail the same way. prev-ent: Success.
- Evidence: `TypeError: _init_cookie_dependencies() takes 1 positional argument but 2 positional arguments (and 1 keyword-only argument) were given`, raised from `app.add_page` (`enterprise/dynroute-dev-new-traceback.txt`).
- Root cause: #8269 changed `BaseState._init_var_dependency_dicts(cls)` to `(cls, added_vars=None)`, and `_update_substate_vars` (`reflex/state.py` ~1340) passes `added_vars`. rxe 0.10.0's `HTTPCookie.__set_name__` replaces that hook on the cookie owner with `classmethod(partial(_init_cookie_dependencies, original=...))`, which accepts only `cls`. rxe sets no upper bound on reflex.
- Fix: #8336.
  - The hook is argument-free again; the incremental analysis moved to `_analyze_var_dependencies(added_vars)`.
  - A replaced hook is called with no arguments, which gives a full analysis, as on 0.12.0.
  - Verified on a fresh venv with rxe 0.10.0: dynroute and vauthd compile, the addvar probe passes, and cookie dependency tables and recompute values are identical to 0.12.0.
  - rxe follow-up: forward `*args, **kwargs`, and stop patching the private hook.

## FINDING-002: `reflex` keeps old floors on re-released leaf packages (MEDIUM)
- Cluster: `packaging` (also seen by `upgrade`) | Regression vs 0.12.0: yes (PKG-05 again) | Verifier: CONFIRMED
- Repro: `pip install reflex==0.12.1a1` in a venv that already has 0.12.0's leaves, or `pip install -U reflex`. Then `pip show reflex-components-radix` shows 0.12.0.
- Evidence: the reflex wheel requires `radix>=0.12.0, sonner>=0.10.1, dataeditor>=0.10.2, plotly>=0.11.0`, so stock upgrades never receive the leaf fixes (#8233, #8279/#8249, #8040/#8059, #8253).
- Fix: #8329 raises the root floors to the train's `.dev0` versions; release materialization lifts them to the published versions.
- Ordering constraint: base and the 4 leaves must be released before core, and core before reflex.

## FINDING-003: prod group SIGINT/SIGTERM exits 1 (MEDIUM)
- Cluster: `build-plugins-cli` | Regression vs 0.12.0: yes (from #7906) | Verifier: CONFIRMED by the fix agent with instrumentation
- Repro: `build-plugins-cli/scripts/sig_matrix.sh new <app> <port> "" "t group INT@0"` (runs `reflex run --env prod` in its own process group, then `kill -INT -- -<pgid>`).
- Evidence: `logs/sig_results.jsonl`. New: exit 1 and `[ERROR] Unexpected exit from worker-1`. Prev: exit 0. SIGINT to the pid alone exits 0 on both.
- Root cause: the #7906 `Granian.shutdown` override (`reflex/utils/exec.py` ~1236) runs `on_shutdown` (a process-tree walk, about 30 ms) before `super().shutdown()`. The worker exits on its own signal before granian marks it `interrupt_by_parent`, so granian counts a crash and calls `sys.exit(1)`.
- Fix: #8334 marks workers `interrupt_by_parent` before `on_shutdown`.
  - Group INT and TERM exit 0, with 1 and 2 workers.
  - #7906's forced-exit behaviour is preserved: exit 130/143 with 0 processes left.

## FINDING-004: untyped submitters inside `rx.dialog.close` / `alert_dialog.action` stop submitting (MEDIUM)
- Cluster: `components` | Regression vs 0.12.0: yes | Verifier: RECLASSIFIED. The change is intended by #8233, but the breaking note names the wrong buttons, and data is lost silently.
- Repro: a form inside a dialog whose Save button has `on_click` but no `type`, or is nested in an hstack, inside `rx.dialog.close`. Neither clicking it nor pressing Enter submits on 0.12.1a1.
- Maintainer decision (2026-12-16): defer the break to 0.13.
- Fix: #8328.
  - `type="submit"` buttons get the reliability fix.
  - Untyped submitters behave as on 0.12.0, with a once-per-page deprecation warning that fires only when the submission went through.
  - The breaking fragment is replaced by a deprecation fragment.

## FINDING-005: older opentelemetry-sdk reported as "not installed", zero telemetry (MEDIUM)
- Cluster: `otel-workflow` | Regression vs 0.12.0: yes (from #8115's api>=1.37 floor) | Verifier: CONFIRMED
- Repro: a venv with SDK and exporter 1.36.0, then `pip install -U --pre reflex-otel` installs API 1.46.1 while the SDK stays at 1.36.0. Run an app with `OTEL_TRACES_EXPORTER` set.
- Evidence: `ModuleNotFoundError: opentelemetry._events` is caught, and `instrument()` logs "opentelemetry-sdk is not installed; nothing is exported". 0.2.1 exported traces and metrics in the same environment.
- Fix: #8330.
  - The diagnosis names both versions and the import error, and gives the right advice.
  - Partial-initialization blame is fixed.
  - Instrumentation floors are raised to 0.58b0 (FINDING-011).
  - The README is corrected; it also covers O2 and O3.

## FINDING-006: inline `rx.toast.provider` loses Radix theme tokens (LOW)
- Cluster: `components` | Regression vs 0.12.0: yes, for inline providers only | Verifier: NARROWED from medium. The app-level toaster was already outside `.radix-themes` on 0.12.0.
- Evidence: after #8279 portals the provider to `<body>`, toast styles that use `rx.color("accent", 3)` render transparent.
- Fix: #8326 mirrors the nearest enclosing theme's attributes on a `reflex-toast-portal` element. Known limit: the panel background can differ under nested themes that switch appearance. The release note was narrowed to match.

## FINDING-007: Redis authentication errors are retried (LOW)
- Cluster: `shared-redis` | Regression: yes (#8138) | Verifier: CONFIRMED
- `AuthenticationError` and `AuthorizationError` subclass redis `ConnectionError`, so a wrong password is retried for about 5 s, contrary to the changelog.
- Fix: #8327 adds fail-fast retry classes in a private `reflex/utils/_redis_retry.py`, with its own news fragment. The test is compatible with redis-py 6.4.

## FINDING-008: PostCSS pin below Vite 8.3.8's range (LOW)
- Cluster: `upgrade` | Regression: yes (#8317) | Verifier: CONFIRMED (`npm view vite@8.3.8 dependencies.postcss` gives `^8.5.32`)
- Reflex pins postcss 8.5.30, so npm nests postcss 8.5.35 under `node_modules/vite` in every app.
- Fix: #8331 pins 8.5.35.

## FINDING-009: `enable_state=False` error text is misleading (LOW)
- Cluster: `vars-compiler` | Regression: the text is pre-existing but newly reachable through #7630 in 5 upgrade scenarios | Verifier: CONFIRMED
- `reflex/compiler/compiler.py` ~1390 says "at least one subclass of rx.State must be defined", but the only reachable cause is `rx.App(enable_state=False)`.
- Fix: #8332 changes the message only.

## FINDING-010: `reflex cloud scan` uploads `reflex.db` (LOW, privacy)
- Cluster: `packaging` | Regression: no (hosting-cli 0.2.8) | Verifier: CONFIRMED; risk rated moderate.
- The upload goes over TLS to Reflex's authenticated review endpoint, but `reflex deploy` skips `.db`, and the 0.2.8 changelog promised parity.
- Fix: #8333 (ships with hosting-cli, independent of reflex 0.12.1). Following symlinks matches `reflex deploy`: not a bug in scan.

## FINDING-011: reflex-otel instrumentation floors unsatisfiable with api>=1.37 (LOW)
- Cluster: `packaging` / `otel-workflow` | Regression: yes (#8115)
- `>=0.49b0` resolves to semantic-conventions that pin API versions below 1.37; the real floor is 0.58b0.
- Fix: included in #8330.

## FINDING-012: `StringVar.replace` no longer expands `$1`/`$&` (LOW, documented break)
- Cluster: `vars-compiler` | Regression: intended; filed as a bugfix with no migration path.
- Action: release-note wording. List it under breaking changes, with this migration sentence (workaround verified on 0.12.1a1):
  > `StringVar.replace` now inserts its replacement literally, so `$1`, `$&` and other `$` patterns are no longer expanded, even with a regex search value; to keep JavaScript's substitution patterns, write the call as a raw Var, e.g. `rx.Var(f"{State.text}.replace(/(\w+)@(\w+)/g, '$2 at $1')").to(str)`, or compute the value in a backend computed var with `re.sub`.

## FINDING-013: a block that never exits `async with self` stalls the tab under Redis (LOW)
- Cluster: `events-locking` | Regression: intended behaviour change (#8252, in the changelog) | Verifier: RECLASSIFIED from regression to documented change.
- On 0.12.0, Redis "recovered" after the 10 s lock expiry by silently dropping the task's writes. Memory mode stalls on both versions.
- Action: add to the #8252 entry: "With Redis, an event kept open past `redis_lock_expiration` fails with `LockExpiredError` and its changes are not stored." A slow-event diagnostic is deferred.

## FINDING-014: back-to-back `async with self` blocks keep the event open (LOW, regression)
- Cluster: lower-impact validation (runtime) | Regression: yes, a narrow pattern
- A fire-and-forget task loops `async with self` with no `await` between blocks. The next event waits 19.8 s on 0.12.1a1 and 0.3 s on 0.12.0; with Redis it ends in `LockExpiredError`.
- A real wait between blocks avoids it: `await asyncio.sleep(0.01)` ends the event after the first block. A single `await asyncio.sleep(0)` does not (corrected after re-verification on 0.12.1a2; the release resumes two scheduler hops after a block exits).
- Root cause: `_finish_inline_tasks` (`reflex_base/event/context.py` ~535) never sees an empty sharer set.
- Deferred: the fix touches the drain loop.

## FINDING-015: about 10 s to fail an event during a Redis outage (LOW, regression)
- Cluster: `shared-redis` | Regression: timing, from #8138
- New takes 9.3 s, prev 0.0 s. `_lock` awaits `_release_lock` (`reflex/istate/manager/redis.py` ~1361) after a failed acquire, and that call spends a second full retry budget. #8327 doesn't change it.
- Deferred: needs a shared budget for acquire and release.

## FINDING-016: keyword-partial trigger argument moves (LOW, documented)
- Cluster: `events-locking` | With `h(c="C")` and defaulted earlier parameters, the trigger argument now binds to `a` instead of `b`. Documented by #8078.

## FINDING-017: keyspace notifications are not re-enabled after a Redis restart (LOW; MEDIUM with oplock)
- Cluster: `shared-redis` | Regression: no | Verifier: downgraded from medium.
- Cross-worker waits fall back to a 1 s poll; with the opt-in oplock a contended acquisition waits the full hold time.
- Root cause: `_redis_notify_keyspace_events_enabled` is cached (`redis.py` ~1118).
- Workaround: set `notify-keyspace-events` in the server config.

## FINDING-018: esbuild CSS minifier loses precision with TailwindV4Plugin (LOW)
- Cluster: `build-plugins-cli` | New setting (#8015).
- `@tailwindcss/postcss` runs Lightning CSS anyway, so the setting's doc ("keeps them as written") overclaims. Docs fix.

## FINDING-019: `path_ops.rm` can leave `.web/node_modules` unreadable (LOW, pre-existing)
- The `onerror` handler chmods the top directory to 0200, so every later `reflex init` fails with `PermissionError`.
- Repro: `build-plugins-cli/scripts/rm_chmod_probe.py`. Recovery: `chmod -R u+rwx .web`.

## FINDING-020: `reflex init` fetches AGENTS.md from a feature-branch URL (LOW, pre-existing)
- `CANONICAL_URL` (`reflex_base/constants/config.py:62`) points at `reflex-dev/agent-skills/aditya/agentsmd`, a feature branch that can change or disappear.

## FINDING-021: rxe AuthPlugin dynamic route renders without the route arg (LOW, pre-existing, downstream)
- With AuthPlugin, `/post/7` renders "post" instead of "post 7", on 0.12.0 and on the #8336 fix alike. Without AuthPlugin it renders "post 7".
- The root delta carries `pid: "7"`, but no `PostState.title` delta follows. The static dependency tables match, so the cause is at runtime.
- File in the reflex-enterprise tracker.

## FINDING-022: other pre-existing low issues (file, fix after)
- V2: an `rx.memo` parameter named `key` renders empty, because React reserves `key` (`memo.py:1316`).
- D1: an env.py written by 0.12.0 still gives a bare traceback (`migrations.py:350`).
- D2: the duplicate-table error (#7874, new and an improvement) prints a 35-line traceback.
- E3: an `rx.memo` prop typed `EventHandler[pointer_event_spec]` gets nulls because the spec is applied twice.
- E4: every socket namespace handler logs a TypeError traceback on extra positional arguments (`app.py:3048/3188/3197`).
- H2: client-side navigation to a route whose computed var raises leaves `is_hydrated` false.
- PKG-16: the reflex-components-core pyi build hook has an unpinned `reflex-base`; it self-heals at the final.
- gunicorn (`REFLEX_USE_GRANIAN=false`) leaves orphans and a bound port after SIGTERM.
- Removing TailwindV4Plugin leaves a stale `postcss.config.js` (ENT-47 variant).
- #8234's oversize toast says "bytes" on websocket, where the unit is characters (`state.js:1025`).
- A plugin's stateful head component fails with a raw ValueError that doesn't name the plugin.
- `rx.Config(frontend_css_minifier="bogus")` is accepted silently.
- Enterprise anomalies, all pre-existing:
  - REST handlers see the raw Cookie header;
  - MCP `client_ip` is 0.0.0.0;
  - ENT-26 still returns 405.

## Refuted / reclassified claims
- **C1, dialog untyped submit** (`components`): reclassified from an unintended regression to an intended change with a wrong breaking note. Deferred to 0.13 by the maintainer (FINDING-004).
- **C2, toast theme tokens** (`components`): narrowed from medium to low; only inline providers regressed (FINDING-006).
- **E2, never-exiting block** (`events-locking`): not a regression. A documented change; the 0.12.0 "recovery" lost data (FINDING-013).
- **R3, keyspace notifications** (`shared-redis`): medium to low by default; medium only with oplock (FINDING-017).
- **S1, upload without the `Reflex-Backend-Url` header** (`sessions-urls`): not a bug. It falls back to the configured URL, which is what 0.12.0 returned for every upload.
- **H1, only the first raising computed var reported** (`hydration-computed`): not a bug; this is #8011's design.
- **P3, symlinks** (`packaging`): not a bug in `reflex cloud scan` specifically; `reflex deploy` follows links more broadly.
- **O2 / O3** (`otel-workflow`): real, but covered by #8330, so not separate items.
- **MCP OAuth flake on a long-lived server** (`enterprise`): did not reproduce from a clean start (2/2). Attributed to stale Redis session state; no traceback.

## Cluster summaries
### `sessions-urls` (Fable medium): pass, 1 low (refuted)
#8187 has no regression and no cross-client exposure across 42 hostile values. #8216, #8217 and #8221 are fixed, each with a positive control; #8218, #8219 and #8265 messages are accurate. SESS-01/06/16 are fixed; SESS-09 now warns.
### `events-locking` (Fable medium): pass, 4 low
All 7 changes pass in dev with memory and in prod with Redis. STATE-46/47, EVT-06 and EVT-02 are fixed. Findings: 013, 016, plus E3 and E4.
### `shared-redis` (Opus high): pass, 3 findings
#8224 passes 113/113 with 0 leaks. #8105 and #8085 are fixed; #8138 rides out a 2 s outage. Findings: 007, 015, 017.
### `hydration-computed` (Opus high): pass, 2 low
#8011, #8269 (about 30x faster) and #8029 pass. HYD-01/02/08/09 are fixed, with positive controls.
### `vars-compiler` (Opus medium): pass, 3 low
707/707 string operations match Python. No false positives for #7882 or #7630. #8285 output is byte-identical across hash seeds. Findings: 009, 012, plus V2.
### `components` (Opus high): 2 regressions, both fixed
#8233 typed submit, #8175, #8249, #8279, #8040, #8059 and #8253 pass. CMP-31 and CMP-11 are fixed. Findings: 004, 006.
### `build-plugins-cli` (Opus medium): 1 medium regression, fixed
#8296, #8015, #8016, #8049, #8317, #8307, #7906, #7886, #8237 and #8272 pass; crash fixes were checked against positive controls. CLI-16 is fixed. Findings: 003, 018, 019, 020.
### `db-harness-breaking` (Opus medium): pass, 2 low
#7874, #7891, #8268, #7780 and #8292 pass. `path_ops.ln` is the only public API removed; 27 downstream wheels have 0 callers. PKG-08/09 are fixed.
### `upgrade` (Opus high): pass, 1 low regression, fixed
7 reflex-examples apps upgrade in place with no change. Vite is bumped correctly. Findings: 002, 008.
### `enterprise` (Opus high): 1 high regression, fixed
1833 imported names resolve. The rxe demos match 0.12.0, and mantine does better. Session parity across WS, REST and MCP leaks no credentials; MCP OAuth on Redis passes. ENT-16, ENT-29, ENT-30 and ENT-42 are fixed. Findings: 001, 021.
### `packaging` (Opus medium): 1 medium regression, fixed
The `.pyi` audit is 22/22. Leaf sdist rebuilds match. Mixed sibling graphs run. Stock pip/uv installs work on 3.11, 3.12 and 3.14. Findings: 002, 010, 011, plus PKG-16.
### `otel-workflow` (Opus medium): 1 medium regression, fixed
#8111, #8115, #8117, #8118 and the #8234 span pass in dev, prod and prod+Redis with 3 workers. Findings: 005, 011.

## Re-verification on 0.12.1a2 (2026-12-17)

Packages: reflex and reflex-base 0.12.1a2, reflex-components-radix 0.12.1a2, reflex-otel 0.2.2a2, later reflex-components-sonner 0.10.2a2 (train branch @ `5edb16ac4`, all of main merged in), with reflex-components-core 0.12.1a1, sonner 0.10.2a1, dataeditor 0.10.3a1, plotly 0.11.1a1, reflex-hosting-cli 0.2.10, reflex-enterprise 0.10.0. Every original failing repro was re-run first on 0.12.1a1 as the positive control, then on a2, from PyPI-installed venvs only. Details, commands and evidence: `reverify-a2/<group>/RESULTS.md` and `NOTES.md`.

| finding | fix | a2 result | verdict | group |
|---|---|---|---|---|
| FINDING-001 rxe AuthPlugin dynamic route | #8336 | dynroute and vauthd compile, addvar probe passes, `/post/123` serves clean; 4 other rxe demos match a1 | FIXED | packaging-otel-ent |
| FINDING-002 leaf floors | #8329 | `pip install -U --pre reflex` from 0.12.0 upgrades radix/sonner/dataeditor/plotly; `pip check` clean | FIXED | packaging-otel-ent, smoke-upgrade |
| FINDING-003 prod group signal exit | #8334 | group INT/TERM exit 0 with 1 and 2 workers; forced exit still 130/143 with nothing left | FIXED | runtime |
| FINDING-004 dialog untyped submit | #8328 | 13 a1-broken cases submit again (click and Enter, dev and prod, both motion settings); dev warning once per page, none in prod; untyped Cancel on an invalid form closes without submitting | FIXED | components |
| FINDING-005 otel older SDK | #8330 | diagnosis names both versions and the import error with correct advice; export works after following it, also with reflex-workflow 0.2.1 | FIXED | packaging-otel-ent |
| FINDING-006 inline toast theme tokens | #8326 (sonner 0.10.2a2) | not in the first a2 wave (its only change edited an a1-consumed fragment); fragment re-added on the train (`90af260b8`), sonner 0.10.2a2 published. On a2 + sonner a2: toast bg equals `rx.color("accent",3)` in light and dark, indigo and grass; `reflex-toast-portal` mirrors the nearest theme; reporter app matches 0.12.0 colors, same-id 25 steps unchanged, no errors | FIXED | components (orchestrator rerun, `out/toast-a2s-*`) |
| FINDING-007 Redis auth retried | #8327 | wrong password / NOAUTH / ACL user fail in 0.00 s, sync and async; refused connection still retried | FIXED | runtime |
| FINDING-008 PostCSS pin | #8331 | one postcss 8.5.35, no nested copy under vite | FIXED | packaging-otel-ent, smoke-upgrade |
| FINDING-009 `enable_state=False` message | #8332 | "To access rx.State in frontend components, the app must enable state: remove enable_state=False from rx.App()." | FIXED | runtime |
| FINDING-010 `reflex cloud scan` uploads `.db` | #8333 (hosting-cli 0.2.10) | offline file-collection probe skips `reflex.db` and nested `*.db` | FIXED | packaging-otel-ent |
| FINDING-011 otel instrumentation floors | #8330 | API 1.37 / instrumentation 0.58b0 floors resolve and import (exact pins and `--resolution lowest`) | FIXED | packaging-otel-ent |
| FINDING-012 / 013 release notes | train hand-edits | `StringVar.replace` under Breaking with migration; #8252 entry carries the `LockExpiredError` sentence | DONE | orchestrator |
| FINDING-014 back-to-back blocks | #8339 (warning) | exactly one warning after 10 rounds, memory and Redis; `sleep(0.01)` workaround ends the event in 0.2 s; event still held open (deferred to #8340) | WARNING SHIPS | runtime |
| FINDING-013 / 015 | deferred | unchanged, as expected | UNCHANGED | runtime |
| PKG-16 / `.pyi` audit | — | a2 wheels and sdists of reflex, radix, core pass | OK | packaging-otel-ent |
| General smoke and upgrade | — | blank init dev/prod/export, reflex-chat template, py3.11/3.14; 6 reflex-examples upgraded in place match a1; routing/prerender probe identical to a1 | OK | smoke-upgrade |

Informational, not blocking:
- reflex 0.12.1a2 floors the leaves at their a1 versions (`radix>=0.12.1a1`), so pip keeps radix a1 in an environment that already has it; uv and fresh installs take a2. Final materialization lifts prerelease floors to finals.
- reflex allowed `reflex-hosting-cli>=0.2.3`, so upgrading reflex alone did not bring in the 0.2.10 scan fix. Floor raised to 0.2.10 on the train (`5fd567ec6`), shipping with the final.
- The scan's `.db` rule is a suffix match shared with `reflex deploy`: `-wal`, `-journal` and `.sqlite` files are still included by both.
- An `AuthorizationError` injected into redis-py's async connect is still retried, because redis-py re-wraps it; no real server path raises it on the async client.


## Final release smoke: reflex 0.12.1 (2026-12-17)

`pip install reflex==0.12.1` with no prerelease flag, Python 3.13 and 3.15: resolves reflex and reflex-base 0.12.1, reflex-components-core and radix 0.12.1, sonner 0.10.2, dataeditor 0.10.3, plotly 0.11.1 and reflex-hosting-cli 0.2.10, with no prerelease anywhere in the environment; `pip check` is clean. A blank `reflex init` app with a counter event, a toast and a second page passes in Chromium in dev and prod (`--env prod`, single port): state updates, the toast shows, client navigation and a full reload of `/about` work, no console errors, no server log errors, and Ctrl-C to the process group exits 0.
