# sessions_a2 report — reflex 0.12.0a2 browser sessions (2026-12-08)

CLUSTER: sessions_a2
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/sessions_a2/ (NOTES.md has every command; apps/, drivers/, evidence/)

## SUMMARY
#8132 fixes FINDING-002 for page state, reloads, navigation and uploads over plain HTTP: dev by LAN IP, prod by LAN IP, and prod with Redis and 3 workers. #8141 and #8156 fix FINDING-008. Context-less code and worker processes now raise a new, actionable SessionAuthorizationError. Passing the owning session or SessionToken.SYSTEM works, and lifespan tasks, including the api_transformer's own lifespan, still run as SYSTEM. FINDING-005, 007 and 009 are unchanged. No cookie fixation or downgrade path was found through a real TLS-terminating proxy. There are three new problems:
1. A same-origin GET on a plain-HTTP prod page carries no Origin, so the backend never reads the plain cookie. reflex-enterprise 0.9.15's AG Grid ModelWrapper/SSRM therefore shows no rows (403). This is a regression vs 0.11.0, confirmed with the real grid.
2. With api_url set to the LAN address and the page opened at localhost, both cookies are blocked as cross-site. State resets on every reload and uploads return 403, with no message anywhere. Present since a1, regression vs 0.11.0.
3. A forged Origin header makes an HTTPS-only deployment log the plain-HTTP warning for an attacker-chosen origin. That uses up the once-per-worker warning.

