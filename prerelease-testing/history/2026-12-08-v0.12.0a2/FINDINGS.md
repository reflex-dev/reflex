# Findings — reflex 0.12.0a2 re-verification pass (2026-12-08)

Every package was installed from PyPI into throwaway venvs; nothing ran from a checkout. This pass re-ran each 0.12.0a1
finding against its positive control (the a1 venv where it reproduced) and then on 0.12.0a2, attacked the code that
changed in a2, and filled the coverage gaps the a1 pass and a changelog-to-test map left open. Eight clusters, each with an
independent adversarial verifier (16 agents), plus orchestrator checks, plus a Safari/WebKit run on Masen's Mac in a
separate thread. Rerun commands are in each cluster's `NOTES.md`; `$SB` there is
`/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa` and `$SB2=$SB/a2`. The a1 findings are
numbered in `../2026-12-04-v0.12.0a1/FINDINGS.md`; new findings here continue at FINDING-020.

## Versions under test
- reflex 0.12.0a2 and reflex-base 0.12.0a2 (tag `v0.12.0a2`, train branch `r/pre-2026.12.04-47424220534` @ `a9a866ce0`);
  every other train package as in a1 (components-core/radix 0.12.0a1, plotly 0.11.0a1, the rest patch a1s). 21/21 published.
- Baselines: 0.12.0a1 with its a1 siblings (positive control) and 0.11.0 with its own-era siblings.
- Downstream: reflex-enterprise 0.9.15, xy 0.0.10, reflex-workflow 0.2.0, reflex-otel 0.2.1, reflex-build-sdk 0.1.6.
- Environment: Linux, 4 CPU, Python 3.12 (3.11, 3.13, 3.14, 3.14t free-threaded and 3.15.0b4 for install and run checks),
  Chromium (Chrome for Testing) via Playwright. Safari 26.6.2 and Firefox 159 on macOS in the Mac thread.

