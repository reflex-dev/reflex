# sessions cluster — reflex 0.12.0a1 (vs 0.11.0)

Agent notes, written incrementally. `SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`.
Work dir `$SB/apps/sessions/`; app copy + drivers in this directory (`sessapp/`, `drivers/`).
Ports: FE 3140-3159, BE 8140-8159, Redis 8159.

## Setup
- App `sessapp/` (counter `count`, `note` input, bg `tick`, `/other` page, Starlette `api_transformer` routes:
  `/api/poke?token=&mode=default|system` (catches + reports exception), `/api/poke_raw` (lets the framework handle it),
  `POST /api/webhook` (plain thread -> `run_coroutine_threadsafe` onto the main loop), `/api/result?key=`,
  `/api/guide_example?client_token=` (the guide's SYSTEM snippet verbatim), `/api/headers` (echo cookie header)).
  `rxconfig.py` reads `QA_MAX_AGE`/`QA_TTL`/`QA_REFRESH` into `session_token_max_age/_ttl/_refresh_interval`.
  `fastapi` is not installed with `reflex[db]` in either 0.11.0 or 0.12.0a1, so the app uses Starlette (not a regression).
- Drivers (driver venv `$SB/envs/driver`): `drivers/qa.py` (recorder/helpers), `drivers/d1_fresh_continuity.py`.
- Own venv `$SB/envs/sessions-sio` (python-socketio[asyncio_client], aiohttp, httpx) for the raw socket.io client / proxy.
- Start dev: `$SB/bin/srv_start.sh $SB/envs/new $SB/apps/sessions/sessapp $SB/apps/sessions/logs/new-dev.log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140 --loglevel debug`

## 1. Fresh profile, dev (0.12.0a1, no REFLEX_SECRET_KEY) — `d1_fresh_continuity.py http://localhost:3140/ out.json <log>`
- Cookie (1): `__Host-reflex_session_4327e90fea3a` (= `reflex_session_` + sha256(app_name)[:12]), Path=/, Max-Age=604800,
  HttpOnly, SameSite=None, Secure, Partitioned (Chromium partitionKey http://localhost). `document.cookie` is empty.
- localStorage: `reflex:ws://localhost:8140/_event:expires_at` = epoch-ms of the next *refresh* (now + 302400 s = refresh_in, not the
  cookie expiry despite the name), plus `theme`/`last_compiled_theme` (pre-existing, dev).
- sessionStorage: `reflex:ws://localhost:8140/_event:token` = client token `<32hex>.<32hex>`.
- POST `http://localhost:8140/_reflex/session` once per fresh context: request `Content-Type: application/json`,
  `Origin: http://localhost:3140`, `Reflex-Client-Token: <token>`, body `{"session_token": "<JWT use=exchange, exp=iat+60>"}`
  (the exchange credential delivered over the socket as `session_token`); response 200
  `{"token_type":"cookie","expires_in":604800,"refresh_in":302400.0,"client_token":"<same token>"}`, `Cache-Control: no-store`,
  ACAO `http://localhost:3140` + credentials.
- Token NOT in: socket URL (`ws://localhost:8140/_event/?EIO=4&transport=websocket`), any HTTP URL, raw HTML, DOM, server debug log.
  Token IS in websocket frames to its own tab (`new_token` frame, CONNECT auth, router data in the hydrate delta) — expected.
  (`ws://localhost:3140/?token=...` is vite's HMR socket token, unrelated.)
- Continuity (dev): reload keeps state+token; link nav / back / forward / direct full-load of `/other` keep state;
  new tab in the same profile -> new token, fresh state (count 0); `window.open` tab -> new token, fresh state;
  closing the tab and opening a new one -> fresh state; fresh context -> fresh state. bg task ticks 5/5. No console errors.

## 3. Token theft / isolation, dev enforce (default) — `d3_steal_browser.py` + `sio_steal.py`
Run: `cd drivers && $SB/envs/driver/bin/python d3_steal_browser.py http://localhost:3140/ ws://localhost:8140/_event out/d3.json`
then `NO_PROXY=localhost,127.0.0.1 $SB/envs/sessions-sio/bin/python sio_steal.py http://localhost:8140 out/d3.json`.
- Tab A: count 5, note `secretA-<ts>`.
- B1 (new context, no cookie, A's token preset in sessionStorage before boot): count 0, empty note, new token, no frame contains
  the secret; B1's inc does not touch A. PASS.
- B2 (context with its own valid cookie, A's token swapped in, reload): fresh state, NEW token (not even its own old one). PASS.
- B3 (A's cookie copied with Playwright `add_cookies` incl. partitionKey + A's token): got fresh state — test artifact, the
  Partitioned cookie copy is apparently not sent by Chromium; raw-client control below proves cookie+token is accepted.
- Raw python-socketio (own venv), all with the browser's captured CONNECT auth (hydrate_and_load boot event):
  1 `?token=A` in URL only, no auth, no cookie -> `new_token` (not A), `session_token` exchange credential emitted, 0 events, no leak.
  1b `?token=A` + auth without token -> new token, no leak. 2 auth token=A, no cookie -> new token, no leak.
  3 auth token=A + cookie of another session (from `POST /_reflex/session {}`) -> new token, no leak.
  4 CONTROL auth token=A + A's cookie -> no new token, delta with count 5 and the secret (cookie+token is the credential). PASS.

## 4. Server-side state access, dev enforce — `d4_api_modify_state.py http://localhost:3140/ http://localhost:8140`
- `/api/poke` (route, no cookie, default) -> raises `reflex_base.utils.exceptions.SessionAuthorizationError: The session does not authorize this client token.`
- `/api/poke_raw` (uncaught) -> HTTP 403 `{"detail":"The session does not authorize this client token."}` (SessionMiddleware handler). Good.
- `mode=system` (`session_token=SessionToken.SYSTEM`, `from reflex_base.session import SessionToken`) -> 200, tab shows the msg.
- Same route fetched by the page itself with `credentials: 'include'` (tab's own cookie) -> 200, default mode works.
- `/api/headers` from the page -> `cookie: null` (session cookie stripped before app code, as documented).
- Guide snippet verbatim (needs a `message` field on MyState) -> 200.
- SYSTEM with a made-up well-formed token -> 200 (creates state for an arbitrary token; documented "never use SYSTEM for a request-supplied token").
- **Webhook thread hop (`threading.Thread` + `asyncio.run_coroutine_threadsafe(coro, loop)`) WITHOUT SYSTEM -> 200, state modified.**
  The coroutine runs outside the request's contextvars, `app.set_contexts()` installs the event processor's root context whose
  session_token is `SessionToken.SYSTEM` (`reflex_base/event/processor/event_processor.py:365`), so enforcement silently does not
  apply. The guide's Upgrading section says a webhook calling `app.modify_state` raises `SessionAuthorizationError`. See ISSUE S-1.

## 3b. REFLEX_SESSION_TOKEN_MODE=warn / off (dev; same drivers; logs `$SB/apps/sessions/logs/new-dev-{warn,off}.log`)
- warn: raw socket.io with A's token and no cookie / another session's cookie -> gets A's state (secret leaked, count 5), as
  documented for the escape hatch. Browser B1 (A's tab closed first) -> A's state. Routes: default `modify_state` from a
  cookie-less route succeeds. Log: `DeprecationWarning: State access without an authorized session has been deprecated in
  version 0.12.0 ...` once per call site; the socket-path warning names `engineio/async_server.py:537` (not a useful call site),
  the route one names `sessapp/sessapp.py:80`.
- NOTE (first d3 run): with tab A still OPEN, B1 in warn mode got a new token — that is the pre-existing duplicate-tab check
  (token already linked to a live sid), not session enforcement. d3 now closes A's tab before B1 (enforce re-run below).
- off: no session cookie is issued at all, no `/_reflex/session` POST; B1 gets A's state; all routes succeed (= 0.11 behaviour).

## 5. Keys and restarts
- dev: `reflex run` resets the disk state manager at startup in BOTH 0.11.0 and 0.12.0a1 (`Resetting disk state manager.`), so a
  dev restart loses state even with the same REFLEX_SECRET_KEY (token kept, count 0). Not key related. Key survival therefore
  tested in prod + Redis.
- prod + Redis (`redis-server --port 8159`), GRANIAN_WORKERS=3, `drivers/restart_prod.sh` + `d5_restart.py` (one tab kept open,
  reload after each restart, ctrl files in `$SB/apps/sessions/out/keys-prod/`):
  r1 no key -> no key: reset (count 0, new token) — documented. Log: `Warning: Unrecognized session signing key. Backend
     instances may be using different REFLEX_SECRET_KEY values.` (wording blames multiple instances; cause is the restart).
  r2 generated -> KEY1: reset (expected). r3 KEY1 -> KEY1: SURVIVES (count kept, same token, cookie unchanged).
  r4 KEY1 -> `KEY2,KEY1`: SURVIVES. r5 -> `KEY2` only: reset (cookie still signed by KEY1; documented).
- Short key: `REFLEX_SECRET_KEY=<31 bytes>` or `KEY1,short` -> `reflex run` exits 1 with a full Python traceback ending in
  `ValueError: REFLEX_SECRET_KEY keys must each be at least 32 bytes` (evidence/shortkey.log). Message is right, presentation is
  a raw traceback (see ISSUE S-2, low).

## 6. Prod + Redis + GRANIAN_WORKERS=3 WITHOUT REFLEX_SECRET_KEY — `d6_flap.py http://localhost:3142/ 15 6`
- `reflex run` generates the key once and passes it to the workers (`REFLEX_GENERATED_SECRET_KEY` env), so all 3 workers
  (pids 10492/10494/10496 all answered events) accept each other's cookies: 15 inc+reload rounds, 0 state/token flaps;
  6 fresh contexts x 3 reloads each, 0 flaps. PASS. (Only a backend started outside `reflex run`, e.g. raw granian/uvicorn with
  workers, would get per-worker keys — documented in the guide; not tested.)
- D1 in prod: same storage as dev minus `last_compiled_theme`: LS `reflex:ws://localhost:3142/_event:expires_at`, `theme`;
  SS `reflex:ws://localhost:3142/_event:token`; cookie `__Host-reflex_session_4327e90fea3a` HttpOnly Secure SameSite=None
  Partitioned Max-Age=604800. Token not in any URL, raw prerendered HTML, DOM; prod logs no access lines at all.
  Continuity identical to dev. Only console error: `/favicon.ico` 404 (benign).

## 8. #8061 proxy that does not forward /_reflex/session — `drivers/proxy_nosession.py` + `d8_proxy.py`
Setup: prod+Redis, 1 worker, `REFLEX_SECRET_KEY` set, `REFLEX_API_URL=http://localhost:3144`, app on 3142; proxy (own venv
`$SB/envs/sessions-sio`): `python proxy_nosession.py 3144 http://localhost:3142 405` (answers 405 for `/_reflex/session`,
forwards everything else incl. websockets and the Host header). Driver: `python d8_proxy.py http://localhost:3144/ 20`.
- (Proxy gotcha, pre-existing in 0.11 too: if the proxy rewrites Host to the upstream, the socket origin check returns 403 on the
  websocket handshake. Forwarding Host fixes it.)
- No "Cannot connect to server" toast/banner; events work before and after reload. PASS for #8061.
- Console: `Session request failed: 405. The browser has no session cookie until the exchange succeeds; it is retried in the
  background. Check that requests to /_reflex/session reach the backend, for example through your reverse proxy.` exactly once per
  page load. Background retries continue (1 s, 2 s, 4 s, 8 s, 16 s, then 30 s cap): 5 POSTs in ~22 s, each also producing the
  browser's own `Failed to load resource: 405` console error (browser-generated, cannot be suppressed by JS).
- Reload -> fresh state + new token (documented: no cookie => every reload is fresh). 0.11.0 behind the same proxy would keep
  state on reload (token in sessionStorage), so this is the documented breaking change.
- Control `python proxy_nosession.py 3144 http://localhost:3142 pass`: cookie set, one POST 200, reload keeps count + token.

## 9. session_token_max_age tiny — prod+Redis, `QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=60`, `d9_maxage.py http://localhost:3142/ 105`
- Renewal is visible: a `POST /_reflex/session` (200) roughly every 10 s (refresh interval), cookie Max-Age follows ttl.
- At t~60 s (max age) the OPEN tab's state silently resets in place: count 4 -> 0, new client token, no console message,
  no UI notice. Events keep working afterwards (0 -> 1 -> 2 -> 3). Documented ("at the next renewal the tab gets a new
  session, a new client token, and fresh state"); worth knowing that it happens in an active tab with no notice
  (evidence/d9_end.png). After the rollover, POSTs appeared twice per refresh period at times (posts 8->10, 11->13 within 5 s).

## 10. Upgrade path — tab opened on 0.11.0 prod (3146, Redis db 1), server swapped to 0.12.0a1 without reload
`d10_upgrade.py http://localhost:3146/ <ctrl>` + manual swap (evidence/d10_upgrade_driver.out). App copy in `$SB/apps/sessions/upg`.
- During the outage the 0.11 JS retried the socket 8x (`?token=<uuid>` still in ITS socket URL, old JS), then connected to
  0.12: got a new token, count 3 -> 0 (documented "lose their state once"), no error loop, no "Cannot connect" after
  reconnect, events work (0 -> 1). Server log: `Warning: Frontend version 0.11.0 for session ... does not match the backend
  version 0.12.0a1.` No `/_reflex/session` POST from the old JS (it ignores the `session_token` event), so the old tab has no
  cookie: whatever it does between the swap and its reload is lost again at the reload.
- `d10b_legacy_token.py`: a tab with only the legacy `sessionStorage.token` (uuid) loading the 0.12 frontend -> new
  `reflex:ws://localhost:3146/_event:token`, cookie set, state persists across reload afterwards. The legacy `token` key is
  left behind in sessionStorage (cosmetic).

## 7. Cookie collisions — `d7_two_apps.py <url1> <url2>` (prod, 1 worker each, no Redis, no REFLEX_SECRET_KEY)
- Two DIFFERENT apps (`sessapp` on 3142, `sessapp2` on 3148 — `sessapp2/` = same source, app_name changed): two cookies
  `__Host-reflex_session_4327e90fea3a` and `__Host-reflex_session_009ba5cb9f73`; 3 alternating reload rounds keep 3 / 5. PASS.
- Two COPIES of the same app (`sessapp` on 3142 and `sessapp_copy/` on 3148, both app_name `sessapp`, each with its own
  generated key): ONE shared cookie name; every reload of either app gets a fresh token and count 0 (3 rounds: 0/0, 0/0, 0/0),
  each round re-POSTs `/_reflex/session` on both. Each server logs `Unrecognized session signing key. Backend instances may be
  using different REFLEX_SECRET_KEY values.` once; the browser console shows nothing. Baseline 0.11.0 (same two dirs, prev venv):
  3/5 kept in all rounds, no cookies. The guide does say "Apps on the same host must have different app_name values, because
  cookies are not scoped by port" — ISSUE S-3 (documented regression; common with worktrees / dev+prod of one app).
- `127.0.0.1` vs `localhost` (dev, default api_url): loading `http://127.0.0.1:3140/` rewrites the backend to
  `127.0.0.1:8140`, cookie domain 127.0.0.1 (Secure accepted on loopback), state survives reload, keys
  `reflex:ws://127.0.0.1:8140/_event:*`. PASS. (Cookies/state are separate per host name, as expected.)

## Baseline 0.11.0 dev D1 (`out/d1-prev-dev.json`)
- Tab behaviour identical to 0.12.0a1: reload/nav/back/forward/direct keep state; new tab, window.open tab, reopened tab and a
  fresh context all start fresh. So multi-tab semantics did not change.
- 0.11.0 writes SS `token` (uuid) and NO cookie; the token IS in the socket URL
  (`ws://localhost:8140/_event/?token=<uuid>&EIO=4...`) — #8089 removed it in 0.12 (verified absent above).

## HYD-01 / ENT-16 / DOC-14 re-verification
- HYD-01 (fixture `fixtures/hydration/src/f1combo` + `drivers/f1_check.py`, copied to `$SB/apps/sessions/hyd/`, new prod 3142,
  `RVH_VENV=new`): fresh profile -> NO client-storage default written (none of pl/wu/cs/cu/ws/wt `*_ls`, `wu_sync`, `*_ss`,
  `wu_ck`/`cu_ck`); boot delta root `is_hydrated` false then true. Written: LS `theme`, LS
  `reflex:ws://localhost:3142/_event:expires_at`, SS `reflex:ws://localhost:3142/_event:token`, HttpOnly cookie
  `__Host-reflex_session_37387612e1c8`. Still fixed; the new keys are the session machinery the changelog describes
  ("routing-token and freshness keys scoped to each backend URL"). The sessions guide does not name these storage keys (it only
  describes the HttpOnly cookie and the client token), so it neither matches nor contradicts them — doc gap (minor).
  Note the LS key is called `expires_at` but stores the next *refresh* time (now + refresh_in), not the cookie expiry.
- ENT-16 / DOC-14 (reflex part): client token not in any URL (socket URL included), not in raw prerendered HTML or DOM, not in
  the server debug log (0.11.0 also had none in the log), session cookie stripped from app-visible headers (`/api/headers` ->
  `cookie: null`). The token does appear in websocket frames to its own tab (router.session in the hydrate delta) as before.

## /_reflex/session endpoint probes (curl against a running 0.12 dev backend, here the cvstore app on 8142)
- `POST {}` JSON -> 200 + `Set-Cookie: __Host-reflex_session_<hash>=<jwt>; Path=/; Max-Age=604800; HttpOnly; SameSite=None; Secure; Partitioned`
  and `{"token_type":"cookie","expires_in":604800,"refresh_in":302400.0,"client_token":"..."}` (guide's non-browser recipe works).
- form body -> 403 `Use a JSON fetch request to establish a session.`; GET -> 405; `[1]` -> 400 `Expected a JSON object ...`;
  `session_token` with untrusted or missing Origin -> 403 `Session exchange requires a trusted Origin.`; garbage
  `session_token` from a trusted origin -> 401 `Invalid or expired session token.`; `Reflex-Client-Token` of a token the
  (new) session does not own -> 200 with a NEW client token. All sane.

## 3c. Enforce re-run with tab A CLOSED before the theft (unconfounded by the duplicate-tab check) — `out/d3-new-dev-enforce2.json`
- B1 (A's token, no cookie): fresh state, new token, no secret in any frame. B2 (own cookie + A's token): fresh, new token.
- Raw socket.io cases 1/1b/2/3: new token, no leak; control 4 (A's cookie + token): A's state. PASS.

## 11. Dev app opened through the LAN address (`http://192.0.2.2:3140/`, the "Network:" URL reflex prints) — `d11_lan.py`
Run: `NO_PROXY=localhost,127.0.0.1,192.0.2.2 $SB/envs/driver/bin/python d11_lan.py http://192.0.2.2:3140/` against a plain
`reflex run --frontend-port 3140 --backend-port 8140` (default api_url `http://localhost:8140`). The address is whatever
non-loopback IPv4 the host has (`hostname -I`).
- 0.12.0a1: the frontend rewrites the loopback API host to the page host, so `POST http://192.0.2.2:8140/_reflex/session` ->
  200 with `Set-Cookie: __Host-reflex_session_...; Path=/; Max-Age=604800; HttpOnly; SameSite=None; Secure; Partitioned`.
  Chromium rejects it (CDP `blockedCookies` reason `InvalidPrefix`: `__Host-`/Secure over plain HTTP on a non-loopback host).
  The cookie jar stays empty; events work; every reload -> count 0, new token. NOTHING is logged: no browser console line
  (the exchange "succeeded"), no server warning (the backend decides Secure from api_url=localhost).
- Same with `REFLEX_API_URL=http://192.0.2.2:8140` (the guide's advice "In development on another host, set api_url to the
  address that the browser uses"): non-prefixed `reflex_session_...; HttpOnly; SameSite=Lax` cookie, state kept on reload,
  server warns `Session cookies use insecure SameSite=Lax on this development HTTP API URL...`. Workaround works.
- 0.11.0 baseline (same URL, default api_url): state and token kept across reload (token in sessionStorage, no cookie).
  -> ISSUE S-4 (documented in the guide, but a silent regression for the common "open the dev app from my phone/LAN" flow; the
  same silent failure applies to prod over plain HTTP on a non-localhost host, which the guide also documents).

## Cleanup
All servers stopped by process group; Redis 8159 killed; `.web/` removed from all app dirs. Ports 3140-3148/8140-8159 free.

## ISSUES (repro from this directory alone)
Common prelude:
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/sessions
mkdir -p $SB/apps/sessions/repro && cp -r $DEST/apps/sessapp $DEST/apps/sessapp_copy $SB/apps/sessions/repro/
# (sessapp_copy is the same app; app_name "sessapp")
```

### S-1 (medium, new-feature) `app.modify_state` without `session_token` silently runs as SessionToken.SYSTEM once the request context is lost
```
$SB/bin/srv_start.sh $SB/envs/new $SB/apps/sessions/repro/sessapp $SB/apps/sessions/logs/s1.log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140
B=http://localhost:8140
T=$(curl -s --noproxy '*' -X POST $B/_reflex/session -H 'Content-Type: application/json' -d '{}' | sed 's/.*"client_token":"\([^"]*\)".*/\1/')
curl -s --noproxy '*' "$B/api/poke_raw?token=$T"          # 403 {"detail":"The session does not authorize this client token."}
curl -s --noproxy '*' -X POST "$B/api/webhook?token=$T"; sleep 2
curl -s --noproxy '*' "$B/api/result?key=${T:0:8}-default"  # {"ok":true,"count":0}  <- state modified, no SYSTEM passed
$SB/bin/srv_stop.sh <PGID printed above>
```
`/api/webhook` (sessapp.py) starts a `threading.Thread` that runs `asyncio.run_coroutine_threadsafe(_poke(...), loop)`; `_poke` calls
`app.modify_state(rx.BaseStateToken(ident=token, cls=S))` with no `session_token`, exactly like `/api/poke_raw`. In the
thread-scheduled coroutine there is no EventContext, `App.set_contexts()` installs the event processor's root context whose
`session_token` is `SessionToken.SYSTEM` (`reflex_base/event/processor/event_processor.py:365`), so enforcement is skipped.
Browser-verified the same with a real tab token (`drivers/d4_api_modify_state.py`): "webhook thread default: HTTP 200 ok" and the
tab shows `webhook-default`. The guide (Upgrading) says a webhook that calls `app.modify_state` raises
`SessionAuthorizationError` and "Never use SYSTEM for a client token that a request supplies" — here SYSTEM is applied
implicitly to a request-supplied token. Any code path that drops the contextvars (threads, `loop.call_soon_threadsafe`, executors,
tasks created from lifespan tasks) fails open.

### S-2 (low, new-feature) Short REFLEX_SECRET_KEY stops `reflex run` with a raw Python traceback
```
cd $SB/apps/sessions/repro/sessapp && REFLEX_TELEMETRY_ENABLED=false REFLEX_SECRET_KEY=short-key-31-bytes-xxxxxxxxxxxx \
  $SB/envs/new/bin/reflex run --env prod --frontend-port 3142 --backend-port 3142; echo exit=$?
```
-> exit 1 after a 25-line traceback through `reflex/reflex.py:713 _run -> ensure_secret_key` ending in
`ValueError: REFLEX_SECRET_KEY keys must each be at least 32 bytes` (evidence/shortkey.log). The changelog promises "A configured
key shorter than 32 bytes stops the run at startup" — it does; the presentation should be a console error, not a traceback.
Same for `KEY1,short`.

### S-3 (medium, regression yes — documented) Two copies of the same app on different ports of one host wipe each other's state
```
cd $SB/apps/sessions/repro/sessapp      && REFLEX_API_URL=http://localhost:3142 GRANIAN_WORKERS=1 $SB/bin/srv_start.sh $SB/envs/new $PWD $SB/apps/sessions/logs/s3a.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142
cd $SB/apps/sessions/repro/sessapp_copy && REFLEX_API_URL=http://localhost:3148 GRANIAN_WORKERS=1 $SB/bin/srv_start.sh $SB/envs/new $PWD $SB/apps/sessions/logs/s3b.log http://localhost:3148/ -- run --env prod --frontend-port 3148 --backend-port 3148
cd $DEST/drivers && $SB/envs/driver/bin/python d7_two_apps.py http://localhost:3142/ http://localhost:3148/
```
0.12.0a1: `round 0/1/2: app1 count=0 (want 3)  app2 count=0 (want 5)`; one cookie `__Host-reflex_session_4327e90fea3a` shared by
both (cookies ignore ports); each server logs `Unrecognized session signing key ...` once; browser console silent. Same with
`$SB/envs/prev` (0.11.0): 3/5 kept every round. With different app_name (`$DEST/apps/sessapp2`) 0.12 is fine. The guide states
"Apps on the same host must have different app_name values"; hits anyone running two worktrees/branches, or dev + prod, of one
app on localhost. Sharing one REFLEX_SECRET_KEY between the copies is the (undocumented) workaround: the cookie is then valid
on both (not run).

### S-4 (medium, regression yes — documented) Dev app opened via the LAN address silently loses state on every reload
```
cd $SB/apps/sessions/repro/sessapp && $SB/bin/srv_start.sh $SB/envs/new $PWD $SB/apps/sessions/logs/s4.log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140
IP=$(hostname -I | awk '{print $1}')     # here 192.0.2.2
cd $DEST/drivers && NO_PROXY=localhost,127.0.0.1,$IP no_proxy=localhost,127.0.0.1,$IP $SB/envs/driver/bin/python d11_lan.py http://$IP:3140/
```
0.12.0a1: `after reload: 0 token same: False`; `POST http://$IP:8140/_reflex/session 200` with `__Host-...; SameSite=None; Secure;
Partitioned`; CDP `blockedCookies` `InvalidPrefix`; `cookies: []`; console empty; no server warning. 0.11.0 (`$SB/envs/prev`,
same app): `after reload: 2 token same: True`. Workaround (guide): `REFLEX_API_URL=http://$IP:8140` -> SameSite=Lax cookie, state
kept. Problem: the failure is silent (the #8061 console hint only fires for non-2xx exchanges), and `reflex run` itself advertises
the `Network: http://<ip>:3140/` URL.

## Anomalies (no issue filed)
- warn mode: the socket-path deprecation warning names `engineio/async_server.py:537` as the call site (not actionable).
- `Unrecognized session signing key. Backend instances may be using different REFLEX_SECRET_KEY values.` is logged after any
  restart without a key (single instance) and in the same-app-name collision; wording only suggests the multi-instance cause.
- LS key `reflex:<backend>:expires_at` stores the next refresh time (now + refresh_in), not the cookie expiry.
- max-age rollover resets an active tab's state in place with no notice (documented); after the rollover the renewal POST
  sometimes fired twice per refresh period.
- Upgrade: old 0.11 tab gets no cookie after the swap (old JS ignores `session_token`), so anything done in it before the reload
  is lost at the reload; legacy `sessionStorage.token` key is left behind by the 0.12 frontend.
- Proxy rewriting Host -> socket handshake 403 (pre-existing origin check, 0.11 too).

## VERIFICATION (independent)
Independent verifier, 2026-12-04 ~23:10-23:25Z. Own work dir `$SB/apps/verify_sessions/` (fresh copies of `apps/sessapp`,
`apps/sessapp_copy`; `prev/` copies for 0.11.0, none of the reporter's processes or `.web` dirs reused). Ports FE 3900-3910 /
BE 8900-8908 only. Every server started with `$SB/bin/srv_start.sh` and stopped with `$SB/bin/srv_stop.sh <pgid>`; all ports
free at the end; `.web/` deleted. Evidence in `verify/` (this directory). `verify/sessapp_verifier.py` = `apps/sessapp` plus a
venv guard, `/api/variants?how=` (other ways of leaving the request) and an `rx.upload` widget (S-4 upload check).
`W=$SB/apps/verify_sessions`.

### S-1 — NARROWED (genuine, smaller scope, severity low; new-feature)
```
$SB/bin/srv_start.sh $SB/envs/new $W/sessapp $W/logs/s1-dev.log http://localhost:3900/ -- run --frontend-port 3900 --backend-port 8900
B=http://localhost:8900; T=$(curl -s --noproxy '*' -X POST $B/_reflex/session -H 'Content-Type: application/json' -d '{}' | sed 's/.*"client_token":"\([^"]*\)".*/\1/')
curl -s --noproxy '*' "$B/api/poke_raw?token=$T"                      # 403 {"detail":"The session does not authorize this client token."}
curl -s --noproxy '*' -X POST "$B/api/webhook?token=$T"; sleep 2
curl -s --noproxy '*' "$B/api/result?key=${T:0:8}-default"             # {"ok":true,"count":0}
for how in create_task to_thread thread_ctxcopy executor thread call_soon_threadsafe_from_thread; do curl -s --noproxy '*' "$B/api/variants?token=$T&how=$how"; done
```
Reproduced exactly (`verify/s1-curl.txt`). Scope is narrower than "once the request context is lost": `asyncio.create_task`,
`asyncio.to_thread` and a thread that runs under `contextvars.copy_context()` all keep the request's session and raise
`SessionAuthorizationError`. Only code that runs in a FRESH contextvars scope runs as SYSTEM: a plain `threading.Thread`,
`loop.run_in_executor`, or `loop.call_soon_threadsafe` called from another thread, each scheduling `app.modify_state` onto the
loop. Cause confirmed: `App.modify_state` -> `set_contexts()` -> `_set_contexts_internal` (reflex/app.py:1218-1242) installs
`EventProcessor._root_context`, built with `session_token=SessionToken.SYSTEM`
(packages/reflex-base/src/reflex_base/event/processor/event_processor.py:365). The fork at app.py:2452 then inherits SYSTEM.
The guide says only "Lifespan tasks run with SessionToken.SYSTEM". Its Upgrading bullet says a webhook/broadcast calling
`app.modify_state` raises, and session.py:247 says trusted work "may explicitly use SessionToken.SYSTEM". So the implicit SYSTEM
fallback for context-less code is undocumented and fails open. Baseline 0.11.0 (`$SB/envs/prev`, same app):
`/_reflex/session` 404, and poke_raw/webhook/create_task/thread/executor all succeed (no enforcement), so this is no
regression in safety. Severity is low, not medium. To exploit it, an attacker needs a victim's client token, which is no longer in
any URL (#8089). The app also needs an endpoint that takes a token from the request and moves the work to a context-less
thread. A webhook from a trusted sender that runs on a thread does what 0.11 did. Maintainers must decide which fix they want.
Either document that code running outside any request or event (lifespan tasks, plain threads, executors) runs as SYSTEM, or
give context-less callers an anonymous root session and set SYSTEM only in lifespan tasks. The guide's Upgrading bullet is wrong
for thread hops in either case.

### S-2 — CONFIRMED (low, new-feature)
```
cd $W/sessapp_copy && REFLEX_TELEMETRY_ENABLED=false REFLEX_SECRET_KEY=short-key-31-bytes-xxxxxxxxxxxx timeout -k 5 180 setsid \
  $SB/envs/new/bin/reflex run --env prod --frontend-port 3910 --backend-port 3910; echo exit=$?
```
Exit 1 after a 26-line Python traceback (click -> reflex/reflex.py:911 run -> :713 `_run` -> reflex_base/session.py:109
`ensure_secret_key` -> `ValueError: REFLEX_SECRET_KEY keys must each be at least 32 bytes`), `verify/s2-short.log`. The key is
31 bytes (`printf ... | wc -c`). The same `_run` reports its other config errors (e.g. prod with different ports, reflex.py ~700)
with a console error and `SystemExit(1)`, so the traceback breaks the CLI's own convention. Cosmetic: the run does stop, with the
right message. 0.11.0 has no REFLEX_SECRET_KEY.

### S-3 — NARROWED (genuine, needs differing signing keys; severity low; regression yes, documented)
```
# prod, different (generated) keys
(cd $W/sessapp_orig && REFLEX_API_URL=http://localhost:3902 GRANIAN_WORKERS=1 $SB/bin/srv_start.sh $SB/envs/new $W/sessapp_orig $W/logs/s3a-new.log http://localhost:3902/ -- run --env prod --frontend-port 3902 --backend-port 3902 &)
(cd $W/sessapp_copy && REFLEX_API_URL=http://localhost:3904 GRANIAN_WORKERS=1 $SB/bin/srv_start.sh $SB/envs/new $W/sessapp_copy $W/logs/s3b-new.log http://localhost:3904/ -- run --env prod --frontend-port 3904 --backend-port 3904 &)
cd $W/drivers && $SB/envs/driver/bin/python d7_two_apps.py http://localhost:3902/ http://localhost:3904/
# then the same two starts with REFLEX_SECRET_KEY=qa-<64 hex> (one shared key); then both with $SB/envs/prev (copies in $W/prev/);
# then dev: FE 3906/BE 8906 and FE 3908/BE 8908, no key
```
- 0.12.0a1 prod, generated keys: rounds 0/1/2 `app1 count=0 (want 3)  app2 count=0 (want 5)`, one cookie
  `__Host-reflex_session_4327e90fea3a`, 8 session POSTs. Each server logs `Unrecognized session signing key ...` once. The only
  console errors are two 404s (favicon). Reproduced (`verify/s3-new-prod.txt`).
- 0.12.0a1 dev, two copies, no key: same result (`verify/s3-new-dev.txt`). So dev is affected too.
- 0.12.0a1 prod, ONE shared `REFLEX_SECRET_KEY` on both copies: 3/5 kept in every round, one POST per app
  (`verify/s3-new-prod-sharedkey.txt`). The collision only breaks state when the copies sign with different keys. That is the
  default without REFLEX_SECRET_KEY: each `reflex run` generates its own key.
- 0.11.0 prod: 3/5 kept every round, no cookies (`verify/s3-prev-prod.txt`). Regression confirmed.
The guide (Origins, cookies, and embedding) states "Apps on the same host must have different app_name values, because cookies
are not scoped by port". So the behavior is documented. What can be fixed is the silence (no console hint) and the cookie name,
which depends only on app_name (reflex_base/session.py:295). It could also mix in the api_url origin. This only affects local
development or ad-hoc deployments without a shared key, so severity is low.

### S-4 — CONFIRMED, and broader than reported (medium; regression yes, documented)
```
$SB/bin/srv_start.sh $SB/envs/new $W/sessapp $W/logs/s1-dev.log http://localhost:3900/ -- run --frontend-port 3900 --backend-port 8900
IP=$(hostname -I | awk '{print $1}')   # 192.0.2.2
cd $W/drivers && NO_PROXY=localhost,127.0.0.1,$IP no_proxy=localhost,127.0.0.1,$IP $SB/envs/driver/bin/python d11_lan.py http://$IP:3900/
NO_PROXY=... $SB/envs/driver/bin/python v_lan_upload.py http://$IP:3900/ $W/out/up.txt $W/out/s4_lan_upload_new.png   # upload widget build
# repeated with REFLEX_API_URL=http://$IP:8900 (workaround) and with $SB/envs/prev (0.11.0)
```
- 0.12.0a1 default api_url: `after reload: 0 token same: False`, POST `http://192.0.2.2:8900/_reflex/session` 200 with
  `__Host-...; SameSite=None; Secure; Partitioned`, CDP `InvalidPrefix`, `cookies: []`. The console shows only the
  "Disconnect websocket" log, and the server prints no warning (`verify/s4-new-dev-default.txt`).
- NEW: every upload from that tab fails: `POST http://192.0.2.2:8900/_upload 403`, toast "Upload failed. The server rejected
  the upload (403): The session does not authorize this client token." (`verify/s4_lan_upload_new.png`,
  `verify/s4-new-dev-lan-upload.txt`). The same build on `http://localhost:3900/` uploads fine (200, `up.txt:13`).
- Workaround `REFLEX_API_URL=http://192.0.2.2:8900`: `reflex_session_...; HttpOnly; SameSite=Lax`, state kept across reload, upload
  200; server warns `Session cookies use insecure SameSite=Lax ...` (`verify/s4-new-dev-apiurl*.txt`).
- 0.11.0: `after reload: 2 token same: True`, upload 200 (`verify/s4-prev-dev-*.txt`).
Correction: `reflex run` prints the vite `Network: http://<ip>:<port>/` line only at `--loglevel debug` (as `Debug:`), not by
default. The dev frontend still binds every interface. Root cause: the frontend replaces a loopback api_url host with the page
host (packages/reflex-frontend/src/utils/state.js:78 `SAME_DOMAIN_HOSTNAMES`, :214 `getBackendURL`). `_trusted_origin`
deliberately trusts that same-host dev page (reflex/session_middleware.py:235-262), but `_secure_cookie(api_url)`
(session_middleware.py:68, used at :136) decides Secure/`__Host-` once, from the configured api_url, so the exchange returns 200
with a cookie the browser must reject on `http://<LAN IP>`. The guide documents the workaround. In dev, the backend could choose
the cookie attributes per request host. The frontend could warn when `!window.isSecureContext` and the cookie exchange succeeds.
