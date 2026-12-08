# deploy_gaps_a2 report — deployment shapes for browser sessions, reflex 0.12.0a2 (2026-12-08)

CLUSTER: deploy_gaps_a2
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/deploy_gaps_a2/ (NOTES.md with every command; dgapp/, drivers/, parent/, evidence/)

## SUMMARY
Shared-key deployments work on a2. Two replicas behind a round-robin proxy, and granian started directly with 3 workers, keep state across reloads, navigation, uploads, renewals and background tasks. A TLS proxy with api_url set and a cross-site iframe (partitioned cookie, also under third-party-cookie phase-out) work too. The single-instance key rotation matrix matches a1.

There are three new problems:
1. Replicas whose keys differ put each tab into a tight loop: about 100 `/_reflex/session` POSTs and 100 socket reconnects per second, clicks are lost, and nothing appears in the console. Following the guide's rolling key rotation ("new,old" on one replica, "old" on another) causes the same loop. Present since a1.
2. Self-hosting.md says a single-port deployment behind a TLS proxy needs no api_url. With 0.12 sessions that is false: the exchange returns 403 and every reload starts fresh. Setting `trusted_proxy_hops` does not help.
3. When granian or uvicorn runs its own workers, every worker compiles into the shared `.web` and `reflex.lock`. This intermittently crashes workers, and once it left a 0-byte committed `bun.lock` and a worker crash-loop.

With third-party cookies blocked, an embedded app shows "Application Error". 0.11.0 does the same (FINDING-007 with a much more common trigger).

