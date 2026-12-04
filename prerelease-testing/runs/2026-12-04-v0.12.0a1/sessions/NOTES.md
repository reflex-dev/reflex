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
  NOTE: `fastapi` is not installed with `reflex[db]==0.12.0a1`, so the app uses Starlette (`fastapi` import -> ModuleNotFoundError at app import; same as 0.11? not checked).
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
