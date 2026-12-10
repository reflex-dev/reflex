# sessions_a2 — reflex 0.12.0a2 re-verification + adversarial session tests (2026-12-08)

Written incrementally. Paths:
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
SB2=$SB/a2
W=$SB2/apps/sessions_a2            # work dir (apps, logs, out)
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/sessions_a2
A1=/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1
NEW=$SB2/envs/new  CTRL=$SB2/envs/ctrl-0.12.0a1  PREV=$SB2/envs/prev  DRV=$SB2/envs/driver/bin/python
IP=$(hostname -I | awk '{print $1}')   # 192.0.2.2 here
```
Ports: FE 3140-3159, BE 8140-8159 (Redis on 8159). Chromium /opt/pw-browsers/chromium only.

## Setup
- `apps/sessapp/` = a1 `sessions/verify/sessapp_verifier.py` (counter, upload, `/api/variants?how=`, `/api/webhook`,
  `/api/poke_raw`) plus a2 probes: `/api/lifespan?token=&how=direct|create_task|to_thread|thread` (a lifespan task
  runs `app.modify_state` without `session_token` in that way), `/api/pool?token=&pass=none|session|system` (API route ->
  ThreadPoolExecutor -> `run_coroutine_threadsafe(app.modify_state)`), `/api/ctxinfo` (which session an API route sees),
  background handlers `bg_exec` (run_in_executor + rx.run_in_thread, then `app.modify_state` for its own token, no
  session), `bg_exec_inner` (the executor thread itself schedules `app.modify_state`), `bg_exec_inner_session` (same,
  passing `EventContext.get().session_token`). `apps/sessapp_copy/` = identical copy (FINDING-005).
- `apps/gapp/` = a1 guide app (FINDING-002 prod repro), `apps/sapp/` = a1 streams app (FINDING-007).
- `drivers/` = a1 drivers (`qa.py`, `d7_two_apps.py`, `d11_lan.py`, `v_lan_upload.py`, `drive_http.py`, `v_ls_*.py`) + new ones.
- Server start/stop: `$SB/bin/srv_start.sh <venv> <appdir> <log> <wait-url> -- <reflex args>` (prints PGID), `$SB/bin/srv_stop.sh <pgid>`.

## FINDING-009 (short REFLEX_SECRET_KEY traceback) — STILL BROKEN
```
mkdir -p $W/k9 && cp -r $W/sessapp_copy/* $W/k9/ && cd $W/k9
for v in ctrl-0.12.0a1 new; do REFLEX_TELEMETRY_ENABLED=false REFLEX_SECRET_KEY=short-key-31-bytes-xxxxxxxxxxxx timeout -k 5 180 setsid $SB2/envs/$v/bin/reflex run --env prod --frontend-port 3150 --backend-port 3150 > $W/logs/f009-$v.log 2>&1; echo "$v exit=$?"; done
```
- a1 control: exit 1, 30-line traceback ending `ValueError: REFLEX_SECRET_KEY keys must each be at least 32 bytes`.
- a2: identical (exit 1, 30 lines, `reflex/reflex.py:912 run -> :714 _run -> reflex_base/session.py:109`). Dev mode with
  `REFLEX_SECRET_KEY=qa-<64 chars>,short` is the same. Evidence `f009-new.log`.

## FINDING-002 dev by LAN IP (a1 sessions S-4) — FIXED
App `$W/sessapp` (dev, FE 3140 / BE 8140, default api_url, `--loglevel debug`).
```
$SB/bin/srv_start.sh $CTRL $W/sessapp $W/logs/a1-dev.log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140 --loglevel debug
cd $W/drivers; export NO_PROXY=localhost,127.0.0.1,$IP no_proxy=localhost,127.0.0.1,$IP
$DRV d11_lan.py http://$IP:3140/ ; $DRV v_lan_upload.py http://$IP:3140/ $W/out/hello.txt $W/out/x.png
# stop, repeat with $NEW (log a2-dev.log)
```
- a1 control (reproduces): `after reload: 0 token same: False`; Set-Cookie only `__Host-...; SameSite=None; Secure; Partitioned`,
  CDP `InvalidPrefix`, `cookies: []`; upload `POST http://192.0.2.2:8140/_upload 403`, console `Upload error: HTTP error! status: 403`.
- a2: `after reload: 2 token same: True`. `/_reflex/session` now returns TWO Set-Cookie headers: `__Host-reflex_session_4327e90fea3a=...;
  Path=/; Max-Age=604800; HttpOnly; SameSite=None; Secure; Partitioned` (CDP still reports `InvalidPrefix` for it, as the guide says)
  and `reflex_session_4327e90fea3a=...; Path=/; Max-Age=604800; HttpOnly; SameSite=Lax` (stored: domain 192.0.2.2, secure False).
  Upload `POST .../_upload 200`, `uploaded text: 'hello.txt:13'`. Console clean.
- Server warning, logged once (exact): `Warning: Session cookies for the page at 'http://192.0.2.2:3140' are not Secure, because the
  page is served over plain HTTP, where browsers drop Secure cookies. Serve the app over HTTPS. This warning is logged once per worker.`
  Evidence: `out/f002-a1-dev-lan*.txt`, `out/f002-a2-dev-lan*.txt`.

## FINDING-008 (#8141) context-less modify_state — FIXED
`drivers/f008_curl.sh <backend>` (curl: creates a session, then pokes via every route; "WITH cookie" = the session cookie that owns the
token), `drivers/d_bg_exec.py <frontend url>` (Chromium, background handlers).
- a1 control (reproduces): `webhook thread default: {"ok":true}`; variants executor / thread / call_soon_threadsafe_from_thread ok:true
  WITHOUT any cookie (implicit SYSTEM). create_task / to_thread / thread_ctxcopy raise `The session does not authorize this client token.`
  without cookie. Lifespan direct/create_task/to_thread/thread all ok. pool none/session/system all ok. bg_exec / bg_exec_inner /
  bg_exec_inner_session all ok.
- a2: webhook thread default, variants executor / thread / call_soon (with or without cookie), lifespan `thread`, `pool pass=none` and
  `bg_exec_inner` raise `SessionAuthorizationError` with the new message (exact):
  `No session authorizes this client token: the code runs outside any request or event, such as in a plain thread or an executor, or
  its request has no valid session cookie. Pass the session that owns the client token as session_token, or SessionToken.SYSTEM for
  trusted server-side work.`
  Still working: `webhook mode=system`, guide_example (SYSTEM), `pool pass=session` (session taken from `EventContext.get().session_token`
  in the route) and `pass=system`, lifespan `direct`/`create_task`/`to_thread` (SYSTEM, as documented), create_task/to_thread/
  thread_ctxcopy WITH cookie, `bg_exec` (run_in_executor + rx.run_in_thread, then modify_state of its own token from the bg task),
  `bg_exec_inner_session` (passes the event's session into the executor). Lifespan `thread` raising matches the guide (only
  create_task/to_thread inherit SYSTEM). Evidence `out/f008-a{1,2}-dev.txt`, `out/bg-a{1,2}-dev.txt`.
- Note: an API route request without a session cookie that uses create_task gets the new long message (it mentions "or its request
  has no valid session cookie", so it still fits); `poke_raw` without cookie still returns the generic 403 JSON.

## FINDING-002 prod plain HTTP on a non-loopback host (a1 guide row) — FIXED
```
KEY=qa-abab...(64 hex, in $W/out/key.txt)
cd $W/gapp && REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=http://$IP:3142 $SB/bin/srv_start.sh $CTRL $W/gapp $W/logs/f002-a1-prod.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142
cd $W/drivers && NO_PROXY=localhost,127.0.0.1,$IP no_proxy=... $DRV drive_http.py http://$IP:3142/ $W/out/hello.txt
# stop, repeat with $NEW (log f002-a2-prod.log)
```
- a1 control (reproduces): `cookies: []`, counter 3 -> `after reload: counter: 0`, `403 POST /_upload`, console `Upload error: HTTP error! status: 403`.
- a2: `cookies: [('reflex_session_e748d4b0de66', False, 'Lax')]`, `after reload: counter: 3`, `200 POST /_upload`, `files: hello.txt`; one
  warning `Session cookies for the page at 'http://192.0.2.2:3142' are not Secure, ...`. (`bg: err: ImmutableStateError` is the gapp's own
  intentional guide check, same on a1.) Evidence `out/f002-a{1,2}-prod.txt`.

## Cookie matrix (a2) — `drivers/d_cookie_matrix.py <page> <backend> <file>`
Records exact Set-Cookie of `/_reflex/session` (CDP), blocked cookies, jar, which session `/api/ctxinfo` sees for a GET and a POST fetch from
the page, upload, reload / navigation / back / new tab.
- dev, page `http://localhost:3140` and `http://127.0.0.1:3140`: BOTH cookies issued (`__Host-...; Path=/; Max-Age=604800; HttpOnly;
  SameSite=None; Secure; Partitioned` + `reflex_session_...; Path=/; Max-Age=604800; HttpOnly; SameSite=Lax`); Chromium keeps both
  (partitionKey http://localhost). No warning (Secure cookie is present). State kept on reload/nav/back, new tab gets fresh tab state (0),
  upload 200.
- dev, page `http://192.0.2.2:3140`: same two Set-Cookie lines, `__Host-` blocked `InvalidPrefix`, plain stored; everything works; warning once
  per worker (a hot reload respawned the worker and it was logged once more, as designed).
- prod + Redis + `GRANIAN_WORKERS=3`, `REFLEX_API_URL=http://192.0.2.2:3142`, page `http://192.0.2.2:3142` (`out/matrix-a2-prod-redis.txt`):
  state kept across reload / nav / back, upload 200, warning logged exactly 3 times (once per worker).
  ANOMALY (documented limitation): a same-origin `fetch(GET)` from the plain-HTTP page carries no `Origin`, so the backend does NOT read the
  plain cookie: `/api/ctxinfo` GET -> `{"session":null}` while POST -> the session. Any custom API route (or plugin data route) that a
  plain-HTTP page calls with a same-origin GET sees no session; the same GET from an HTTPS page does. The guide says so ("only on requests
  with an http:// Origin header"), but it is easy to miss. All first-party frontend calls (session POST, upload XHR POST, WS) carry Origin.

## Header-level read rule — `drivers/adv_plain_cookie.sh <backend> <http page origin>` (`out/adv-plain-a2-dev.txt`)
Exact: Origin `http://...` -> two Set-Cookie (Secure + plain); Origin `https://...` or no Origin -> only the `__Host-` one.
Plain cookie read only with an `http://` Origin: https Origin, no Origin, `null`, `HTTP://` (upper case), https Origin + `X-Forwarded-Proto: http`
-> session null. Duplicate plain cookie -> null. Garbage `__Host-` + valid plain (http Origin) -> null (Secure wins even when invalid).
Other app's cookie name -> null. Observations: the plain and `__Host-` cookies carry the same credential format, interchangeable (plain value
sent as `__Host-` on an https Origin authenticates, and vice versa); a plain cookie with ANY http Origin (e.g. `http://evil.example`) is read
(a browser would not send the SameSite=Lax cookie cross-site, so only matters for non-browser clients that already hold the cookie).

## #8156 worker process — FIXED / works as documented (`drivers/worker_script.py`, `out/worker-8156.txt`)
Run in the app dir against the prod+Redis server above (same Redis, same key):
```
cd $W/sessapp; REFLEX_TELEMETRY_ENABLED=false REFLEX_REDIS_URL=redis://localhost:8159/0 REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=http://$IP:3142 \
  $NEW/bin/python $W/drivers/worker_script.py http://localhost:3142      # then with $CTRL
```
- a2: no session -> `SessionAuthorizationError: No session authorizes this client token: ...` (new message); `SessionToken.SYSTEM` OK; the owning
  session (`app._session_token_manager.decode(cookie)`) OK; another session -> `The session does not authorize this client token.`; the
  server then reads `count 77` (written by the worker with the owner session) through Redis.
- a1 control: all four succeed, INCLUDING an explicitly passed wrong session (`other: OK`, server reads 99).
- The worker did not need any extra initialization (`app.modify_state` worked right after importing the app module).
- Same probes (f008_curl.sh) in prod + Redis + 3 workers: identical to dev (`out/f008-a2-prod-redis.txt`); requests do not inherit the
  lifespan SYSTEM context (`ctxinfo (no cookie)` -> null, executor/thread variants raise).

## Downgrade / fixation through a TLS-terminating proxy (a2) — NO FIXATION FOUND
Setup: `$W/tls/{cert,key}.pem` from `openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj "/CN=$IP"
-addext "subjectAltName=IP:$IP,DNS:localhost"`; proxy `drivers/tls_proxy.py 3143 3142 cert.pem key.pem` (TLS on 3143 -> 127.0.0.1:3142, appends
`X-Forwarded-Proto: https` / `X-Forwarded-For`, Connection: close per request, pipes WS upgrades). Server: prod + Redis + 3 workers:
```
cd $W/sessapp && REFLEX_TRUSTED_PROXY_HOPS=1 REFLEX_REDIS_URL=redis://localhost:8159/0 GRANIAN_WORKERS=3 REFLEX_SECRET_KEY=$KEY \
  REFLEX_API_URL=https://$IP:3143 $SB/bin/srv_start.sh $NEW $W/sessapp $W/logs/a2-prod-tls.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142
cd $W/tls && setsid $DRV $W/drivers/tls_proxy.py 3143 3142 $W/tls/cert.pem $W/tls/key.pem > $W/logs/tls_proxy.log 2>&1 &
cd $W/drivers && NO_PROXY=...,$IP $DRV d_tls_fixation.py https://$IP:3143 ; ./adv_spoof.sh $IP 3143 3142
```
`d_tls_fixation.py`: the attacker POSTs `/_reflex/session` with `Origin: http://<host>:3143` and gets their OWN plain cookie, then plants it in the
victim's jar for the host (`add_cookies`, what a MITM on any `http://<host>` response or a sibling subdomain can do). Chromium with
`--ignore-certificate-errors`. Result (`out/tls-fixation-a2.txt`):
- (a) planted before the victim's first HTTPS visit: the HTTPS page gets only `__Host-...; SameSite=None; Secure; Partitioned`, its session
  != attacker's, state survives reload with the same session.
- (b) victim already has a Secure session, plain planted, reload: same victim session, count 3 kept.
- (b2) Secure cookie gone, only the planted plain one: HTTPS page ignores it and starts a NEW session (count 0), not the attacker's.
- (c) `adv_spoof.sh` (`out/adv-spoof-a2.txt`): session POST via proxy with `Origin: https` (+ client `X-Forwarded-Proto: http`) or no Origin -> only
  `__Host-`; forged `Origin: http://...` -> both. The event socket rejects `Origin: http://<host>:3143` through the proxy with an actionable
  warning (`the page was loaded over http but the trusted X-Forwarded-Proto says https ...`). (engine.io polling answers 400 "Invalid
  transport" for every curl probe, so the socket verdicts come from the server log, not the status code.)
- (d) another app's cookie name -> ignored (`adv_plain_cookie.sh`, `other app name cookie` -> null).
- ISSUE (low): SessionMiddleware decides "plain-HTTP page" from the `Origin` header alone and ignores the trusted `X-Forwarded-Proto`, so ONE
  forged request makes an HTTPS-only deployment log the plain-HTTP warning naming an attacker-chosen origin, and burns the once-per-worker
  flag (a real plain-HTTP misconfiguration later is not logged). Repro on a fresh single-worker server behind the proxy:
  ```
  cd $W/sessapp && QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=60 REFLEX_TRUSTED_PROXY_HOPS=1 GRANIAN_WORKERS=1 REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=https://$IP:3143 \
    $SB/bin/srv_start.sh $NEW $W/sessapp $W/logs/a2-prod-tls-renew.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142
  (proxy as above)  C=reflex_session_4327e90fea3a
  P=$(curl -sk --noproxy '*' -D - -o /dev/null -X POST https://$IP:3143/_reflex/session -H 'Content-Type: application/json' -H "Origin: http://attacker.invalid" -d '{}' | grep -i "^set-cookie: $C=" | sed "s/^[^=]*=\([^;]*\).*/\1/")
  curl -sk --noproxy '*' -X POST https://$IP:3143/api/ctxinfo -H "Origin: http://attacker.invalid" -H "Cookie: $C=$P"
  grep -A2 "are not Secure" $W/logs/a2-prod-tls-renew.log
  ```
  -> `Warning: Session cookies for the page at 'http://attacker.invalid' are not Secure, because the page is served over plain HTTP, where
  browsers drop Secure cookies. Serve the app over HTTPS. This warning is logged once per worker.` (`out/warning-spoof-a2.txt`). The HTTPS
  server also issues/reads plain cookies for such requests even though its trusted proxy says the request arrived over https (no
  privilege gain: the client only uses its own session).

## FINDING-005 (two copies of one app, different keys) — STILL BROKEN (changed: two shared cookies now)
```
(cd $W/sessapp && REFLEX_API_URL=http://localhost:3142 GRANIAN_WORKERS=1 $SB/bin/srv_start.sh <venv> $W/sessapp $W/logs/f005-<v>-a.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142)
(cd $W/sessapp_copy && REFLEX_API_URL=http://localhost:3144 GRANIAN_WORKERS=1 $SB/bin/srv_start.sh <venv> $W/sessapp_copy $W/logs/f005-<v>-b.log http://localhost:3144/ -- run --env prod --frontend-port 3144 --backend-port 3144)
cd $W/drivers && $DRV d7_two_apps.py http://localhost:3142/ http://localhost:3144/
```
- a1 control: rounds 0/1/2 `app1 count=0 (want 3)  app2 count=0 (want 5)`, one cookie `__Host-reflex_session_4327e90fea3a`, 8 session POSTs,
  `Unrecognized session signing key` once per server.
- a2: identical counts and POSTs; the jar now holds BOTH `__Host-reflex_session_4327e90fea3a` and `reflex_session_4327e90fea3a` (localhost
  page gets both), both shared by the two copies. Console only favicon 404s. Evidence `out/f005-a{1,2}-prod.txt`.

## FINDING-007 (blocked localStorage) — STILL BROKEN (unchanged; frontend code identical a1 -> a2)
`$W/sapp` = a1 streams app + `drivers/mini_page.py` appended; dev FE 3140 / BE 8140 (`XDG_CONFIG_HOME=$SB/apps/bgstate/xdg`).
```
$SB/bin/srv_start.sh <venv> $W/sapp $W/logs/f007-<v>-dev.log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140
cd $W/drivers && $DRV v_ls_only.py http://localhost:3140 $W/out/f007-<v>-ls-only.png /mini
# scoping experiment (a2 only, own .web): wrap react-theme.js localStorage calls (see python snippet in this NOTES' history:
#   replace "localStorage." by "__safeLS." and prepend a try/catch shim), then
$DRV v_ls_probe.py http://localhost:3140 ; $DRV v_ls_probe.py http://localhost:3140 control
```
- a1 control and a2: body `Application Error`, 111 storage hits, 213 console errors, `SecurityError ... <ThemeProvider>` (`out/f007-a{1,2}-ls-only.txt`).
- a2 with ThemeProvider patched: `exposed (on_mount call_script ran): False`, `socket connected: False`, click does nothing, NO console error
  (control without blocking: True/True/clicks=1). The unguarded `window.localStorage.getItem(sessionRefreshStorageKey())` reads are still at
  `reflex_base/.templates/web/utils/state.js:1557` and `:1657` (and `removeItem` at `:1944`) in the a2 wheel.

## Renewal (item 4) — no hidden change a1 -> a2 (`drivers/d_renew.py`, QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=60, prod, 1 worker)
- HTTPS via proxy, a2 and a1 identical: renewal POST every 10 s, `__Host-` Max-Age 30,30,30,30,20,10 (capped by max_age), rollover at ~65 s ->
  count 3 -> 0 (documented), then Max-Age 30 again; only the `__Host-` cookie is ever sent to the HTTPS page (`out/renew-a{1,2}-https.txt`).
- Plain HTTP (`REFLEX_API_URL=http://$IP:3142`, page by IP), a2: every renewal sends both cookies with the same Max-Age sequence; the plain one
  is stored, the `__Host-` one is blocked (`InvalidPrefix`) at EVERY renewal (Chromium's Issues panel collects one entry per refresh
  interval; documented). State kept until the max-age rollover, as on HTTPS (`out/renew-a2-http.txt`).

## #8141 regression hunt: first-party paths
- rx.SharedState (`Room`, the guide's `_link_to` pattern) across TWO sessions (two browser contexts) — `drivers/d_room.py <fe> <be>`:
  client bump fans out to the other session (1/1); server bumps of the shared token: request without session -> error, request with
  SYSTEM ok, thread without session -> a2 raises (a1 ok), thread with SYSTEM ok, lifespan ok; every successful bump reaches both tabs.
  Only the documented thread case changed (`out/room-a{1,2}-dev.txt`). Nit: the error for the shared token says "No session authorizes
  this client token" although `qa-room` is a shared-state token, not a client token.
- Lifespan shapes: `app.register_lifespan_task` coroutine (direct / create_task / to_thread) and the `api_transformer` Starlette app's own
  `lifespan=` context (which starts a task) all run as SYSTEM on a2 (`out/stlifespan-a{1,2}-dev.txt`). `_setup_event_processor` is
  registered at `App()` init when `enable_state`, so user lifespan tasks are created after the SYSTEM context is attached.
- Background handlers: executor / `rx.run_in_thread` work and then `app.modify_state` for the tab's own token works (bg_exec); uploads work
  on every page type tested; on_load/events unaffected. No first-party path found that newly raises.

## Cross-tab renewal (`drivers/d_crosstab.py`, QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=120, prod, 1 worker) — no change a1 -> a2
Two tabs of one session (3 / 5): a2 by LAN IP (plain cookie only) and by localhost (both cookies), and a1 by localhost, all keep 3/5 for
71 s; each tab renews on its own (pairs of POSTs every 6-12 s; a1 shows the same pattern). The frontend templates are byte-identical in
the a1 and a2 wheels (`diff -r .../reflex_base/.templates/web`), so POST timing differences are timing only. `out/crosstab-a{1,2}.txt`.

## NEW ISSUE: dev with api_url set to the LAN address, page opened at the printed http://localhost:3140/ -> state resets, uploads 403, silent
```
cd $W/sessapp && REFLEX_API_URL=http://$IP:8140 $SB/bin/srv_start.sh <venv> $W/sessapp $W/logs/<v>-dev-apiurl-lan.log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140
cd $W/drivers && NO_PROXY=localhost,127.0.0.1,$IP no_proxy=... $DRV d_cookie_matrix.py http://localhost:3140/ http://$IP:8140 $W/out/hello.txt
```
(`reflex run` prints `App running at: http://localhost:3140/` in this setup.) The page is on `localhost`, the backend on `192.0.2.2`: cross-site.
- a2: both Set-Cookie lines arrive; Chromium blocks `__Host-` (`InvalidPrefix`) and the plain one (`SchemefulSameSiteLax`); jar empty;
  `after reload: 0`; `403 POST http://192.0.2.2:8140/_upload`; console only `Upload error: HTTP error! status: 403`; server logs nothing (the
  a1 startup warning about insecure SameSite=Lax is gone in a2). `out/matrix-a2-dev-apiurl-lan.txt` (second block).
- a1: plain `reflex_session_...; SameSite=Lax` only, blocked `SchemefulSameSiteLax`, same loss + 403; a1 at least printed the startup warning.
  `out/matrix-a1-dev-apiurl-lan-localhost.txt`.
- 0.11.0 (`$W/prev/sessapp`, `$PREV`): count kept 3, upload 200 (`out/matrix-prev-dev-apiurl-lan-localhost.txt`).
- The same page opened by the LAN address works on a2 (first block). Same mechanism applies to prod with `REFLEX_API_URL=http://<LAN IP>:<port>`
  browsed via localhost (not run). This is the a1 guide's own dev workaround for FINDING-002 ("set api_url to the address that the browser
  uses") hit from the other host name; #8132 does not cover it (the cookie exchange 200s, nothing in console or server log says the
  cookie was refused).

## NEW ISSUE (residual of FINDING-002): on a plain-HTTP page (prod, non-loopback host) a same-origin GET gets no session -> 403
reflex-enterprise 0.9.15's AG Grid ModelWrapper/SSRM data route (`reflex_enterprise/components/ag_grid/wrapper.py:141-165` @v0.9.15) is a
GET route that reads `X-Reflex-Client-Token` and calls `app.modify_state(token)` with the request's session; the browser side
(`reflex_enterprise/utils.py:168 fetch`) calls `fetch(url, {credentials: 'include', headers: {'X-Reflex-Client-Token': getToken()}})`, i.e. a
default-method GET. In prod the page and backend share one origin, so Chromium sends NO `Origin` header with that GET, and SessionMiddleware
reads the plain cookie only with an `http://` Origin. `$W/sessapp` route `/api/rxe_like` copies `get_data` verbatim (state class S);
`drivers/d_rxe_like.py` issues the identical fetch from the page (plus a POST to the same route for contrast).
```
cd $W/sessapp && REFLEX_REDIS_URL=redis://localhost:8159/0 GRANIAN_WORKERS=3 REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=http://$IP:3142 \
  $SB/bin/srv_start.sh $NEW $W/sessapp $W/logs/a2-prod-rxelike-http.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142
cd $W/drivers && NO_PROXY=localhost,127.0.0.1,$IP no_proxy=... $DRV d_rxe_like.py http://$IP:3142/ http://$IP:3142
```
- a2, plain HTTP page `http://192.0.2.2:3142`: `GET (rxe ag_grid shape): 403 {"detail":"The session does not authorize this client token."}`,
  `GET sent Origin header: None`; the POST to the same route: 200 (Origin sent). Jar: plain cookie only. (`out/rxelike-a2-prod-http.txt`)
- a2, `REFLEX_API_URL=http://localhost:3142`: page `http://localhost:3142` -> GET 200 (Chromium keeps the `__Host-` cookie on localhost and it
  is read without Origin); page `http://192.0.2.2:3142` -> GET 403 (`out/rxelike-a2-prod-local.txt`).
- a2 behind the TLS proxy, page `https://192.0.2.2:3143`: GET 200 (`out/rxelike-a2-prod-https.txt`).
- Dev is not affected (FE and BE are different origins, so the GET is a CORS request that carries Origin).
- So #8132's "state survives a reload and uploads no longer return 403" holds, but any same-origin GET that needs the session (rxe AG Grid
  ModelWrapper/SSRM rows, custom `api_transformer` GET routes) still returns 403 on a plain-HTTP prod page by LAN address. a1: the whole page
  had no session there (FINDING-002). 0.11.0: no session checks. The real rxe grid was NOT run here (rxe from PyPI refuses `--env prod`
  without login); the conclusion is from the verbatim route + fetch shape. Hand to downstream_a2 to confirm with a real grid.

- 0.11.0 baseline (`$W/prev/sessapp` = copy of the same app, `$PREV`, prod, `REFLEX_API_URL=http://$IP:3142`, same driver): GET 200 `{"rows":2}`
  (`out/rxelike-prev-prod-http.txt`). Regression vs 0.11.0: yes.

### Confirmed with the real reflex-enterprise 0.9.15 grid (a1 `enterprise/entgrid` app, `drive_entgrid.py`)
Account stub on MY port (the stub reads `QA_ACCOUNT_PORT`):
```
cd $W && QA_FIXTURE_TOKEN=qa-fixture-token QA_ACCOUNT_PORT=8158 QA_ACCOUNT_AUDIT=$W/logs/acct_audit.log setsid $DRV -I /home/user/reflex-testing/prerelease-testing/fixtures/enterprise/account_stub.py > $W/logs/acct_stub.log 2>&1 &
cp -r $A1/enterprise/entgrid $W/entgrid; cp $A1/enterprise/drivers/drive_entgrid.py $W/entdrivers/
cd $W/entgrid && CI=true REFLEX_SECRET_KEY=$KEY REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8158 REFLEX_API_URL=http://$IP:3146 \
  $SB/bin/srv_start.sh $SB2/envs/new-ent $W/entgrid $W/logs/entgrid-a2-prod-http.log http://localhost:3146/ -- run --env prod --frontend-port 3146 --backend-port 3146
cd /tmp && NO_PROXY=localhost,127.0.0.1,$IP no_proxy=... $DRV -I $W/entdrivers/drive_entgrid.py http://$IP:3146 a2-prod-http-lan
```
- a2 + rxe 0.9.15 (`$SB2/envs/new-ent`), page `http://192.0.2.2:3146`: `[FAIL] /model rows rendered rows=0`, `[FAIL] /ssrm rows rendered rows=0`,
  `403 GET http://192.0.2.2:3146/abstract-wrapper-data?...` body `{"detail":"The session does not authorize this client token."}` (both
  grids). Bump over WS, bg ticker, State grid, /coldefs pass. Cookie jar: `reflex_session_9f58ddf8812d` (plain) only. No console message
  beyond the 403 resource errors and the AG Grid trial banner (`out/entgrid-a2-prod-http-lan.{txt,json}`, `shots/entgrid-a2-prod-http-lan-*.png`).
- Same build, `REFLEX_API_URL=http://localhost:3146`: page `http://localhost:3146` -> 7/7 PASS (20 rows each); page `http://192.0.2.2:3146` ->
  /model and /ssrm FAIL again (`out/entgrid-a2-prod-local.txt`).
- 0.11.0 + rxe 0.9.15 (`$SB2/envs/prev-ent`, copy `$W/prev/entgrid`), page `http://192.0.2.2:3146`: 7/7 PASS, 20 rows each
  (`out/entgrid-prev-prod-http-lan.txt`). -> regression vs 0.11.0.
- Fix direction (for the report, not applied): the safest is client-side, making first-party fetches carry an Origin (rxe's
  `fetch` / any data route the frontend calls: non-GET, or a request that the browser sends with Origin). A backend-side rule
  ("no Origin + plain-HTTP request -> read the plain cookie") is only safe with trusted scheme information: behind a TLS proxy that
  sends no `X-Forwarded-Proto`, an HTTPS page's same-origin GET also arrives as plain HTTP without Origin, which would re-open the
  fixation path #8132 closes. (Chromium sends no `Sec-Fetch-*` headers to a plain-HTTP LAN origin, so those cannot be used.)
  At minimum the guide should say that same-origin GET routes get no session on plain-HTTP pages.

## Artifact map
- `$W/out/<file>` in the commands above is `evidence/<file>` here; `$W/drivers/` is `drivers/`; `$W/<app>` is `apps/<app>` (copy an app back
  to a scratch dir before running it; never run inside this directory). `$W/prev/sessapp` and `$W/prev/entgrid` were plain copies of
  `apps/sessapp` / `apps/entgrid` used for the 0.11.0 baselines. `$W/entdrivers/drive_entgrid.py` = `drivers/drive_entgrid.py` (it writes to
  `../out` and `../shots` relative to itself). The TLS key is not kept: regenerate with the openssl line above. `KEY` is any
  `qa-` + 64 hex test key (here `qa-abab...ab`).
- Logs stay in `$W/logs/` (not copied): `a2-dev.log`, `a2-prod-redis.log`, `a2-prod-tls*.log`, `f00*-*.log`, `entgrid-*.log`.

## Cleanup
All servers stopped by process group (srv_stop.sh): dev/prod sessapp, gapp, sapp, entgrid, the TLS proxy, the account stub (8158) and
Redis (8159). Ports 3140-3159 / 8140-8159 free at the end. `.web/` deleted from every app dir. Process selection was always by PGID that
I started (an attempted pattern-based stop was refused by the harness and not run).

## Summary
- FINDING-002: FIXED for page state, reload, uploads (dev by LAN, prod by LAN, prod + Redis + 3 workers). Residual: same-origin GET routes
  get no session on a plain-HTTP prod page (rxe AG Grid ModelWrapper/SSRM rows -> 403; regression vs 0.11.0).
- FINDING-005: still broken (two cookies now shared). FINDING-007: still broken (unchanged code). FINDING-008: fixed (+ #8156 fixed).
  FINDING-009: still broken.
- New: dev/prod with api_url = LAN address, page opened at localhost -> silent state loss + upload 403 (since a1, regression yes).
  Plain-HTTP warning can be triggered by a forged Origin on an HTTPS-only deployment (log spoof, burns the once-per-worker flag).
- No cookie fixation / downgrade path found (TLS proxy, planted plain cookie, both cookies, spoofed headers, other app's cookie).
- No first-party #8141 regression found (bg tasks + executors, uploads, SharedState fan-out, lifespan incl. api_transformer lifespan).

## VERIFICATION (independent)
Verifier ran 2026-12-08 03:43-04:05 UTC in its own dir `V=$SB2/apps/verify_sessions_a2` (fresh copies of `apps/sessapp`, `apps/entgrid`,
`drivers/`; no reporter process, `.web` or port reused). Ports FE/BE 3900-3902 / 8900, account stub 8918, TLS proxy 3901. Key: `qa-` + 64 hex
(`cd`x32). Everything was stopped by process group at the end; `.web/` deleted. New evidence: `verify/` (this dir). `IP=192.0.2.2`.

Common: `D=$SB2/envs/driver/bin/python`, client env `NO_PROXY=localhost,127.0.0.1,$IP no_proxy=localhost,127.0.0.1,$IP`.

### ISSUE 0 (same-origin GET gets no session on a plain-HTTP prod page) — RECLASSIFIED (reflex: documented limitation; user-visible break is rxe 0.9.15), severity medium
```
cd $V/sessapp && REFLEX_TRUSTED_PROXY_HOPS=1 GRANIAN_WORKERS=1 REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=http://$IP:3900 \
  $SB/bin/srv_start.sh $SB2/envs/new $V/sessapp $V/logs/a2-prod-1w.log http://localhost:3900/ -- run --env prod --frontend-port 3900 --backend-port 3900
cd $V/drivers && $D -I d_rxe_like.py http://$IP:3900/ http://$IP:3900          # repeat with envs/prev and envs/ctrl-0.12.0a1 (fresh app copies)
# real grid: account stub on 8918, then
cd $V/entgrid && CI=true REFLEX_SECRET_KEY=$KEY REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8918 REFLEX_API_URL=http://$IP:3902 \
  $SB/bin/srv_start.sh $SB2/envs/new-ent $V/entgrid $V/logs/entgrid-a2-prod-http.log http://localhost:3902/ -- run --env prod --frontend-port 3902 --backend-port 3902
cd /tmp && $D -I $V/drivers/drive_entgrid_v.py http://$IP:3902 a2-prod-http-lan-verify2   # drive_entgrid.py with all_headers() capture
# repeat with envs/prev-ent (0.11.0 + rxe 0.9.15)
```
- a2 minimal: `GET 403 {"detail":"The session does not authorize this client token."}`, `POST 200 {"rows":2}`, GET `Origin: None`, POST
  `Origin: 'http://192.0.2.2:3900'`, jar = plain cookie only (`verify/rxelike-a2-prod-http-verify.txt`). 0.11.0: GET 200 / POST 200
  (`rxelike-prev-prod-http-verify.txt`). a1 control: GET 403 AND POST 403, jar empty (whole page had no session = FINDING-002)
  (`rxelike-a1-prod-http-verify.txt`).
- Real rxe 0.9.15 grid on a2: `/model` and `/ssrm` rows=0, both `403 GET /abstract-wrapper-data`; the patched driver shows the request DID carry the
  plain cookie (`req_cookie: true`), with `req_origin: null` and no `Sec-Fetch-Site` (`entgrid-a2-prod-http-lan-verify*.{txt,json}`,
  `entgrid-a2-prod-http-lan-verify2-model.png`). (The reporter's `req_cookie: false` came from Playwright `request.headers`, which never lists
  Cookie; the cookie is sent, it is only ignored.) 0.11.0 + rxe 0.9.15: 7/7 PASS, rows=20, 200 with `req_origin: null`
  (`entgrid-prev-prod-http-lan-verify-summary.txt`).
- Why reclassified: the a2 guide states the rule verbatim (`docs/api-routes/sessions.md` @v0.12.0a2 lines 140-146: the plain cookie is read
  "only on requests with an `http://` `Origin` header, such as the event WebSocket, uploads, and cross-origin or non-`GET` fetches" and "Serve
  production apps over HTTPS"). Reflex behaves as documented; what breaks is reflex-enterprise 0.9.15, whose data route is GET-only
  (`reflex_enterprise/components/ag_grid/wrapper.py:165`) and whose `fetch` helper (`reflex_enterprise/utils.py:168`) issues a default GET.
  Scope: prod (single origin) + plain HTTP + non-loopback host only; HTTPS, a localhost page, and dev (cross-origin, Origin sent) are not
  affected. Since a1 (worse there), regression vs 0.11.0. Not high: it is the non-recommended deployment the guide warns against, and the fix
  belongs in rxe (POST data route, or a request the browser sends with Origin) or a reflex guide example for custom GET routes.

### ISSUE 1 (api_url = LAN address, page opened at localhost) — NARROWED to dev mode, severity low
```
cd $V/ctrl/sessapp && REFLEX_API_URL=http://$IP:8900 $SB/bin/srv_start.sh $SB2/envs/ctrl-0.12.0a1 $V/ctrl/sessapp $V/logs/a1-dev.log http://localhost:3900/ -- run --frontend-port 3900 --backend-port 8900 --loglevel debug
cd $V/drivers && $D -I d_cookie_matrix.py http://localhost:3900/ http://$IP:8900 $V/out/hello.txt     # then envs/new, envs/prev
# prod variant: REFLEX_API_URL=http://$IP:3900 ... run --env prod --frontend-port 3900 --backend-port 3900 ; d_cookie_matrix.py http://localhost:3900/ http://$IP:3900 ...
```
- a2 dev: both Set-Cookie lines, blocked `InvalidPrefix` (__Host-) + `SchemefulSameSiteLax` (plain), jar [], after reload 0, `403 POST
  http://192.0.2.2:8900/_upload`, console only `Upload error: HTTP error! status: 403`; no server warning (`matrix-a2-dev-apiurl-lan-localhost-verify.txt`).
- a1 dev: identical loss + 403; startup warning `Session cookies use insecure SameSite=Lax on this development HTTP API URL. Use HTTPS for secure,
  cross-site session cookies.` (`a1-dev-startup-warning.txt`; generic, it never named the host mismatch either). 0.11.0 dev: count 3 kept, upload
  `hello.txt:13` (`matrix-prev-dev-...`).
- Prod is NOT this issue: on a2 the localhost page with a LAN api_url gets `WebSocket ... 403` and CORS-blocked fetches (origin checks), and 0.11.0
  prod does the same (`matrix-a2-prod-apiurl-lan-localhost-verify.txt`, `matrix-prev-prod-apiurl-lan-localhost-verify.txt`): pre-existing since 0.11.
- Inherent to cookie sessions (a cross-site plain-HTTP response cannot set a usable cookie); the actionable defect is only the missing diagnostic.
  Dev-only, workaround = open the page on the api_url host. Regression vs 0.11.0 yes, since a1.

### ISSUE 2 (forged Origin triggers/burns the plain-HTTP warning) — CONFIRMED, low
```
cd $V/tls && openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj "/CN=$IP" -addext "subjectAltName=IP:$IP,DNS:localhost"
setsid $D -I $V/drivers/tls_proxy.py 3901 3900 $V/tls/cert.pem $V/tls/key.pem &      # against the ISSUE 0 a2 server (TRUSTED_PROXY_HOPS=1, 1 worker)
P=$(curl -sk --noproxy '*' -D - -o /dev/null -X POST https://$IP:3901/_reflex/session -H 'Content-Type: application/json' -H 'Origin: http://attacker.invalid' -d '{}' | grep -i '^set-cookie: reflex_session_4327e90fea3a=' | sed 's/^[^=]*=\([^;]*\).*/\1/')
curl -sk --noproxy '*' -X POST https://$IP:3901/api/ctxinfo -H 'Origin: http://attacker.invalid' -H "Cookie: reflex_session_4327e90fea3a=$P"
```
- Via the HTTPS proxy (`X-Forwarded-Proto: https`, trusted): forged Origin -> both cookies issued, plain cookie read (`ctxinfo` returns the
  session), log: `Warning: Session cookies for the page at 'http://attacker.invalid' are not Secure, because the page is served over plain HTTP,
  ... This warning is logged once per worker.` (`verify/warning-spoof-verify.txt`). Genuine `Origin: https://$IP:3901` -> 1 Set-Cookie only.
- Flag burned: the ISSUE 0 Chromium run from the real plain-HTTP LAN page on the SAME worker afterwards logged nothing more (count stayed 1).
- Note: the reporter's `evidence/warning-spoof-a2*.txt` are EMPTY (0 bytes): the server log wraps the line between "are not" and "Secure", so
  `grep 'are not Secure'` matched nothing. Use `grep -A2 'are not $'` or `verify/warning-spoof-verify.txt`.
- Scope: not specific to the TLS proxy; any client can do it on any deployment because the decision is `origin.startswith("http://")`
  (`reflex/session_middleware.py:218`) without the request scheme / trusted X-Forwarded-Proto. No privilege gain (own session only); log content is
  `repr`-quoted and clipped to 200 chars, so no log-line injection.

### FIXED CLAIM FINDING-008 (#8141 / #8156) — FIX-INCOMPLETE (holds on standard CPython; bypassed on free-threaded CPython 3.14t)
```
cd /tmp && JAR=$V/out/f008-a1.jar bash $V/drivers/f008_curl.sh http://localhost:8900    # a1 ctrl dev, then a2 dev (f008_curl.sh: jar path via $JAR)
cd $V/drivers && $D d_bg_exec.py http://$IP:3900/                                         # a2 dev, Chromium bg handlers
cd $V/sessapp && REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=http://localhost:3900 $SB2/envs/{new,ctrl-0.12.0a1}/bin/python $V/drivers/worker_script.py http://localhost:3900
# bypass: same sessapp under $SB2/envs/py314t (reflex 0.12.0a2, CPython 3.14.6 free-threading, sys.flags.thread_inherit_context=1), prod, 1 worker:
cd $V/t314/sessapp && GRANIAN_WORKERS=1 REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=http://localhost:3900 $SB/bin/srv_start.sh $SB2/envs/py314t $V/t314/sessapp $V/logs/py314t-prod.log http://localhost:3900/ -- run --env prod --frontend-port 3900 --backend-port 3900
B=http://localhost:3900; mk(){ curl -s --noproxy '*' -X POST $B/_reflex/session -H 'Content-Type: application/json' -d '{}' -c $1 | sed 's/.*"client_token":"\([^"]*\)".*/\1/'; }
TA=$(mk jA); TB=$(mk jB)
curl -s --noproxy '*' -b jA "$B/api/variants?token=$TA&how=executor"   # first default-executor use, from session A's request
curl -s --noproxy '*'       "$B/api/variants?token=$TA&how=executor"   # no cookie
curl -s --noproxy '*' -b jB "$B/api/variants?token=$TA&how=executor"   # session B, A's token
# fresh server: first default-executor use is a lifespan asyncio.to_thread, then an unauthenticated executor request for B's token:
curl -s --noproxy '*' "$B/api/lifespan?token=$TA&how=to_thread"; curl -s --noproxy '*' "$B/api/variants?token=$TB&how=executor"
# control: same env with PYTHON_THREAD_INHERIT_CONTEXT=0 in the server environment
```
- Positive control a1 dev reproduces: webhook thread default, executor / thread / call_soon_threadsafe_from_thread `ok:true` without cookie;
  worker `none: OK` and `other: OK` (`f008-a1-dev-verify.txt`, `worker-8156-verify.txt`).
- a2 dev (CPython 3.12): all of those raise the new `No session authorizes this client token: ...`; SYSTEM / owner / lifespan direct,
  create_task, to_thread / pool pass=session|system / thread_ctxcopy and create_task WITH cookie still work; bg_exec ok, bg_exec_inner raises,
  bg_exec_inner_session ok (`f008-a2-dev-verify.txt`, `bg-a2-dev-verify.txt`). #8156 worker: none raises, system OK, owner OK, other raises.
  Same as the reporter.
- BYPASS on free-threaded 3.14t (`f008-py314t-prod-bypass*.txt`): a default-executor thread keeps the contextvars of whatever task started it
  (CPython 3.14 `thread_inherit_context`, on by default in free-threaded builds) and `loop.run_in_executor` reuses it without copying context.
  (1) after session A's request spawned the thread: executor with A's token and NO cookie -> `{"ok":true}`; with session B's cookie ->
  `{"ok":true}` (B writes A's state), while the direct request with B's cookie -> 403. (2) on a fresh server where a lifespan
  `asyncio.to_thread` ran first: an unauthenticated request whose executor code calls `app.modify_state` for ANY client token -> `{"ok":true}`
  (runs as SYSTEM), the direct request without cookie -> 403. Control, same env with `PYTHON_THREAD_INHERIT_CONTEXT=0`: every executor case
  raises (`f008-py314t-prod-control-inherit0.txt`). Plain threads started from a request inherit that request's session there (no-cookie
  thread still raises), and a thread started by a lifespan task inherits SYSTEM (`lifespan thread` ok on 3.14t, raises on 3.12).
  Root: SYSTEM is attached to the lifespan context (`reflex_base/event/processor/event_processor.py:430` `EventContext.set(system_root_context)`),
  and request sessions live in the same ContextVar (`reflex/session_middleware.py:250`); neither is cleared for executor/thread workers, so
  "code outside any request or event has no session" (#8141) only holds while threads start with an empty context. reflex declares
  `requires-python >=3.11` and the 3.14 classifier; dev mode does not start on 3.14t (granian `ConfigurationError: reload`), prod does. Not a
  regression vs a1 (a1 ran all such code as SYSTEM on every interpreter).

### Not covered
Redis / multi-worker for the 3.14t bypass (the mechanism is per-thread, not per state manager); WebKit/Firefox (not available).
- Added: GIL CPython 3.14.6 (`$SB2/envs/py3.14`, reflex 0.12.0a2) with `PYTHON_THREAD_INHERIT_CONTEXT=1` in the server env reproduces the bypass
  (lifespan to_thread first, then unauthenticated executor for B's token -> ok:true; executor for A's token with B's cookie -> ok:true; direct
  request -> 403) (`verify/f008-py314gil-inherit1.txt`). With the default flag (0) on GIL builds the fix holds.
