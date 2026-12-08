# Gap analysis and release call: reflex 0.12.0 after 0.12.0a2 (2026-12-08)

Masen asked whether the pre-release testing is enough to make a release / no-release call with more than 99 % confidence.
This file gives the call, the evidence behind it, what was not tested, and the re-verification gate that the next build
has to pass. Findings are in `FINDINGS.md`, triage in `RELEASE_PLAN.md`, follow-ups in `OUTSTANDING_ISSUES.md`.

## The call
**0.12.0a2 as published: no release.** Two verified HIGH defects reproduce deterministically in documented production
setups:
- FINDING-020: replicas with different keys, including step 1 of the documented key rotation, put tabs into a session loop.
- FINDING-021: behind a TLS-terminating proxy without `api_url`, every reload loses state and every upload returns 403.
  It now reproduces with real Caddy 2.6.2 (the repository's `docker-example/production-compose` Caddyfile) and real
  nginx 1.24 (the headers `self-hosting.md` asks for), while 0.11.0 keeps state in both (`orchestrator/NOTES.md`).

This call rests on reproduced defects, not on coverage, so its confidence is not in question.

**Release once the next build passes the gate below.** The fixes are in progress: PR #8165 for FINDING-021, which its
thread already ran against both real proxies, and the replica-loop thread for FINDING-020. With that gate passed, the
testing supports a release call at the >99 % level argued below. Without the gate, it does not. The fixes change the
session middleware and `state.js`, and the gate is what tests them.

## What ">99 %" means here, and why the evidence supports it
The question is how likely it is that the release ships a blocker this campaign missed. A blocker, by the skill's rubric,
is a confirmed regression against 0.11.0 with significant user impact, or a security defect. That probability cannot be
measured. It can be bounded by three things: how much of the change surface ran, whether each area is still producing
findings, and independent signal.

### 1. The change surface ran, in a browser, against a 0.11.0 baseline
191 changelog entries across the train (`triage/CHANGELOG_COVERAGE.md`):

| entries | status |
|---|---|
| 101 | exercised in a1 or a2 clusters (every breaking change, every feature, the a2 changes) |
| 59 | bug fixes and performance changes no earlier cluster had run. `bugfix_sweep_a2` ran 49 of them on a2, and every one holds. #8060 (CORS once per request) ran in `orchestrator/NOTES.md` and holds. The four Plotly.js 4 entries ran through `guide_claims_a2`'s `gplot` app. Not run: #7947 (`reflex deploy` message order, needs a hosting login), #7060 (disk manager idle-scan perf), #7734 (`trace_flags` in JSON logs inside an OTel span) and #7759 (upload chunk parse-error logging). None of the four is on a path a running app depends on. |
| 15 | tooling, docs text or type-checker only (no runtime path) |
| 11 | reflex-workflow / build-sdk: resolved with a2 and smoked standalone (`downstream_a2`) |
| 2 | dependency floors, checked statically and by a stock `pip install` |
| 2 | Windows only: #7895 is the exact case CI's `bun-only-startup` Windows job runs (green); #7962 not run |
| 1 | iOS only (#7853 `rx.download`), not run |

Every behavior claim in the upgrade guide ran in Chromium on a2 and 0.11.0, dev and prod. Each claim holds, including
each quoted error text (`guide_claims_a2`). The remaining guide items are wording (`GUIDE_RECHECK.md`).

### 2. Each area is saturated, except deployment shapes
| area | a1 pass | a2 pass | read |
|---|---|---|---|
| Events, state, vars, components, forms, uploads, streams, `call_script`, background tasks | FINDING-007, 009-015, 018 (low/medium, mostly pre-existing) | none new beyond low and pre-existing items (FINDING-030 to 034) after the 49-fix sweep and every guide claim | saturated |
| Browser sessions: cookie, token binding, plain HTTP | FINDING-002 (high, fixed), 005, 008 (security, fixed) | the fixes hold under attack; residuals are medium or low (FINDING-022, 023, 026-028) | near saturated |
| Deployment shapes: proxies, replicas, workers, key rotation | not reached | **FINDING-020 and FINDING-021 (HIGH)**, 024, 025 (medium, pre-existing), 029 | **not saturated** |
| Upgrade paths: rollback, mixed 0.11/0.12 backends, EmbedPlugin, prod reflex-examples | forward upgrade of five reflex-examples apps: pass | no corruption, crash or loop in any mix; FINDING-038 (medium, docs), 039 and 040 (low); prod nba, upload, lorem-stream pass | saturated after a docs fix |
| Downstream: reflex-enterprise, xy, reflex-workflow, reflex-otel | FINDING-001, 003 and the MCP error (rxe) | all fixed in rxe 0.9.15; shipped demos, OIDC, MCP and tokens across the upgrade pass; FINDING-037 (xy floor, low) | saturated for what ran |
| Packaging and install | FINDING-016 (floors, fixed), 019 (sdist stubs) | 21/21 published, graph resolves, Python 3.11-3.15b4 and 3.14t install and run | saturated; the final needs the stock-install smoke |

The last pass found two HIGH defects in deployment shapes, the first time any agent reached them. So that area is where
undiscovered blockers are most likely, and the fixes land there too. The follow-up sweep of upgrade paths found one medium
and two low items, with no new HIGH, which is the trend the release call needs. The gate below runs a second sweep of the
deployment shapes with real servers.

### 3. Independent signal
- Main CI at the a2 code (883414aaa), all green:
  - Unit tests on Linux, Windows and macOS for Python 3.11-3.15.
  - App-harness and Playwright integration tests on the memory and Redis state managers for 3.11-3.15.
  - Docs browser tests on Linux and macOS, and `js-unit-tests`.
  - `bun-only-startup` on all three OSes, `example-counter-and-nba-proxy` on Linux and Windows, and
    `reflex-init-in-docker-test`.
- reflex-enterprise's own suite passes on 0.12 with the fail-closed session change (thread "Fix enterprise tests after
  fail-closed session change", resolved). xy 0.0.10's suite runs against 0.12 in its CI.
- Engines: Chromium in every cluster; Safari 26.6.2 and Firefox 159 on macOS for the session matrix: plain HTTP on
  loopback and LAN hosts in dev and prod, HTTPS, and cross-site and same-site iframes (`webkit/SAFARI_RESULTS.md`). Every
  case passes in all three engines except the plain-HTTP cross-site embed (FINDING-027, low, documented).

## What was not tested
| gap | why | risk to the release call | how to close |
|---|---|---|---|
| Firefox: reconnect after a restart, back/forward cache, hidden tabs | the Mac run drove Firefox 159 headless; its session matrix passed (`webkit/SAFARI_RESULTS.md`) except the plain-HTTP cross-site embed of a LAN-hosted app, which is FINDING-027 | low: Chromium and Safari pass these, and they do not depend on cookie policy | optional, a windowed Firefox run |
| Windows at runtime beyond CI | campaign runs on Linux | low: CI runs unit tests, bun-only startup and a proxied example on Windows; #7962 (asset copy without symlinks) not run | optional: `reflex init`/`run` on a Windows machine |
| iOS (#7853) | no device | low: one `rx.download` fix | optional, on an iPhone |
| Real hosting platforms (Render, Heroku, Fly, Cloudflare, Kubernetes ingress) | emulated by Caddy and nginx | medium until FINDING-021's fix lands, low after: these platforms terminate TLS and forward `X-Forwarded-Proto` the way Caddy and nginx do | gate step 3; optionally one real platform deploy of the docker example |
| `reflex deploy` to Reflex Cloud | needs a login | low: #7947 changes message order only | optional, by someone with a login |
| Scale and long runs (many users, hours of uptime, session renewal at the real `session_token_max_age`) | time | low: renewal was run with short ages in a1 and a2; CI benchmarks green; #8030 measured faster | optional soak on staging |
| Postgres-backed apps | a1 upgrades used SQLite | low: the only DB change is #7958, covered | none needed |
| Safari "Block all cookies", iOS download | not run on the Mac | low | optional |
| Explicit `cors_allowed_origins=["*"]` with a cross-site socket on HTTPS | analysed by reading, not driven | low: the session exchange ignores `*`, and a cross-site page has none of the victim's per-tab tokens, so it gets fresh state as on 0.11.0 | optional, one Playwright script |
| Upgrade paths in dev mode; a key change across a rollback; `REFLEX_EMBED_ORIGIN` | `upgrade_paths_a2` ran these shapes in prod only | low: prod is where mixed versions and rollbacks happen | none needed |

## Re-verification gate for the next build
Run against the published packages of the build that carries both fixes (the skill's Phase 7):
1. **Original repros.**
   - FINDING-020: `deploy_gaps_a2/NOTES.md` "ISSUES / A" (different keys, and rotation step 1).
   - FINDING-021: `orchestrator/NOTES.md`, both with the hand-written proxy and with real Caddy and nginx.
   - FINDING-023 (blocking by Masen's decision): `sessions_a2/NOTES.md` "FIXED CLAIM FINDING-008" on free-threaded 3.14t
     prod and on 3.14 with `PYTHON_THREAD_INHERIT_CONTEXT=1`.
   - Positive control: each must still fail on a2.
2. **Session regression sweep**, because both fixes edit `session_middleware.py` and `state.js`:
   - The `sessions_a2` cookie matrix: localhost, 127.0.0.1 and LAN IP; dev and prod; Redis with 3 workers.
   - The replica and rotation drivers, including the two-phase rotation the docs will describe.
   - The status of FINDING-022, 026, 027 and 028.
   - The Safari script on Masen's Mac.
3. **A second deployment-shape sweep** (one explorer and one verifier) with real nginx and Caddy:
   - Single port, split export with `api_url`, and `backend_path` behind a subpath.
   - Two replicas with the same key behind an nginx upstream, and a full key rotation.
   - Granian and uvicorn workers.
   - Each shape against 0.11.0. This area is not yet saturated.
4. **Safari and Firefox**: the session scripts from `webkit/SAFARI_FIREFOX_REPORT.md`, on the Mac.
5. **Final smoke**, when 0.12.0 final is published:
   - `pip install reflex==0.12.0` with no prerelease flag, then `init`, `run` in dev and prod, in the browser.
   - The resolved graph is all-final.
   - rxe 0.9.15 and xy 0.0.10 on the final.
6. CI green on the release commit.

If step 1, 2 or 3 turns up another HIGH, the call is no release again. If none does, the call is release, and every open
item in `OUTSTANDING_ISSUES.md` is post-release work.
