# Findings — reflex 0.12.0a3 release-gate pass (2026-12-08)

This pass ran the re-verification gate that `../2026-12-08-v0.12.0a2/GAP_ANALYSIS.md` set for the build carrying the
FINDING-020/021/023 fixes. Everything installed from PyPI into throwaway venvs; nothing ran from a checkout. Each blocking
finding was re-run from its original repro against the a2 positive control first, then on a3, then attacked. Three clusters
(sessions, replicas, proxies), each followed by an independent adversarial verifier (6 agents), plus orchestrator checks.
Real nginx 1.24 and Caddy 2.6.2 ran in parallel, each agent on its own loopback IP. Safari and Firefox run on Masen's Mac in a
separate thread. Rerun commands are in each cluster's `NOTES.md`; `$SB` there is
`/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa`. Findings continue the a2 numbering at FINDING-041.

## Versions under test
- reflex 0.12.0a3 and reflex-base 0.12.0a3 (tags `v0.12.0a3`, `reflex-base-v0.12.0a3`, train `r/pre-2026.12.04-47424220534` @
  `7d0d2a0b4`); every other train package as in a1/a2. 21/21 published.
- Baselines: 0.12.0a2 with the a1 siblings (positive control), 0.11.0 with its own-era siblings.
- Downstream: reflex-enterprise 0.9.15, xy 0.0.10.
- Environment: Linux, 4 CPU, 15 GB; Python 3.12 (3.14, free-threaded 3.14t for FINDING-023); Chromium via Playwright; nginx
  1.24.0 and Caddy 2.6.2 (Ubuntu packages).

## Executive summary
**The three blocking findings are fixed, each confirmed by an independent verifier.**
- FINDING-020 (replicas with different keys loop): the a2 control still makes ~780 session POSTs and ~860 socket opens per tab in
  8 s and loses clicks, also behind real nginx; a3 makes 2 POSTs and 1 socket open per load, keeps one token, loses no click,
  under strict round robin, real nginx, a random balancer, dev mode and the old rotation state. The new 3-step key rotation, run as
  rolling restarts behind the round-robin proxy and behind real nginx over TLS, kept state and lost 0 of 86-87 clicks.
- FINDING-021 (TLS proxy without `api_url`): the a2 control still returns 403 on `/_reflex/session` and `/_upload`; a3 sets the
  `__Host-` cookie, keeps state and uploads with a hand-written proxy, real Caddy (both docker-example Caddyfiles at the a3 tag)
  and real nginx (only the headers self-hosting.md asks for), with `trusted_proxy_hops` 0 and 1 and with no or a wrong
  `X-Forwarded-Proto`.
- FINDING-023 (free-threaded threads keep the session): the a2 control still returns `{"ok":true}` for another session's token
  on 3.14t and on 3.14 with `PYTHON_THREAD_INHERIT_CONTEXT=1`; a3 refuses every case (37-case in-process matrix, prod 1 worker,
  prod + Redis 3 workers, dev), and its results equal a3 on 3.12. The verifier's own bypass (`multiprocessing.pool.ThreadPool`
  created in a request) is refused too. User, logging and otel-style contextvars still reach threads.
- Also: FINDING-012 is fixed (#8167). Session regression sweep unchanged from a2 (cookie matrix on localhost/127.0.0.1/LAN, dev,
  prod, prod + Redis 3 workers; FINDING-002 and 008 stay fixed). Split deployment with `api_url`, `backend_path` behind a subpath,
  same-key replicas behind nginx, granian and uvicorn workers all work on a3 and 0.11.0. xy 0.0.10 and the rxe 0.9.15 AG Grid pass.
  Packaging, resolution and the `.pyi` audit pass.