## Executive summary
**Fixed.** Every a1 finding that had a fix in this train is fixed in the shape it was reported: FINDING-002 (plain-HTTP
sessions, #8132/#8147; also verified in Safari), FINDING-008 (context-less `modify_state`, #8141/#8156), FINDING-016
(sibling floors, #8130), and, with reflex-enterprise 0.9.15, FINDING-001, FINDING-003 and the MCP "State is read-only"
error. The a2 changes hold up under attack: no cookie fixation or downgrade path through a real TLS proxy, no first-party
code path newly raises `SessionAuthorizationError`, #8030 compiles 600 pages in 13.3 s instead of 21.5 s with identical
output, and the logging changes print nothing below the CLI level. 49 bug fixes no test had run and every behavior claim
in the upgrade guide were run in a browser: all hold. Python 3.11 through 3.15 beta and free-threaded 3.14t install and run.

**What blocks the final.** Two verified HIGH findings, both in browser-session deployment shapes the a1 pass did not
reach, both present since a1, both with fix threads running:
- FINDING-020: backend replicas that sign with different keys, including step 1 of the documented rolling key rotation,
  put every tab into a loop of about 100 session requests per second; clicks are lost and nothing is logged.
- FINDING-021: behind a TLS-terminating proxy, a backend without `api_url`/`deploy_url` rejects the session exchange, so
  state resets on every reload and every upload returns 403. That is the repository's own `docker-example/production-compose`
  and `docker-example/production` recipe, and what `self-hosting.md` says works. Regression vs 0.11.0.

Severity of the new findings: 2 high, 5 medium (2 of them pre-existing), 14 low. The 15 a1 findings with no fix in this
train reproduce unchanged (FINDING-007's scope widened). Rolling back to 0.11.0, mixing 0.11 and 0.12 backends on one Redis
and re-upgrading never corrupt data or crash a worker, but a 0.12 page on a 0.11 backend silently drops every event
(FINDING-038), so the guide must say to upgrade every backend together. Real nginx and Caddy confirm FINDING-021, and Firefox
159 joins Chromium and Safari on the session matrix. The upgrade guide needs the edits in `GUIDE_RECHECK.md` (16 items, most
already on PR #8125). The release call and the gate for the next build are in `GAP_ANALYSIS.md` and `RELEASE_PLAN.md`.

Index of new findings:
- FINDING-020: Replicas with different signing keys (incl. the documented rolling rotation) loop the session exchange and socket, ~100 req/s per tab (HIGH, since a1)
- FINDING-021: Behind a TLS-terminating proxy without api_url/deploy_url the session exchange returns 403: state lost on reload, uploads 403 (HIGH, since a1, regression)
- FINDING-022: Plain-HTTP prod page: a same-origin GET carries no Origin, so it gets no session; reflex-enterprise AG Grid shows no rows (MEDIUM, regression)
- FINDING-023: FINDING-008's fix is bypassed on free-threaded CPython (and with PYTHON_THREAD_INHERIT_CONTEXT=1): executor threads keep SYSTEM or another request's session (MEDIUM, security hardening)
- FINDING-024: Redis, several workers: a worker that dies or panics at shutdown, or a reload during a long event chain, gives tabs a new client token and drops their state (MEDIUM, pre-existing, #6345)
- FINDING-025: An ASGI server's own workers (uvicorn/granian `--workers`) each compile into the shared `.web`: intermittent worker crashes (MEDIUM, pre-existing)
- FINDING-026: Dev with api_url set to the LAN address and the page opened at localhost: state resets, uploads 403, nothing logged (LOW, since a1, regression)
- FINDING-027: An app in a cross-site iframe over plain HTTP loses its session on every reload; the upload 403 tells the user to reload (LOW, documented, regression)
- FINDING-028: A forged `Origin: http://...` logs the plain-HTTP warning on an HTTPS-only deployment and uses up the once-per-worker warning (LOW, a2)
- FINDING-029: Workers started by granian/uvicorn without a key: the 401 hint blames the proxy, and the key warning names `reflex run` (LOW)
- FINDING-030: `rx.plotly` event handlers never attach when a map figure's tiles fail to load (LOW, pre-existing)
- FINDING-031: `StringVar.title()` differs from Python for ǆ, ß and ligatures, while `capitalize()` now matches (LOW, pre-existing)
- FINDING-032: `rx.plotly`'s `on_relayout` passes no data to a Python handler, but the changelog and docs describe its `map.*` keys (LOW, docs)
- FINDING-033: `rx.plotly(data=<Figure | None var>)` logs a deprecation warning for the None case the plotly changelog says is fixed (LOW, pre-existing)
- FINDING-034: `reflex export --zip-dest-dir` into a new directory packs the previous export's zips into `backend.zip` (LOW)
- FINDING-035: #8115 changelog wording: a leveled handler attached in `rxconfig.py` lowers the `reflex` logger, and its NOTSET handlers then get DEBUG records (LOW, docs)
- FINDING-036: Self-hosting docs: a hand-written proxy must echo `Sec-WebSocket-Protocol`; "drops the port" really connects to 443 (LOW, docs)
- FINDING-037: [xy] `xy[reflex]` floors reflex>=0.9.6 with no cap, so an xy 0.0.8 app upgraded to reflex 0.12 silently renders no charts (LOW, downstream)
- FINDING-038: A 0.12 page whose socket reaches a 0.11.0 backend (mixed-version rolling deploy, or tabs left open across a rollback) looks connected but drops every event (MEDIUM)
- FINDING-039: EmbedPlugin with `cors_allowed_origins=["*"]` gets no session: state lost on every host reload, uploads 403, nothing logged (LOW, documented)
- FINDING-040: Re-upgrading to 0.12 after a rollback brings back each tab's pre-rollback state (LOW)

## Re-verification table (a1 findings)
| finding | result on 0.12.0a2 | positive control | evidence | cluster |
|---|---|---|---|---|
| 001 rxe ModelWrapper/SSRM 403 | **fixed** with rxe 0.9.15 in dev, prod (localhost), and an exported frontend on another origin; verifier: fix-incomplete for prod over plain HTTP on a non-loopback host, now FINDING-022 | a1 + rxe 0.9.14: 0 rows, 403 (dev and cross-origin export) | `downstream_a2/NOTES.md` + VERIFICATION | downstream_a2 |
| 002 plain-HTTP cookie dropped | **fixed**: dev by LAN IP 2 after reload, upload 200; prod by LAN IP 3 -> 3, upload 200; prod + Redis + 3 workers; Safari on localhost, 127.0.0.1 and LAN in dev and prod. Residual: FINDING-022, FINDING-026 | a1: 0 after reload, cookie jar empty, upload 403 | `sessions_a2/` tests 1-4; `webkit/SAFARI_RESULTS.md` | sessions_a2 |
| 003 rxe Add dialog bool | **fixed** (rxe 0.9.15): ticked stores 1, unticked 0, dev/prod/export, also from a LAN host | a1 + rxe 0.9.14 stores 0 | `downstream_a2/verify/logs/add-a2-*.txt` | downstream_a2 |
| 004 `load_dotenv()` REFLEX_* | unchanged (intended, documented in the guide); no warning added | — | `findings_a2/` | findings_a2 |
| 005 two copies of one app reset each other | unchanged; on a2 the copies share both cookies | a1: same 0/0 | `sessions_a2/` d7_two_apps.py | sessions_a2 |
| 006 call_script scope (#7870) | unchanged: 54/172 names on a1 and a2 (0.11: 125/172); changelog still lists it only under Performance | — | `findings_a2/` t4_scope | findings_a2 |
| 007 blocked localStorage | unchanged. Scope wider: any cross-site iframe viewed with third-party cookies blocked shows "Application Error" (0.11.0 too) | a1: Application Error | `sessions_a2/`, `deploy_gaps_a2/evidence/iframe-*` | sessions_a2, deploy_gaps_a2 |
| 008 context-less `modify_state` as SYSTEM | **fixed** on standard CPython: thread, executor, `call_soon_threadsafe`, webhook thread and worker process raise the new actionable error; SYSTEM, the owning session and lifespan tasks work. Verifier: bypassed on free-threaded 3.14t, now FINDING-023 | a1: all ran as SYSTEM, worker with a wrong session succeeded | `sessions_a2/` f008, worker_script.py | sessions_a2 |
| 009 short key traceback | unchanged: exit 1 after a 30-line traceback | a1 same | `sessions_a2/` | sessions_a2 |
| 010 mixin warning via `console.warn` | unchanged | — | `findings_a2/` | findings_a2 |
| 011 ImmutableStateError hint for `rx.get_state` | unchanged | — | `findings_a2/` | findings_a2 |
| 012 BaseVarShadowsInheritedVarError says 0.11.0 | unchanged | — | `findings_a2/` | findings_a2 |
| 013 payload > 1 MB dropped silently | unchanged (3 MB named file: dropped, socket reconnects after ~30 s) | — | `findings_a2/` | findings_a2 |
| 014 `/_upload` 500 for a part without filename | unchanged | — | `findings_a2/` | findings_a2 |
| 015 upload only in an app wrap | unchanged (backend-only: 404) | — | `findings_a2/` | findings_a2 |
| 016 sibling floors / toast injection / form-field warning | **fixed**: fresh pip -U graph resolves the whole train, injection not executed (7 quoting payloads, prod), TypedDict form compiles, no false warning | a1 pip graph: rc 1, warning, injected | `findings_a2/verify/f016/` | findings_a2 |
| 017 #7958 never reaches an old env.py | unchanged | — | `findings_a2/` | findings_a2 |
| 018 #7905 raw traceback / IndexError | unchanged | — | `findings_a2/` | findings_a2 |
| 019 core sdist loses upload.pyi | unchanged (core not re-released: 35 vs 36 stubs) | — | `findings_a2/` | findings_a2 |
| rxe MCP "State is read-only" (#320) | **fixed** (rxe 0.9.15): upload tools work on memory, disk and Redis, anonymous and OAuth | a1 + rxe 0.9.14: read-only error | `downstream_a2/` | downstream_a2 |
| #7776 SharedState linked-lock leak | **fixed**: a cancelled event leaves nothing locked (prod, Redis and memory) | 0.11.0 memory manager hangs | `runtime_gaps_a2/` | runtime_gaps_a2 |

## FINDING-020: Replicas with different signing keys put every tab into a tight session/socket loop (HIGH)
- **Since:** a1. **Regression:** new feature (0.11.0 replicas behind the same proxy work). **Verifier:** narrowed, severity kept HIGH.
- **What happens:** two `reflex run --env prod --backend-only` replicas share Redis behind a round-robin balancer, one with
  `REFLEX_SECRET_KEY=KEYA` and one with `KEYB`, or mid-rotation per `docs/api-routes/sessions.md` "Changing the key" step 1
  (one replica `KEYB,KEYA`, another still `KEYA`). One tab made 768 `POST /_reflex/session` and 851 socket opens in 8 s,
  lost a click, cycled through 8 client tokens, and logged nothing in the console. Each replica logs
  `Unrecognized session signing key` once, then nothing. a1: 774/785. 0.11.0: 0 POSTs, state kept.
- **Scope:** the sustained loop needs a balancer that alternates the socket and the POST between the replicas (strict
  per-request round robin, nginx's default for a low-traffic app); a random balancer ends it within a few cycles, leaving
  state reset on reload. Putting the new key in second position on every replica first avoids it.
- **Repro:** `deploy_gaps_a2/NOTES.md` "ISSUES / A" (`drivers/rr_proxy.py`, `drivers/d_storm.py`); evidence
  `deploy_gaps_a2/evidence/rep-*-storm*.txt`, `verify/`.
- **Cause (verifier):** `packages/reflex-frontend/src/utils/state.js` (v0.12.0a2 ~1917-1938) reconnects the socket whenever a
  successful exchange returns a different client token, with no backoff or cap; `reflex/session_middleware.py` `session_endpoint`
  (~371) prefers the cookie it can verify over the payload credential.
- **Status:** fix thread "Stop the session loop across replicas with different keys", PR #8166 (open). The rotation docs need a two-phase
  procedure as well.

## FINDING-021: Behind a TLS-terminating proxy without api_url/deploy_url, the session exchange returns 403: state lost on every reload, every upload 403 (HIGH)
- **Since:** a1. **Regression:** yes (0.11.0 keeps state in the same shape). **Verifier:** confirmed medium; re-rated HIGH by
  the orchestrator after finding that uploads fail too and that this is the shape of the repository's own production recipes.
- **What happens:** page `https://<host>`, TLS terminated by a proxy that keeps `Host` and sends `X-Forwarded-Proto`, backend
  `reflex run --env prod --backend-only` with neither `api_url` nor `deploy_url`. `POST /_reflex/session` returns 403, the tab
  never gets a session cookie, so the count resets on reload, navigation and back, and `POST /_upload` returns 403. Events work.
  The console says `Session request failed: 403. The backend does not trust the origin https://...; add it to deploy_url or
  cors_allowed_origins`; the server logs nothing. `trusted_proxy_hops` 0 or 1 makes no difference.
- **Who hits it:** `docker-example/production-compose` (Caddy, backend-only, no URLs), `docker-example/production` on a
  TLS-edge platform (its README names Render and Heroku), and anyone following `docs/hosting/self-hosting.md` "API URL"
  ("a single-port production deployment behind a TLS-terminating proxy that keeps the Host header needs no api_url").
  `sessions.md` says the opposite ("Set api_url to the public backend URL, including when TLS terminates at a reverse proxy").
- **Repro:** `orchestrator/NOTES.md` and `deploy_gaps_a2/NOTES.md` "ISSUES / B".
- **Real proxies:** reproduced with real Caddy 2.6.2 (the production-compose Caddyfile, default `api_url`, port 443) and real
  nginx 1.24 (self-hosting.md's headers, TLS on 443, `--single-port`); 0.11.0 keeps state and uploads in both. Workaround on a2:
  `REFLEX_DEPLOY_URL` or `REFLEX_API_URL` set to the public https origin (`orchestrator/NOTES.md` "Real nginx and Caddy").
- **Cause:** `reflex/session_middleware.py:316` `_trusted_origin` compares the Origin scheme with `request.url.scheme` (http
  behind TLS) and never consults the trusted `X-Forwarded-Proto`, while the websocket check `reflex/app.py:709`
  `_origin_matches_request` accepts an https Origin on a plain-http request on purpose.
- **Status:** fix thread "Keep sessions behind a TLS-terminating proxy without api_url", PR #8165 (open; its thread ran the real Caddy and nginx shapes: 200, state kept). Not yet in a published build.

## FINDING-022: Plain-HTTP prod page: a same-origin GET gets no session, so reflex-enterprise AG Grid shows no rows (MEDIUM)
- **Since:** a1 (inside FINDING-002 then). **Regression:** yes vs 0.11.0 + rxe 0.9.15 (20 rows). **Verifier:** reclassified
  from high: reflex behaves as `sessions.md` documents ("only on requests with an `http://` Origin header, such as ...
  cross-origin or non-GET fetches"); the user-visible break is in rxe.
- **What happens:** prod single port opened over plain HTTP from a non-loopback host. Chromium sends the plain cookie but no
  Origin on a same-origin GET, so `session_middleware.py:218` ignores the cookie. rxe's `/abstract-wrapper-data` is a GET
  (`reflex_enterprise/components/ag_grid/wrapper.py:165`, `utils.py:168`), returns 403, and the grid is empty. The rest of the
  app works. Any app's own same-origin GET route that calls `app.modify_state` for the client token behaves the same.
- **Repro:** `sessions_a2/NOTES.md` "NEW ISSUE (residual of FINDING-002)"; `downstream_a2/verify/out/entgrid-v-a2-prod-*`.
- **Fix options:** rxe sends the data request with a method that carries Origin, or reflex reads the plain cookie on an
  Origin-less same-origin request that arrived over plain HTTP. A maintainer decision (see RELEASE_PLAN.md).

## FINDING-023: FINDING-008's fix is bypassed on free-threaded CPython: executor threads keep SYSTEM or another request's session (MEDIUM, security hardening)
- **Since:** a2's #8141 (a1 ran all such code as SYSTEM everywhere). **Regression:** no. **Verifier:** fix-incomplete.
- **What happens:** on CPython 3.14t (free-threaded; `sys.flags.thread_inherit_context=1`), and on a GIL 3.14 with
  `PYTHON_THREAD_INHERIT_CONTEXT=1`, a default-executor worker thread keeps the context of the task that created it. If a
  lifespan task's `asyncio.to_thread` created it, a later unauthenticated request whose code calls `app.modify_state` in
  `loop.run_in_executor` for any client token runs as SYSTEM (`{"ok":true}`; the direct request gets 403). If session A's
  request created it, session B's executor code can write A's state. With the flag off, every case raises as intended.
- **Context:** granian warns that free-threaded support is experimental; `sessions.md` has a free-threaded caveat (an executor
  thread "can belong to another request") but not the SYSTEM inheritance. Exploiting it needs app code that passes a
  request-supplied client token to `modify_state` in an executor.
- **Repro:** `sessions_a2/NOTES.md` VERIFICATION "FIXED CLAIM FINDING-008"; evidence `sessions_a2/verify/f008-py314t-*`.
- **Cause (verifier):** SYSTEM is attached to the lifespan context (`reflex_base/event/processor/event_processor.py:430`) and
  request sessions to the same ContextVar (`reflex/session_middleware.py:250`); neither is cleared for executor or thread workers.

## FINDING-024: Redis with several workers: a dead or panicking worker, or a reload during a long event chain, gives tabs a new client token (MEDIUM, pre-existing)
- **Since:** 0.11.0 or earlier. **Regression:** no. **Verifier:** confirmed (three repros, one root cause).
- **What happens:** (a) after a SIGKILLed worker (OOM, crash, `docker kill`), every tab it served reconnects with a new token and
  empty state; the old records stay in Redis for `redis_token_expiration` (1 h). (b) A granian 2.8.10 worker sometimes panics
  at SIGTERM (`tokio-rt-worker ... Cannot drop pointer into Python heap`), skips the lifespan cleanup, and its tabs lose state on
  a graceful restart; in-flight background work makes the panic more likely. (c) Reloading while ~1500 chained events run gives
  a new token in 2-3 of 5 runs on a2, 1 of 6 on a1, 5 of 14 on 0.11.0. Nothing is logged in any case.
- **Repro:** `runtime_gaps_a2/NOTES.md` (t_kill.py), `bugfix_sweep_a2/NOTES.md` section 7 (drive_queue_reload.py).
- **Cause (verifiers):** `reflex/utils/token_manager.py:353-364` `RedisTokenManager.link_token_to_sid` treats any existing
  socket record as a live duplicate tab and mints a new token, without checking whether the recording instance is alive.
  Open issue #6345 describes the same mechanism.

## FINDING-025: Workers started by an ASGI server each compile into the shared `.web` (MEDIUM, pre-existing)
- **Verifier:** reclassified as pre-existing (0.11.0 + uvicorn hit the same lockfile error). Rare: 1 of 12 uvicorn starts on a2
  crashed a worker (`FileNotFoundError .web/app/_document.js` in `purge_web_pages_dir`), which uvicorn respawned. The explorer
  once saw a 0-byte committed `reflex.lock/bun.lock` and a permanent crash loop; not reproduced.
- **Cause:** `reflex/app.py:1346-1366` `App.__call__` runs the full compile, including the frontend package install, in every
  worker. Only `reflex run` sets `REFLEX_SKIP_COMPILE` for its own workers; nothing documents or warns for `uvicorn --workers`.
- **Repro:** `deploy_gaps_a2/NOTES.md` "ISSUES / C" (`drivers/lockrace.sh`).

## FINDING-026: Dev: api_url set to the LAN address, page opened at localhost: state resets, uploads 403, nothing logged (LOW)
- **Since:** a1. **Regression:** yes (0.11.0 works). **Verifier:** narrowed to dev; prod is a pre-existing origin rejection.
- Both cookies are blocked as cross-site (`InvalidPrefix`, `SchemefulSameSiteLax`). Opening the page at the api_url host works.
  a1 at least printed a generic startup warning, which #8132 removed. Setting api_url to the LAN address was the a1 workaround.
- **Repro:** `sessions_a2/NOTES.md` ISSUE 2 (`d_cookie_matrix.py`).

## FINDING-027: App in a cross-site iframe over plain HTTP loses its session on every reload (LOW, documented)
- Safari 26.6.2 (Mac thread): fresh session on every iframe reload, every upload 403, and the upload error tells the user to
  reload, which does not help. 0.11.0 kept state. `sessions.md` documents that browsers do not send the plain cookie to a
  cross-site iframe; the upgrade guide does not mention embedding (GUIDE_RECHECK G-6). Over HTTPS, Safari and Chromium keep the
  partitioned cookie and state (`webkit/SAFARI_RESULTS.md`, `deploy_gaps_a2/` iframe tests).
- Firefox 159 (same Mac thread): the same failure when the framed app is on a LAN address; with the app on `http://localhost`
  Firefox keeps the `Secure` cookie in the frame's partition and passes. So every engine tried fails a plain-HTTP cross-site
  embed of a non-loopback app, and every engine passes it over HTTPS.

## FINDING-028: A forged Origin logs the plain-HTTP warning on an HTTPS-only deployment (LOW, a2)
- `curl` with `Origin: http://attacker.invalid` through a trusted TLS proxy gets both cookies and logs `Session cookies for the
  page at 'http://attacker.invalid' are not Secure ...`, using up the once-per-worker warning. No privilege gain; the log value
  is quoted and clipped. Cause: `session_middleware.py:218` decides on `origin.startswith("http://")` without the trusted
  `X-Forwarded-Proto`. Repro: `sessions_a2/NOTES.md` VERIFICATION ISSUE 2.

## FINDING-029: Workers started by granian/uvicorn without a key: misleading hints (LOW)
- Without `REFLEX_SECRET_KEY`, workers reject each other's sessions (documented). The browser console says
  `Session request failed: 401 ... Check that requests to /_reflex/session reach the backend, for example through your reverse
  proxy`, and each granian worker logs `REFLEX_SECRET_KEY is not set; browser sessions reset when \`reflex run\` restarts.`
  although `reflex run` was not used. Neither names the per-worker key. `deploy_gaps_a2/NOTES.md` section 1.

## FINDING-030: `rx.plotly` event handlers never attach when a map figure's tiles fail to load (LOW, pre-existing)
- plotly.js 4.3.0 rejects the `Plotly.react` promise on the first tile error (`rejectOnError`), and react-plotly.js 4.1.0 calls
  `syncEventHandlers()` only after it resolves, so `on_relayout` and the other handlers of that plot never fire. Offline,
  intranet and blocked-tile deployments hit it. With working tiles prod and dev both deliver events. 0.11.0 behaves the same.
  `guide_claims_a2/NOTES.md` VERIFICATION ISSUE 0.

## FINDING-031: `StringVar.title()` differs from Python for ǆ, ß and ligatures (LOW, pre-existing)
- `"ǆemal".title()` renders `Ǆemal` (Python `ǅemal`), `"ßa x"` -> `SSa X` (`Ssa X`), `"ﬁne art"` -> `FIne Art`. `capitalize()`
  now matches Python. `state.js` `pyTitle` uses `toUpperCase()` where `pyCapitalize` uses `toTitlecase()`. The guide's "Var
  operations follow Python" needs a caveat or the one-line fix (G-9).

## FINDING-032: `rx.plotly` `on_relayout` passes no data, but the changelog and docs describe its `map.*` keys (LOW, docs)
- `on_relayout: EventHandler[no_args_event_spec]` (`reflex_components_plotly/plotly.py:202`) on 0.11 and a2; a handler that takes
  the data fails to compile. The plotly changelog, `docs/library/graphing/other-charts/plotly.md:276` and the guide describe
  JavaScript event data (G-12). Either pass the data or qualify the docs.

## FINDING-033: `rx.plotly(data=<Figure | None var>)` warns that passing None is deprecated (LOW, pre-existing)
- `data: Var[Figure]` (`plotly.py:137`) is not Optional while `_render` handles None, so the None-figure case the plotly
  changelog says is fixed logs `Passing None to a Var that is not explicitly marked as Optional (| None) is deprecated`.

## FINDING-034: `reflex export --zip-dest-dir` into a new directory packs the previous export's zips (LOW)
- Next to #8042: only the current destination is excluded, so exporting to a second directory inside the app puts the first
  export's zips into `backend.zip` (736 KB). `bugfix_sweep_a2/NOTES.md` #8042.

## FINDING-035: #8115 changelog wording for handlers on the `reflex` logger (LOW, docs)
- A DEBUG handler attached to `logging.getLogger("reflex")` in `rxconfig.py` lowers the logger to DEBUG on a2, and the user's
  NOTSET handlers on it then get DEBUG records (a1/0.11: INFO). The same handler attached in the app module does not. The
  verifier rated it documented behavior (same side effect as 0.11's `REFLEX_ENABLE_FULL_LOGGING`) whose changelog line should
  say that it applies to handlers present when logging is configured and reaches handlers with no level. `findings_a2/` L-1.

## FINDING-036: Self-hosting docs gaps for proxies (LOW, docs)
- The 0.12 frontend opens the socket with `Sec-WebSocket-Protocol: <reflex version>`; a hand-written proxy that does not echo it
  fails every handshake. Undocumented for self-hosters.
- `self-hosting.md` says an HTTPS page "drops the port and connects to its own origin"; it connects to port 443, which matters
  for TLS on a non-default port. Pre-existing. `deploy_gaps_a2/NOTES.md`.

## FINDING-037: [xy] an xy 0.0.8 app upgraded to reflex 0.12 silently renders no charts (LOW, downstream)
- `xy[reflex]` floors `reflex>=0.9.6` with no cap, so the upgrade resolves, and every `@rxy.data`/`@rxy.figure` hydrate raises
  `cannot build a valid xyd1 token` on the server only. xy 0.0.10 works on a2 dev and prod and on 0.11.0. Needs a guide line
  (G-5) and possibly an xy release note. `downstream_a2/`.

## FINDING-038: A 0.12 page whose socket reaches a 0.11.0 backend (mixed-version rolling deploy, or tabs left open across a rollback) looks connected but drops every event (MEDIUM)
- **Since:** a1. **Regression:** new feature (#8089 consequence). **Verifier:** confirmed, medium for rolling deploys, low for
  a rollback (a reload fixes it).
- **What happens:** two backends on one Redis behind a round-robin proxy, one 0.11.0 and one a2, serving the a2 export, as a
  Kubernetes rolling update leaves them for minutes. A page load whose socket lands on 0.11.0 shows its initial values and an
  empty token, and every event, hydrate included, is dropped: 10 of 18 loads (verifier: 6 of 12), the same on the a1 control.
  There is no banner and no console error. The 0.11 log has `No token provided in connection` and `Received event ... with no
  associated token. This may indicate a bug.` per event. A session POST that reaches 0.11 gets 404 and the console blames the
  proxy (`Check that requests to /_reflex/session reach the backend`). After a rollback, tabs left open behave the same until
  reloaded. While a 0.11 replica takes traffic, uploads routed to it succeed without any session check (0.11 has none).
  No corruption, unpickle error, crash, loop or cross-tab leak in any mix; state written by either version reads back in the other.
  The reverse direction (0.11 frontend, a2 backend) gets a new token and fresh state.
- **Cause (verifier):** #8089 moved the client token into the Socket.IO CONNECT auth payload (`state.js` ~316-330, ~1501-1510);
  0.11.0 reads it only from `?token=` (`reflex/app.py` 2648-2657) and drops events from a socket without one (2801-2805).
- **Repro:** `upgrade_paths_a2/NOTES.md` sections 1-2 and "ISSUES / I-2"; verifier `verify/mx-verify-a2fe.json`,
  `verify/rb-verify-summary.txt`.
- **Fix:** docs, as the 0.10 guide did for 0.9/0.10 ("Sharing a state store"): upgrade every backend together, do not serve the
  0.12 frontend while 0.11 backends take traffic, ask users to reload open tabs after a rollback (GUIDE_RECHECK G-16).
  `self-hosting.md` carries the 0.9/0.10 paragraph only.

## FINDING-039: EmbedPlugin with `cors_allowed_origins=["*"]` (a valid 0.11 config): no session, every upload 403, nothing logged (LOW, documented)
- **Since:** a1. **Regression:** yes in behavior (0.11.0 keeps state), but intended. **Verifier:** reclassified from medium.
- **What happens:** an app mounted with EmbedPlugin into a host page on another origin, prod, plain HTTP or HTTPS cross-site,
  `cors_allowed_origins=["*"]`: `POST /_reflex/session` 403 `Session exchange requires a trusted Origin.`, every host-page
  reload starts a new token, and every `rx.upload` returns 403 from the first load on. The console names the fix; the server
  logs nothing. Listing the host origin (alone or next to `*`) fixes it, including with third-party cookies blocked.
- **Why intended:** `trusted_session_origins` drops `*` to prevent session fixation (`session_middleware.py` 51-69), and
  `sessions.md` says to list EmbedPlugin host origins explicitly. The gap is upgrade docs and diagnostics: the sessions.md
  upgrade checklist, the `cors_allowed_origins` docstring and the guide do not mention it, and the 403 is not logged.
- **Repro:** `upgrade_paths_a2/NOTES.md` "ISSUES / I-1"; verifier `verify/emb-*.json`.

## FINDING-040: Re-upgrading to 0.12 after a rollback brings back each tab's pre-rollback state (LOW)
- **Since:** a1. **Regression:** new feature. **Verifier:** narrowed.
- An a2 -> 0.11.0 -> a2 round trip on one Redis within `redis_token_expiration` (1 h): after the forward reload each open tab
  shows its 0.12 state from before the rollback, and what it did on 0.11 is discarded, because the 0.12 sessionStorage key,
  the session cookie and the 0.12 Redis keys all survive. Flushing the store at rollback (the 0.10 guide's advice) avoids it.
  `upgrade_paths_a2/NOTES.md` "ISSUES / I-3".

## Smaller observations (not filed)
- One supersedes burst on a2 + Redis returned `cancelled=true` for a call whose body ran and whose change was kept (1 run; not on
  the memory manager; unverified). `runtime_gaps_a2/`.
- A duplicate plain cookie gives no session, so over plain HTTP a cookie tossed from a sibling subdomain keeps a tab
  session-less (curl only). The plain and `__Host-` cookies carry the same credential (matters only to non-browser clients).
- Every renewal on a plain-HTTP non-loopback page adds a Chromium "rejected `__Host-` cookie" DevTools entry (documented).
- The new `SessionAuthorizationError` for an `rx.SharedState` token says "client token".
- `StringVar.split()` with no argument splits into characters, where Python splits on whitespace (pre-existing, unclaimed).
- During a mixed rollout, a 0.12 page's `/_reflex/session` POST that reaches a 0.11 backend logs a console error blaming the
  proxy (part of FINDING-038).
- `--json --loglevel warning` still prints the two banner lines; `reflex compile` of an uninitialized app prints the
  SitemapPlugin warning twice (both pre-existing).
- reflex-enterprise: fastmcp logs a full ERROR traceback for an anonymous read of a protected resource (same on 0.9.14); the
  `retrieve_state` 503 preflight path could not be reached end to end.
- glide-data-grid logs `column.type is undefined` ~12 times per load for an unknown column type (#7823 fallback works).
- granian 2.8.10 panics on SIGTERM shutdown on 0.11.0 and 0.12 (outside reflex; feeds FINDING-024).

## Refuted or narrowed claims
- sessions_a2 "same-origin GET" HIGH -> MEDIUM, documented rule; rxe owns the break (FINDING-022).
- runtime_gaps_a2 "graceful restart with a yielding background task resets the tab" -> the trigger is granian's SIGTERM panic,
  pre-existing (folded into FINDING-024).
- deploy_gaps_a2 "ASGI workers crash-loop and truncate bun.lock" -> pre-existing and rare; crash loop not reproduced (FINDING-025).
- guide_claims_a2 "on_relayout never reaches the backend in prod" -> only when map tiles fail (FINDING-030).
- findings_a2 "DEBUG handler in rxconfig.py" regression -> documented #8115 behavior, changelog wording (FINDING-035).
- guide_claims_a2 StateProxy wording -> narrowed to the `isinstance` sentence (G-11).
- upgrade_paths_a2 "EmbedPlugin with `*` loses state" MEDIUM -> LOW, intended and documented; upgrade docs and logging gap (FINDING-039).
- upgrade_paths_a2 "re-upgrade restores pre-rollback state" -> narrowed: only when the store survives the rollback and the
  re-upgrade comes within `redis_token_expiration` (FINDING-040).

## Cluster summaries
- `sessions_a2` (pass 14, fail 5, anomaly 6): plain-HTTP cookies, warning, #8141/#8156, TLS downgrade/fixation, renewal,
  cross-tab. Not covered: Firefox, a real MITM, uvicorn for the lifespan split.
- `downstream_a2` (pass 16, anomaly 5): rxe 0.9.15 fixes, MCP anonymous/OAuth on memory/disk/Redis, tokens across the upgrade
  (old tokens 401/invalid_grant, new ones work), shipped rxe demos, OIDC, xy 0.0.10, reflex-workflow 0.2.0 + reflex-otel 0.2.1
  (the otel log bridge is not in reflex-otel 0.2.1 yet). Not covered: ML-DSA id tokens, demos in prod.
- `findings_a2` (pass 9, fail 1, anomaly 4): a1 findings, #8030 (160 and 600 pages), logging. Not covered: 3.14.0-3.14.4.
- `runtime_gaps_a2` (pass 4, fail 1, anomaly 4, skipped 3): #7776, #7907 supersedes, backend kill mid-stream, 5 tabs x 3 workers isolation.
  Not reached: rollback, mixed versions, prod reflex-examples (moved to `upgrade_paths_a2`).
- `deploy_gaps_a2` (pass 10, fail 4, anomaly 5, skipped 1): granian/uvicorn workers, replicas, TLS proxy, iframes, hidden tabs, key rotation.
- `guide_claims_a2` (pass 20, anomaly 4): every behavior claim in the guide, Plotly.js 4 incl. upgrade in place, HTTPX2.
- `bugfix_sweep_a2` (pass 49, fail 1, anomaly 3, skipped 9): changelog bug fixes no test had run.
- `upgrade_paths_a2` (pass 10, fail 2, anomaly 5): rollback a2 -> 0.11.0 -> a2 on one Redis (pip into the same venv keeps the
  0.12 component train, and 0.11 runs on it), mixed 0.11/a2 backends, EmbedPlugin (dev/prod, HTTP/HTTPS cross-site, cors
  `*`/listed/unset, third-party cookies blocked), prod nba, upload and lorem-stream on a2 (all pass). Not covered: dev for
  rollback and mixed shapes, a key change across a rollback, `REFLEX_EMBED_ORIGIN`. Two pods each serving their own
  frontend behind one per-request balancer 404 on the other build's hashed assets (any SPA does).
- Orchestrator: preflight (`preflight/NOTES.md`), Python 3.15 and 3.14t, CI at the a2 code, changelog coverage map
  (`triage/CHANGELOG_COVERAGE.md`), guide re-check (`GUIDE_RECHECK.md`), FINDING-021 upload check (`orchestrator/NOTES.md`).
- WebKit (Mac thread): `webkit/SAFARI_RESULTS.md`.