## TESTS
- [pass] FINDING-002 dev by LAN IP (d11_lan.py, v_lan_upload.py): a1 control 0 after reload, cookies [], upload 403. a2: 2 after reload with the same token, plain `reflex_session_...; SameSite=Lax` cookie stored, upload 200.
- [pass] FINDING-002 prod plain HTTP by LAN IP (gapp, drive_http.py): a1 control `cookies: []`, counter 3 -> 0, `403 POST /_upload`. a2: counter 3 -> 3, `200 POST /_upload`, `files: hello.txt`.
- [pass] Cookie attributes as issued, captured from CDP. Origin http:// gets two Set-Cookie headers: `__Host-reflex_session_<h>=...; Path=/; Max-Age=604800; HttpOnly; SameSite=None; Secure; Partitioned` and `reflex_session_<h>=...; Path=/; Max-Age=604800; HttpOnly; SameSite=Lax`. Origin https:// or no Origin gets only the `__Host-` one. Chromium keeps both on localhost and 127.0.0.1. On the LAN IP it keeps only the plain one (`InvalidPrefix`).
- [pass] Prod + Redis + GRANIAN_WORKERS=3 over plain HTTP: state survives reload, navigation and back. A new tab gets fresh per-tab state (same as 0.11). Upload 200.
- [pass] Plain-HTTP warning. Exact text: `Warning: Session cookies for the page at 'http://192.0.2.2:3142' are not Secure, because the page is served over plain HTTP, where browsers drop Secure cookies. Serve the app over HTTPS. This warning is logged once per worker.` It is logged once per worker (exactly 3 times with 3 workers; again after a dev hot-reload respawn), and never for localhost or 127.0.0.1 pages.
- [pass] FINDING-008 / #8141 (f008_curl.sh, d_bg_exec.py), dev and prod+Redis. a1 control: executor, plain thread and call_soon_threadsafe ran as SYSTEM without any cookie. a2: these, plus the webhook thread, the lifespan's plain thread, a pool without a session and the bg handler's inner executor, raise `SessionAuthorizationError: No session authorizes this client token: the code runs outside any request or event, such as in a plain thread or an executor, or its request has no valid session cookie. Pass the session that owns the client token as session_token, or SessionToken.SYSTEM for trusted server-side work.` These still work: SYSTEM (webhook and guide sample); `pass=session` from `EventContext.get().session_token`; create_task, to_thread and copy_context with a cookie; lifespan direct, create_task and to_thread; a bg task that uses an executor and then modifies its own token.
- [pass] #8156 worker process (worker_script.py, Redis). a2: without a session it raises the new message. SYSTEM works, the owning session from `app._session_token_manager.decode(cookie)` works, and another session raises. The server reads the worker's write (count 77). a1 control: all four succeed, including an explicitly wrong session.
- [pass] Lifespan shapes on a2: coroutine lifespan task and the api_transformer Starlette `lifespan=` task both run as SYSTEM. Requests never inherit SYSTEM: with no cookie, `ctxinfo` gives session null in dev and in prod with granian and 3 workers.
- [pass] rx.SharedState fan-out across two sessions (d_room.py). A client bump reaches the other session. Server bumps with SYSTEM from a thread, a request or a lifespan task reach both tabs. Only a thread without a session changed (raises; documented).
- [pass] Downgrade/fixation through the TLS proxy (tls_proxy.py with a self-signed cert, `trusted_proxy_hops=1`, prod + Redis + 3 workers, Chromium with --ignore-certificate-errors). (a) The attacker's own plain cookie, planted before the victim's first HTTPS visit, is ignored: the victim gets their own session and it survives reload. (b) With a Secure cookie and a planted plain cookie, the victim's session is kept. (b2) With only the planted plain cookie, the server starts a new session, not the attacker's. (c) Spoofed `X-Forwarded-Proto` or Origin: the cookie choice follows only Origin, and the socket rejects an http Origin behind a trusted https proxy with an actionable warning. (d) Another app's cookie name is ignored.
- [pass] Read-rule edge cases (adv_plain_cookie.sh). The plain cookie is read only with an `http://` Origin. It is not read with an https Origin, no Origin, `null`, an upper-case `HTTP://`, or https + XFP http. A duplicate plain cookie gives no session. A garbage `__Host-` cookie wins over a valid plain one, giving no session.
- [pass] Renewal, a1 vs a2 (d_renew.py, ttl 30, refresh 10, max_age 60). Over HTTPS both are identical: Max-Age 30,30,30,30,20,10, rollover at about 65 s, only `__Host-` sent. Over plain HTTP, a2 renews both cookies with the same Max-Age sequence.
- [pass] Cross-tab (d_crosstab.py): two tabs of one session keep 3/5 for 71 s on a2 by LAN and by localhost, and on a1 by localhost. Each tab renews on its own, the same on a1. The a1 and a2 frontend templates are byte-identical.
- [pass] The guide's server-side sample (SYSTEM) works as written in an API route.
- [fail] FINDING-005 (d7_two_apps.py, two prod copies, generated keys): a1 control and a2 both give `app1 count=0 (want 3)  app2 count=0 (want 5)` in every round. On a2 the copies now share both cookies.
- [fail] FINDING-007 (v_ls_only.py /mini): a1 control and a2 both show `Application Error`. With ThemeProvider patched, a2 never connects and logs no error. The unguarded reads are still at `state.js:1557/1657/1944`.
- [fail] FINDING-009: a1 and a2 both exit 1 after a 30-line traceback ending `ValueError: REFLEX_SECRET_KEY keys must each be at least 32 bytes`, in prod and in dev.
- [fail] Same-origin GET on a plain-HTTP prod page (d_rxe_like.py and the real rxe entgrid). The GET returns 403 `The session does not authorize this client token.` with no Origin sent. POST to the same route returns 200. The localhost page and the HTTPS page return 200. 0.11.0 returns 200. With rxe 0.9.15, `/model` and `/ssrm` show 0 rows on a2 by LAN, and 20 rows on 0.11.0 + rxe 0.9.15. (ISSUE 1)
- [fail] Dev with `REFLEX_API_URL=http://<LAN IP>:8140` and the page opened at `http://localhost:3140/`: both cookies blocked (`InvalidPrefix`, `SchemefulSameSiteLax`), state 3 -> 0, upload 403, nothing logged. a1 behaves the same, but printed a startup SameSite=Lax warning. 0.11.0 works. (ISSUE 2)
- [anomaly] A forged `Origin: http://attacker.invalid` on an HTTPS-only deployment logs the plain-HTTP warning naming that origin. (ISSUE 3)
- [anomaly] A same-origin GET from a plain-HTTP page gets no session. The guide does say this ("only on requests with an http:// Origin header"), but it is easy to miss. All first-party core frontend calls (session POST, upload XHR POST, WS) send Origin.
- [anomaly] On a plain-HTTP non-loopback page, every renewal adds another Chromium "rejected `__Host-` cookie (InvalidPrefix)" entry to DevTools, once per refresh interval. Documented, but noisy.
- [anomaly] The plain and `__Host-` cookies carry the same credential and are interchangeable when presented under either name. A plain cookie is read with any `http://` Origin, including a cross-site one. That matters only for non-browser clients that already hold the cookie, because a browser does not send the SameSite=Lax cookie cross-site.
- [anomaly] A duplicate plain cookie gives no session at all. Over plain HTTP, a cookie tossed from a sibling subdomain (`Domain=parent`) would keep the tab session-less: state reset on each reload, uploads 403. Shown with curl only; not run in a browser.
- [anomaly] Nit: the new message for an rx.SharedState token without a session says "No session authorizes this client token", although `qa-room` is a shared-state token, not a client token.

