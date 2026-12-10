# Campaign state — 0.12.0a3 gate pass on the reflex 0.12.0 train (2026-12-08)

Agents read this first, then `AGENT_BRIEF.md` (same directory). This pass is the re-verification gate that
`../2026-12-08-v0.12.0a2/GAP_ANALYSIS.md` ("Re-verification gate for the next build") set for the build carrying the
FINDING-020/021/023 fixes. The a2 pass is in `../2026-12-08-v0.12.0a2/`: its `FINDINGS.md` numbers every finding
(FINDING-001..040), and each cluster directory there holds the original apps, drivers and `NOTES.md` with exact rerun
commands plus a `## VERIFICATION (independent)` section. Start from those: copy apps and drivers to your scratch dir
and run them there.

## What is under test
- **reflex 0.12.0a3 + reflex-base 0.12.0a3** (tags `v0.12.0a3`, `reflex-base-v0.12.0a3`, branch
  `r/pre-2026.12.04-47424220534` @ `7d0d2a0b4`). Every other train package is unchanged since a1
  (components-core/radix 0.12.0a1, plotly 0.11.0a1, the rest patch a1s). Discovery: **21/21 published**.
- Downstream on PyPI: reflex-enterprise 0.9.15, xy 0.0.10 (unchanged since the a2 pass).
- Orchestrator smoke (blank app, dev and prod, Chromium): clean.

## What changed since a2 (`git log --oneline v0.12.0a2..v0.12.0a3`)
| PR | Change | Files | Risk |
|---|---|---|---|
| #8165 | `_trusted_origin` also trusts an `https` page on the request's host when the request arrived over plain HTTP (TLS-terminating proxy, no `X-Forwarded-Proto` needed); prod still compares the port (default 443 for https) | `reflex/session_middleware.py` | Fixes FINDING-021. Attack: an https Origin on the same host but another port in prod; a forged `https://` Origin from curl; dev any port; interaction with `trusted_proxy_hops`, `X-Forwarded-Proto: http`, `deploy_url`, `backend_path`, split export with `api_url` on another host |
| #8166 | `state.js`: a reconnect made to adopt the cookie's session that gets a credential for a new session marks `cookieNotAccepted` and stops reconnecting (keeps the connection's token); prod console logs only `Session request failed: <status>.`, dev keeps hints; backend logs a refused untrusted-origin exchange once per worker | `packages/reflex-frontend/src/utils/state.js`, `reflex/session_middleware.py`, `docs/api-routes/sessions.md` (3-step key rotation) | Fixes FINDING-020. Risk: state lost or tokens split between tabs on replicas with different keys; a stale `cookieNotAccepted`; renewal; reconnect after backend restart; a legit cookie adoption (two tabs, login-like flows) no longer reconnecting; the documented 3-step rotation |
| #8170 | where `sys.flags.thread_inherit_context` is set (3.14t, or `PYTHON_THREAD_INHERIT_CONTEXT=1`), `threading.Thread.start` is replaced so new threads inherit every contextvar except `EventContext`; `asyncio.to_thread` and `Thread(context=copy_context())` keep the session | `reflex_base/event/context.py` | Fixes FINDING-023. Bypass: executors created before the patch, `concurrent.futures.ThreadPoolExecutor` created in a request, `threading.Timer`, threads started from threads, `loop.run_in_executor` default executor first created by a lifespan `to_thread`, other contextvars (logging/otel) must still inherit |
| #8167 | `BaseVarShadowsInheritedVarError` deprecation dated 0.12.0 | `reflex_base/utils/exceptions.py` | a1 FINDING-012 |
| #8168 | docs: forward all of `/_reflex/*` to the backend; docker-example Caddyfiles | docs, `docker-example/*/Caddyfile` | Docs/recipes only; the Caddyfiles must work with real Caddy |