## TESTS
- [pass] granian --factory --workers 3 + Redis + shared REFLEX_SECRET_KEY behind rr_proxy: 10/10 inc+reload rounds and 3x3 fresh-context reloads keep state/token; all 3 workers served events.
- [anomaly] granian --workers 3 WITHOUT key (documented "workers reject each other's sessions"): 5/10 reloads reset; fresh tabs reset on every reload because `/_reflex/session` -> 401 on another worker. Console says `Session request failed: 401 ... Check that requests to /_reflex/session reach the backend, for example through your reverse proxy` (blames the proxy). The granian log (no REFLEX_ENV_MODE) shows a dev-wording warning per worker, `REFLEX_SECRET_KEY is not set; browser sessions reset when \`reflex run\` restarts.`, although `reflex run` was not used, plus `Unrecognized session signing key ...`. No reload loop. uvicorn --workers 3 behaves the same (prod wording).
- [pass] Two `reflex run --env prod --backend-only` replicas, one Redis, one key, round-robin proxy serving the static export: 6/6 reloads alternate replicas and keep state; nav ok; upload 200 via the other replica; renewals (ttl 30/refresh 10) alternate replicas, all 200, state kept 40 s.
- [pass] Background task started on one replica, then the tab reloads onto the other: 4/4 rounds receive all 5 ticks (cross-replica deltas via Redis).
- [fail] Replicas with different keys: one tab made 768 session POSTs and 851 socket opens in 8 s, an inc was lost, 8 different client tokens, console silent. a1 control the same (774/785). 0.11.0: 0 POSTs, state kept. (ISSUE A)
- [fail] Rolling key rotation per the guide (rep1 KEYB,KEYA; rep2 KEYA): same loop, 795 POSTs / 877 sockets in 8 s. (ISSUE A)
- [pass] HTTPS, TLS-terminating proxy, prod single port, api_url = public https URL, Redis, 3 workers: only the `__Host-` Secure partitioned cookie issued, reloads, nav, upload 200, bg ticks all ok.
- [fail] TLS proxy, backend without api_url/deploy_url (self-hosting.md's "needs no api_url"): session exchange 403 "backend does not trust the origin", state lost on each reload. Same with trusted_proxy_hops=1, and the same on a1. (ISSUE B)
- [pass] TLS + deploy_url set, proxy that answers 405 for /_reflex/session (#8061): one console hint, retries with backoff, events work, reload fresh (documented).
- [anomaly] self-hosting.md says the HTTPS page's frontend "drops the port and connects to its own origin"; it connects to port 443 (`wss://localhost/_event` from a page on :3465). Pre-existing (same code in 0.11.0); matters only for TLS on a non-default port.
- [pass] Cross-site iframe (parent http://localhost:3461, app http://127.0.0.1:3460): state survives top reloads and frame reload; partitioned `__Host-` cookie (partitionKey http://localhost); the plain Lax cookie is not used cross-site. Same under `--test-third-party-cookie-phaseout`.
- [fail] Cross-site iframe with the 'block third-party cookies' preference: Application Error (SecurityError reading localStorage), on a2 and 0.11.0 alike (FINDING-007, pre-existing). Nothing is reported to the developer.
- [skipped] EmbedPlugin embed (host-page mount). The plugin exists in a2 and 0.11.0, but its only documentation is one line in sessions.md; time.
- [anomaly] CDP Page.setWebLifecycleState frozen has no effect in headless Chromium (renewals continued), so a debugger pause was used to suspend the tab instead.
- [pass] Tab paused 35 s and 135 s (> ttl 20, cookie dropped by the browser): on resume the overdue refresh renews over the open socket, state and token kept, reload keeps state.
- [pass] Tab paused 165 s (> engine.io ping timeout and > ttl): socket dropped, the tab reconnects without a cookie and starts fresh with no error loop (documented idle expiry; silent).
- [pass] max_age rollover (ttl 30, refresh 10, max_age 60, prod+Redis+3 workers): one renewal per 10 s before and after the rollover; the a1 doubled-POST anomaly did not appear (a2 only, single run).
- [pass] Key rotation matrix prod+Redis+GRANIAN_WORKERS=3 on a2: KEY1->KEY1 kept, ->KEY2,KEY1 kept, ->KEY2 reset (documented), ->KEY2,KEY1 kept, no key resets each restart; identical to a1's matrix.
- [anomaly] uvicorn --workers 3, REFLEX_ENV_MODE=prod: one worker slot crash-looped (104 deaths) with 94x `The persisted lockfile is out of sync ... Delete the [bold].../reflex.lock[/bold] directory` (raw rich markup), and `reflex.lock/bun.lock` truncated to 0 bytes. In another run, a worker died with FileNotFoundError '.web/app/_document.js'. (ISSUE C)
- [anomaly] Proxy note: the 0.12 frontend opens the socket with `Sec-WebSocket-Protocol: <reflex version>`. A hand-written proxy that does not echo it fails every handshake with "Sent non-empty 'Sec-WebSocket-Protocol' header but no response was received". This is not documented for self-hosters writing proxies.

## REVERIFIED
- FINDING-007: still-broken. Scope note: it now also covers any cross-site iframe viewed by a user who blocks third-party cookies. Positive control 0.11.0 (`$SB2/envs/prev`) reproduced the same Application Error in the same iframe; a2 shows it too (`evidence/iframe-a2.txt`, `evidence/iframe-a2-block3pc.png`, `evidence/iframe-prev.txt`).
- a1 sessions anomaly "renewal POSTs doubled after max_age rollover": not-run as a verification. a2 showed one POST per refresh period (`evidence/maxage-a2.txt`), but the a1 control was not re-run and the a1 observation was intermittent.

## ISSUES
### A. Replicas with different signing keys (including the documented rolling key rotation) put every tab into a tight session/socket loop
- SEVERITY: high. SINCE: a1. REGRESSION: new-feature (0.11.0 replicas behind the same proxy work).
- REPRO: NOTES.md "ISSUES / A": two `reflex run --env prod --backend-only` replicas (8462 KEYA, 8463 KEYB; or KEYB,KEYA vs KEYA), Redis, `drivers/rr_proxy.py` round-robin with the static export, then `drivers/d_storm.py http://localhost:3460/ 8 --reloads 1`.
- EVIDENCE: `evidence/rep-diffkeys-storm-reloads.txt` (768 POSTs, 851 sockets / 8 s, inc lost), `evidence/rep-rolling-rotation-storm.txt` (795/877), `evidence/ctrl-a1-diffkeys-storm.txt` (a1 774/785), `evidence/prev-replicas-storm.txt` (0.11: 0), `evidence/proxy-diffkeys-loop-excerpt.txt` (WS->8463 / POST->8462 every ~12 ms; 9,036 POSTs in ~110 s during the flap run), `evidence/rep-diffkeys-server-warnings.txt` (one warning per replica, then silence).

### B. Single-port prod behind a TLS-terminating proxy without api_url (what self-hosting.md describes) gets 403 on the session exchange, so every reload starts fresh
- SEVERITY: medium. SINCE: a1. REGRESSION: yes (0.11.0 keeps reload continuity via the sessionStorage token without any exchange).
- REPRO: NOTES.md "ISSUES / B".
- EVIDENCE: `evidence/tls-noapiurl.txt` (a2 hops 0 and 1, a1 control: `403`, `Session request failed: 403. The backend does not trust the origin https://127.0.0.1:3465 ...`, count 0 after reloads); `evidence/tls-deployurl.txt` (deploy_url set: kept). Docs conflict: self-hosting.md "API URL" vs sessions.md "Set api_url to the public backend URL, including when TLS terminates". `_trusted_origin` uses `request.url.scheme`, ignoring the trusted X-Forwarded-Proto.

### C. ASGI-server workers each compile into the shared .web / reflex.lock: intermittent worker crashes, once a 0-byte committed bun.lock and a permanent crash loop
- SEVERITY: medium (intermittent). SINCE: unknown (the frozen-lockfile failure path is new in 0.12; the compile race was not hit on 0.11.0 in 2 runs). REGRESSION: unknown.
- REPRO: NOTES.md "ISSUES / C" (`drivers/lockrace.sh`, repeated; or granian dev then uvicorn prod in one app dir).
- EVIDENCE: `evidence/u1-uvicorn-prod-crashloop-excerpt.txt`, `evidence/lockrace-a2-uvicorn-3-traceback.txt`, `evidence/lockrace-*.txt` (2 of 4 uvicorn starts on a2 hit it; 0 of 2 granian a2; 0 of 2 granian 0.11.0).

## NOT_COVERED
- EmbedPlugin host-page embedding (time). Cross-origin EmbedPlugin is where third-party partitioned cookies and `cors_allowed_origins` matter most.
- Real tab freezing or discarding: headless Chromium ignores `Page.setWebLifecycleState`, so a debugger pause stood in for it. Headed Chromium or a real device would show the browser's own background-tab throttling.
- WebKit/Safari and Firefox. Their partitioned-cookie and third-party storage rules differ: Safari blocks third-party cookies by default, so the iframe case would likely be FINDING-007 out of the box. Firefox's Total Cookie Protection partitions differently.
- The TLS proxy on port 443. The sandbox cannot bind it, so the default-api_url case was emulated with a static build pointed at the page origin.
- The a1 control for the max_age doubled-POST anomaly. 0.11.0 for ISSUE B was not run in the exact TLS shape; that baseline is inferred from the 0.11.0 proxy and iframe runs.
- uvicorn worker races on a1 and 0.11.0 (uvicorn was only installed in my a2 venv). The race is intermittent, so negative runs prove little.
- A nginx or Caddy configuration. The round-robin proxy is hand-written; a real balancer's phase behavior decides how long a tab stays in the ISSUE A loop.
