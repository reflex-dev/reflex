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