## Gate (from the a2 GAP_ANALYSIS.md)
1. Original repros, each with the a2 positive control first: FINDING-020 (`deploy_gaps_a2/NOTES.md` "ISSUES / A"),
   FINDING-021 (`orchestrator/NOTES.md`, hand-written proxy and real Caddy + nginx), FINDING-023
   (`sessions_a2/NOTES.md` "FIXED CLAIM FINDING-008" on free-threaded 3.14t prod and on 3.14 with
   `PYTHON_THREAD_INHERIT_CONTEXT=1`; also `/mnt/project-files/qa-0.12.0a2/fix-f023/repro.py`).
2. Session regression sweep: the `sessions_a2` cookie matrix (localhost, 127.0.0.1, LAN IP; dev and prod; Redis with 3
   workers); replica and rotation drivers incl. the 3-step rotation the a3 docs describe; status of FINDING-022, 026,
   027, 028. (Safari/Firefox on Masen's Mac run in a separate thread.)
3. A second deployment-shape sweep with real nginx and Caddy: single port, split export with `api_url`, `backend_path`
   behind a subpath, two replicas with the same key behind an nginx upstream, a full key rotation, granian and uvicorn
   workers; each shape against 0.11.0.
4. Final smoke when 0.12.0 final is published (orchestrator), CI green on the release commit (orchestrator).

## Clusters and ports
| cluster | covers | ports (FE / BE) | loopback IP for 80/443 |
|---|---|---|---|
| orchestrator | preflight, packaging, CI, #8167, downstream smoke, final-shape analysis | 3050-3059 / 8050-8059 | 127.0.0.10 |
| `sessions_a3` | gate 1 FINDING-023; gate 2 cookie matrix, FINDING-002/008 still fixed, 022/026/027/028 status, #8165 adversarially | 3140-3159 / 8140-8159 | 127.0.0.20 |
| `replicas_a3` | gate 1 FINDING-020; gate 2 replica + rotation drivers; gate 3 replicas behind nginx upstream, full key rotation, granian/uvicorn workers; #8166 adversarially | 3460-3519 / 8460-8519 | 127.0.0.30 |
| `proxies_a3` | gate 1 FINDING-021 (hand proxy, real Caddy + nginx); gate 3 single port, split export with api_url, backend_path subpath, docker-example Caddyfiles at the a3 tag; each vs 0.11.0 | 3600-3639 / 8600-8639 | 127.0.0.40 |
| verifiers | `<cluster>/verify/` | sessions 3900-3919 / 8900-8919; replicas 4000-4019 / 9000-9019; proxies 3980-3999 / 8980-8999 | 127.0.0.21 / .31 / .41 |

Redis: start your own on the LAST backend port of your range.

## Environment
- `SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa` (this pass; the a2 `$SB`/`$SB2`
  paths in older NOTES no longer exist — substitute these).
- Venvs (READ-ONLY), built by `bootstrap_envs.sh`: `$SB/envs/new` (`reflex[db]==0.12.0a3`), `$SB/envs/prev` (0.11.0 with its
  own-era siblings), `$SB/envs/ctrl-0.12.0a2` (a2 with the a1-train siblings; positive control for 020/021/023),
  `$SB/envs/driver` (playwright, httpx, websockets), `$SB/envs/new-ent` / `prev-ent` (+ `reflex-enterprise[mcp]==0.9.15`).
- Helpers: `$SB/bin/srv_start.sh <venv> <appdir> <log> <wait-url> -- <reflex args>` (own process group, prints `PGID=`,
  waits for HTTP 200) and `$SB/bin/srv_stop.sh <pgid>`.
- Real servers installed: nginx 1.24.0 and Caddy 2.6.2 (no service running). redis-server, node 22, bun.
- 4 CPU, 15 GB RAM. Chromium `/opt/pw-browsers/chromium` only. Python 3.11–3.15 via `uv venv --python`; free-threaded
  via `--python 3.14t`.
- Release source and docs: `git -C /home/user/reflex show v0.12.0a3:<path>`. rxe source: `/home/user/reflex-enterprise`.
- Artifacts: `/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a3/<cluster>/` (agents never run git there).