**What still blocks, if Masen agrees:** one new HIGH finding, verified with real nginx and real Caddy:
- FINDING-041: a proxy that rewrites `Host` and sends `X-Forwarded-Host`, with `trusted_proxy_hops` set as the docs prescribe
  (Azure Front Door, Apache with defaults, nginx's default `Host`), loses every session: state resets on reload, uploads 403.
  0.11.0 works. Present since a1. Workaround: `REFLEX_DEPLOY_URL`. Fix PR #8186 is open.

Severity of new findings: 1 high, 6 low. Unchanged a2 findings: 022, 025, 026, 027, 028, 036. Changed: 029 (browser side improved);
024 widened (pre-existing, MEDIUM): a clean graceful SIGTERM, with no granian panic, also leaks a Redis socket record in about
4 of 50 restarts, so a rolling restart resets one open tab now and then.

Index of new findings:
- FINDING-041: Host-rewriting proxy + X-Forwarded-Host + trusted_proxy_hops (documented): session exchange 403, state lost, uploads 403 (HIGH, regression, since a1)
- FINDING-042: Replicas with different keys: uploads 403 after a reload, and the page and the troubleshooting entry say to reload (LOW, new feature)
- FINDING-043: The refused-origin warning tells an `Origin: null` page to add `null` to deploy_url/cors_allowed_origins, which cannot work and turns off the same-origin websocket (LOW, a3)
- FINDING-044: One forged request uses up the once-per-worker refused-origin warning (LOW, same class as FINDING-028)
- FINDING-045: Free-threaded 3.14t + Redis + several granian workers: intermittent "attached to a different loop" on state access (LOW, pre-existing)
- FINDING-046: nginx's default passive health check with websocket upstreams gives ~10 s of 502s during a rolling restart; no docs example (LOW, docs)
- FINDING-047: The docker-example Caddyfiles answer unforwarded paths (e.g. an app's `/api/*`) with 404.html and HTTP 200 (LOW, recipe, pre-existing)

## Re-verification table
| finding | positive control (a2) | a3 | evidence | cluster |
|---|---|---|---|---|
| 020 replicas with different keys loop | 781 POSTs / 863 sockets in 8 s, 5592 / 5661 in 60 s, 5/5 clicks lost; nginx 784/867 (verifier, own CDP counter: 666/665 in 8 s, 4991/4990 in 60 s) | **fixed**: ~2 POSTs / 1 socket per load, then 0 in every idle window, 1 token, 0 clicks lost (RR, nginx, random, dev, two tabs, idle 135 s, 5 reloads in 5 s, old rotation state); verifier CONFIRMED | `replicas_a3/` | replicas_a3 |
| 021 TLS proxy without api_url | 403 session + upload, count 0 after reload (hand proxy, Caddy compose, nginx single port, Caddy behind TLS edge) | **fixed** in every shape, hops 0/1, no XFP, XFP `http`; verifier CONFIRMED with real Caddy and nginx, new tab, second context, restart | `proxies_a3/` | proxies_a3 |
| 023 free-threaded thread bypass | `{"ok":true}` for executor with B's token / no cookie, B writing A's state (3.14t, 3.14 + env=1) | **fixed**: refused in all cases incl. Redis 3 workers and dev; verifier CONFIRMED + ThreadPool bypass refused | `sessions_a3/` | sessions_a3 |
| 012 deprecation says 0.11.0 | `deprecated in version 0.11.0` | **fixed**: `deprecated in version 0.12.0` | `orchestrator/f012.txt` | orchestrator |
| 002 plain-HTTP cookie | — (fixed in a2) | still fixed: LAN page dev/prod/Redis-3, count kept, upload 200 | `sessions_a3/` | sessions_a3 |
| 008 context-less modify_state | — (fixed in a2) | still fixed on 3.12 (f008 driver identical to a2), worker script as documented | `sessions_a3/` | sessions_a3 |
| 022 rxe grid on plain-HTTP LAN prod | — | unchanged (403 on `/abstract-wrapper-data`, 0 rows) | `sessions_a3/` | sessions_a3 |
| 024 Redis worker death / granian SIGTERM panic | — | widened: also on a clean graceful SIGTERM (verifier: 4 of 50 restarts, Redis MONITOR shows one of two socket records left behind; `on_disconnect` does not await the Redis DEL); panic case unchanged | `replicas_a3/NOTES.md` VERIFICATION | replicas_a3 |
| 025 ASGI workers compile into shared .web | — | unchanged (1 of 1 uvicorn start lost a worker, respawned) | `replicas_a3/` | replicas_a3 |
| 026 dev api_url LAN, page localhost | — | unchanged; the exchange is trusted, so the new warning does not fire | `sessions_a3/` | sessions_a3 |
| 027 cross-site iframe over plain HTTP | — | unchanged (Chromium part) | `sessions_a3/` | sessions_a3 |
| 028 forged http Origin burns plain-HTTP warning | — | unchanged | `sessions_a3/` | sessions_a3 |
| 029 misleading hints without a key | — | changed: prod console says only `Session request failed: 401.`; the dev hint names `REFLEX_SECRET_KEY`; granian worker log unchanged | `replicas_a3/` | replicas_a3 |
| 036 non-default TLS port | — | unchanged (connects to 443; doc says "its own origin") | `proxies_a3/` | proxies_a3 |

## FINDING-041: Host-rewriting proxy + X-Forwarded-Host + trusted_proxy_hops: session exchange 403, state lost on every reload, uploads 403 (HIGH)
- Clusters: `sessions_a3` (hand TLS proxy) and `proxies_a3` (real nginx), independently. Regression vs 0.11.0: **yes** (since a1;
  a2 fails the same way). Verifier: CONFIRMED HIGH with real nginx 1.24 (default `Host $proxy_host`, and a named upstream host)
  and real Caddy 2.6.2 (`header_up Host {upstream_hostport}`); the proxies verifier corroborated it too.
- What happens: the page is `https://<host>`; the proxy rewrites `Host` to the upstream address and sends `X-Forwarded-Host`
  and `X-Forwarded-Proto`; the backend runs prod with `REFLEX_TRUSTED_PROXY_HOPS=1` and no `api_url`/`deploy_url`. The websocket
  connects and events work. `POST /_reflex/session` returns 403 on every load, no cookie is stored, the count resets on reload,
  navigation and back, `POST /_upload` returns 403, API routes see `session: null`. Prod console: `Session request failed: 403.`
  Backend, once per worker: `Refused a browser session to the page at 'https://<host>' ... Add the origin to deploy_url or
  cors_allowed_origins.` At hops 0 the websocket warning says to set `trusted_proxy_hops`, which leads here: the two warnings
  contradict each other. `trusted_proxy_hops=2` and `X-Forwarded-Port` do not help; `REFLEX_DEPLOY_URL` does. 0.11.0 keeps state.
- Documented as working: `docs/hosting/self-hosting.md:109`, `docs/advanced_onboarding/configuration.md:154` ("e.g. Azure Front
  Door"), the `trusted_proxy_hops` docstring (`reflex_base/config.py:174`), `upgrading-to-0-11.md:119`.
- Likely affected (reasoned): Azure Front Door, Apache httpd mod_proxy with defaults (`ProxyPreserveHost Off`, automatic
  X-Forwarded-Host), nginx with `$proxy_host` plus an X-Forwarded-Host line, Caddy with a Host override. Not affected:
  Host-keeping proxies (Traefik, ingress-nginx, ALB, Cloud Run, Fly, Render, Heroku).
- Repro: `FINDING-041.md` (this directory); `proxies_a3/NOTES.md` "ISSUES / X"; `sessions_a3/NOTES.md` VERIFICATION V.1.
- Root cause: `reflex/session_middleware.py:297` `_trusted_origin` compares the Origin with `request.url` (the rewritten Host)
  and never reads the trusted X-Forwarded-Host; `reflex/app.py:775` `_SocketOriginCheck` does.
- Status: fix PR [#8186](https://github.com/reflex-dev/reflex/pull/8186) (session exchange uses the websocket's rule; cherry-picks
  cleanly onto the train; its thread re-ran the hand-proxy repro: 200, state kept, upload 200). Not in a published build.

## FINDING-042: Replicas with different keys: uploads 403 after a reload (LOW)
- Cluster `replicas_a3`; verifier CONFIRMED (fresh tab 403/200 alternating, 6/6 403 after 1-3 reloads, same-key control 6/6 200;
  body `The session does not authorize this client token.`; the page then shows `Your session has expired. Reload the page and try
  again.`, which is wrong and makes it worse). Regression: no (new feature; 0.11.0 has no keys). Two replicas KEYA/KEYB behind strict round robin:
  after a reload every upload returns 403 (6/6), about half on a fresh tab; console only `Upload error: HTTP error! status: 403`.
  The tab keeps its socket's token while the cookie belongs to the other replica's session. sessions.md "Uploads return 403" says
  "Reload the page", which does not help; the `Unrecognized session signing key` entry mentions only lost state. The docs forbid
  different keys and the 3-step rotation never creates this state.
- Repro: `replicas_a3/NOTES.md` "ISSUES / 1" (`drivers/pair.sh`, `drivers/d_uploads.py`); evidence `evidence/a3-diffkeys-uploads.txt`.

## FINDING-043: Refused-origin warning gives dead-end advice for `Origin: null` (LOW, a3)
- Cluster `sessions_a3`; verifier CONFIRMED. `curl -X POST <backend>/_reflex/session -H 'Origin: null' ...` logs `Refused a
  browser session to the page at 'null' ... Add the origin to deploy_url or cors_allowed_origins`. `null` is dropped from the
  trusted list, so with `REFLEX_CORS_ALLOWED_ORIGINS=null` the exchange still returns 403; and the explicit list turns off
  same-origin for the websocket, so the app's own origin then gets 403 on the socket. Following the advice breaks the app.
- Repro: `sessions_a3/NOTES.md` C.1 and VERIFICATION V.3.

## FINDING-044: One forged request uses up the once-per-worker refused-origin warning (LOW)
- Cluster `sessions_a3`; verifier CONFIRMED. A curl with `Origin: http://forged.example` before a real page's refusal leaves the
  log naming only the forged origin. Same class as FINDING-028 and as 0.11.0's websocket warning. Repro: NOTES C.3, V.3.

## FINDING-045: Free-threaded 3.14t + Redis + several granian workers: "attached to a different loop" (LOW, pre-existing)
- Cluster `sessions_a3`; verifier CONFIRMED (a3 5 of 6 legitimate pokes fail, 0.11.0 on 3.14t 5 of 9). granian runs workers as
  threads on free-threaded builds, and they share reflex's one Redis client across event loops. Repro: NOTES A.3, V.3.

## FINDING-046: nginx default passive health check with websocket upstreams: ~10 s of 502s during a rolling restart (LOW, docs)
- Cluster `replicas_a3`; verifier CONFIRMED (defaults: 20 502s over ~9 s, both upstreams disabled in turn; `max_fails=0`: none). With nginx's default `max_fails=1 fail_timeout=10s`, a replica that just came back stays marked failed
  (a websocket's success is recorded only when it closes): 27-33 websocket and 7-11 session 502s `no live upstreams` per rotation
  run; no state or click lost. `max_fails=0` is clean. nginx behavior; self-hosting.md has no upstream example to warn about it.
  Suggested docs line: for rolling restarts behind nginx, set `max_fails=0` on the upstream servers, space restarts further apart
  than `fail_timeout`, or use active health checks.

## FINDING-047: docker-example Caddyfiles answer unforwarded paths with 404.html and HTTP 200 (LOW, recipe, pre-existing)
- Cluster `proxies_a3`; verifier CONFIRMED with both Caddyfiles at the a3 tag: `GET`/`POST /api/<route>` return `200 text/html`
  (the 404 page) while the backend would answer JSON; the README says to add API routes to the matcher. Same in 0.11.0's files.

## Smaller observations (not filed)
- The session exchange trusts `Origin: http://<host>` even when a trusted `X-Forwarded-Proto` says https (curl only: the
  preflight answers 405, so no browser sends it). PR #8186 applies the websocket's rule, which rejects it.
- The a3 refused-origin warning is logged when the exchange refuses an origin; FINDING-026's shape is trusted, so it stays silent.
- nginx with `Host $host` (no port) in front of a non-default TLS port: websocket 403 on a3 and 0.11.0 alike.

## Refuted or narrowed claims
- `sessions_a3` rated FINDING-041 high, `proxies_a3` medium; the verifier confirmed HIGH (documented recipe, regression, every
  reload and upload), noting it is not a security issue and a single setting works around it.
- Restart anomalies in all three clusters (a tab getting a new token after a graceful restart) were traced to FINDING-024: the
  granian SIGTERM panic, and (verifier) a socket record that a clean shutdown leaves in Redis. Pre-existing code, not #8165/#8166.
- replicas_a3 "3-step rotation keeps state": the rotation itself is CONFIRMED (4 verifier runs, 95-97 clicks each, 0 lost, every
  session POST 200); NARROWED in that each run reset one tab once, by FINDING-024, which same-key restarts show too.

## Cluster summaries
- `sessions_a3`: FINDING-023 (in-process matrix, prod, Redis, dev; adjacent contextvar behavior), cookie matrix, FINDING-002/008,
  022/026/027/028 status, #8165 trust probes (ports, hosts, hops, forged https Origin: no fixation), #8166 console wording and
  log-injection probes (CR/LF/ANSI rejected or escaped, 200-char clip). Found FINDING-041 (hand proxy), 043, 044, 045.
- `replicas_a3`: FINDING-020 vs the a2 control under RR, nginx, random and dev; renewal with mismatched keys; 3-step rotation as
  rolling restarts (RR proxy and nginx TLS), the old one-step rotation (no loop, one live reset: the docs change was needed);
  run_keys_a3 single-instance rotation identical to a2; same-key replicas and workers behind nginx vs 0.11.0; #8166 on one backend
  (restarts, key change, outage, debugger pause, cookie deletion, cookie adoption, max-age rollover). Found FINDING-042, 046.
- `proxies_a3`: FINDING-021 in four shapes vs the a2 control and 0.11.0; split deployment (same-site and cross-site), backend_path,
  docker-example Caddyfiles verbatim (incl. Redis + 3 workers), non-default TLS port. Found FINDING-041 (real nginx), 047.
- Orchestrator: preflight (`preflight/NOTES.md`), FINDING-012, xy and rxe on a3, CI, the final-release simulation
  (`orchestrator/NOTES.md`).