## REVERIFIED
- FINDING-002: changed. a1 control reproduced (dev LAN: 0 after reload, cookies [], upload 403; prod LAN: counter 3 -> 0, upload 403). On a2 state is kept and uploads return 200 in dev by LAN, prod by LAN and prod + Redis with 3 workers. The scope changed materially: what remains is same-origin GET routes on plain-HTTP prod pages (rxe AG Grid rows 403), filed as ISSUE 1.
- FINDING-005: still-broken. The a1 control and a2 give the same 0/0 in every round. On a2 the copies share two cookies (`__Host-` + plain) instead of one.
- FINDING-007: still-broken. The a1 control and a2 both show `Application Error`. a2 with ThemeProvider patched: socket connected False, no console error. The frontend code is identical a1 -> a2.
- FINDING-008: fixed. The a1 control ran executor, thread and call_soon as SYSTEM without a cookie. a2 raises the new SessionAuthorizationError in dev and in prod + Redis. SYSTEM and the owning session work, lifespan tasks stay SYSTEM, and the #8156 worker process is enforced too.
- FINDING-009: still-broken. a1 and a2 both exit 1 with a 30-line traceback, in prod and in dev.

## ISSUES
### 1. Plain-HTTP prod page: a same-origin GET gets no session, so reflex-enterprise AG Grid ModelWrapper/SSRM shows no rows (403 on /abstract-wrapper-data)
- SEVERITY: high (regression vs 0.11.0, in the deployment shape #8132 says it fixes). It is narrower than FINDING-002 (HIGH), and the guide says to serve production over HTTPS. SINCE: a1 (part of FINDING-002's scope then). REGRESSION: yes.
- REPRO: see NOTES "NEW ISSUE (residual of FINDING-002)".
  1. Start the account stub on 8158.
  2. Copy `apps/entgrid` to a scratch dir and start it:
     `CI=true REFLEX_SECRET_KEY=qa-<64hex> REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8158 REFLEX_API_URL=http://<LAN IP>:3146 srv_start.sh $SB2/envs/new-ent <dir> log http://localhost:3146/ -- run --env prod --frontend-port 3146 --backend-port 3146`
  3. Run `driver/bin/python -I drive_entgrid.py http://<LAN IP>:3146 a2-prod-http-lan`.
  4. Minimal variant without rxe: `apps/sessapp` route `/api/rxe_like` plus `drivers/d_rxe_like.py http://<IP>:3142/ http://<IP>:3142`.
- EVIDENCE:
  - `evidence/entgrid-a2-prod-http-lan.txt`: `[FAIL] /model rows rendered rows=0`, `[FAIL] /ssrm rows rendered rows=0`, `403 GET http://192.0.2.2:3146/abstract-wrapper-data?...` with body `{"detail":"The session does not authorize this client token."}`. Screenshot: `evidence/entgrid-a2-prod-http-lan-model.png`.
  - `evidence/entgrid-a2-prod-local.txt`: the localhost page passes 7/7 on the same build.
  - `evidence/entgrid-prev-prod-http-lan.txt`: 0.11.0 + rxe 0.9.15 passes 7/7 (20 rows). Screenshot: `evidence/entgrid-prev-prod-http-lan-model.png`.
  - `evidence/rxelike-*.txt`: GET 403 with Origin None on the LAN page; POST to the same route 200; https and localhost 200; 0.11.0 200.
- Cause: `SessionMiddleware.__call__` reads the plain cookie only when `origin.startswith("http://")`. Chromium sends no Origin on a same-origin GET, and rxe's `fetch` helper (`reflex_enterprise/utils.py:168`) uses GET for `/abstract-wrapper-data` (`ag_grid/wrapper.py:165`).

### 2. api_url set to the LAN address, page opened at localhost: session cookies blocked as cross-site, state resets on every reload, uploads 403, nothing logged
- SEVERITY: medium. SINCE: a1. REGRESSION: yes.
- REPRO:
  1. Copy `apps/sessapp` to a scratch dir.
  2. Start it: `REFLEX_API_URL=http://<LAN IP>:8140 $SB/bin/srv_start.sh $SB2/envs/new <dir> log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140`. `reflex run` prints `App running at: http://localhost:3140/`.
  3. Run `NO_PROXY=localhost,127.0.0.1,<IP> $SB2/envs/driver/bin/python drivers/d_cookie_matrix.py http://localhost:3140/ http://<IP>:8140 <small file>`.
  4. Repeat with `$SB2/envs/ctrl-0.12.0a1` and `$SB2/envs/prev`.
- EVIDENCE:
  - `evidence/matrix-a2-dev-apiurl-lan.txt` (second block): blocked `InvalidPrefix` + `SchemefulSameSiteLax`, jar [], `after reload: 0`, `403 POST http://192.0.2.2:8140/_upload`; only the console line `Upload error: HTTP error! status: 403`; no server log line.
  - `evidence/matrix-a1-dev-apiurl-lan-localhost.txt`: same loss; a1 at least printed a startup "insecure SameSite=Lax" warning, which a2 removed.
  - `evidence/matrix-prev-dev-apiurl-lan-localhost.txt`: 0.11.0 keeps 3 and the upload returns 200.
- The same page opened by the LAN address works on a2. Setting api_url to the LAN address is the a1 guide's own workaround for FINDING-002.

### 3. A forged Origin makes an HTTPS-only deployment log the plain-HTTP session warning (attacker-chosen origin; uses up the once-per-worker warning)
- SEVERITY: low. SINCE: a2. REGRESSION: new-feature.
- REPRO: NOTES "Downgrade / fixation", ISSUE (low).
  1. Start prod behind `drivers/tls_proxy.py` with `REFLEX_TRUSTED_PROXY_HOPS=1 GRANIAN_WORKERS=1 REFLEX_API_URL=https://<IP>:3143`.
  2. `curl -sk -X POST https://<IP>:3143/_reflex/session -H 'Content-Type: application/json' -H 'Origin: http://attacker.invalid' -d '{}'` and take the plain cookie from the response.
  3. `curl -sk -X POST https://<IP>:3143/api/ctxinfo -H 'Origin: http://attacker.invalid' -H 'Cookie: reflex_session_<h>=<plain>'`.
- EVIDENCE: `evidence/warning-spoof-a2-log-excerpt.txt`: `Warning: Session cookies for the page at 'http://attacker.invalid' are not Secure, because the page is served over plain HTTP ... This warning is logged once per worker.` SessionMiddleware ignores the trusted `X-Forwarded-Proto: https`. The socket origin check honors it. There is no privilege gain: the client only uses its own session.

## NOT_COVERED
- Safari/WebKit (the #8147 localhost case) and Firefox. A WebKit run would show whether Safari on http://localhost really falls back to the plain cookie, and whether the warning stays silent for loopback. Firefox has different SameSite-Lax-by-default and partitioning behavior.
- A real network MITM, and sibling-subdomain cookie tossing in a browser. Both were simulated: the cookie was planted with `add_cookies`, and the duplicate-cookie case was run with curl only.
- ISSUE 2 in prod (only dev was run; the same mechanism applies).
- An a1 + rxe 0.9.15 control for ISSUE 1 (no such venv). a1's failure there is FINDING-002's whole-page failure.
- uvicorn instead of granian, and free-threaded Python, for the lifespan/root-context split.
- A worker script with the disk state manager (only Redis was tested).
- EmbedPlugin and cross-site iframes over plain HTTP (documented as unsupported).
- Python 3.11 and 3.14.
