# proxies_a3 — FINDING-021 and the deployment-shape sweep through real nginx 1.24 / Caddy 2.6.2 (reflex 0.12.0a3 gate)

Written incrementally. Versions: a3 = `$SB/envs/new` (reflex 0.12.0a3), a2 = `$SB/envs/ctrl-0.12.0a2` (positive control),
0.11.0 = `$SB/envs/prev`. Chromium only (`/opt/pw-browsers/chromium`).

## Setup (rerun from this directory alone)
```
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/proxies_a3
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a3/proxies_a3
mkdir -p $W/{src,certs,static,logs,out,drivers,nginx/logs,nginx/tmp,caddy/data,run}; cp -r $DEST/app/* $W/src/; cp $DEST/drivers/* $W/drivers/
echo hello > $W/hello.txt
(cd $W/certs && openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj /CN=qa \
  -addext "subjectAltName=IP:127.0.0.40,DNS:localhost,DNS:app.qa.test,DNS:api.qa.test,DNS:app.other.test")
for v in a3 a2 011; do for d in exp be sp; do mkdir -p $W/${d}_$v && cp -r $W/src/* $W/${d}_$v/; done; done   # exp = export dirs, be = backend-only, sp = single-port
$W/drivers/export_all.sh          # static exports per variant/version into $W/static/<variant>_<ver> (see the script header)
cd $SB && uv --no-config venv $SB/envs/proxies_a3-aio --python 3.12 && uv --no-config pip install --python $SB/envs/proxies_a3-aio/bin/python --only-binary :all: aiohttp
redis-server --port 8639 --bind 127.0.0.1 --save '' --appendonly no &
cp $DEST/nginx/*.conf $W/nginx/; cp $DEST/caddy/*.Caddyfile $W/caddy/; cp $DEST/run/*.sh $W/run/   # configs + backend env scripts (absolute $W paths)
# nginx confs that serve an export read it via a symlink: ln -sfn $W/static/<variant>_<ver> $W/nginx/root_<conf>  (split, bp, st_3630, st_3630_hostonly)
source $W/drivers/lib.sh          # KEY, VENV map, be_def/be_up/be_stop/be_restart, rp_up/rp_down, ngx_up/ngx_down, caddy_up/caddy_down, hand_run, $DRV
```
- App `app/` = `deploy_gaps_a2/dgapp` (app_name `sessapp`: counter `#count`, bg `tick` (5 ticks), `rx.upload` `#up1`/`#send`,
  `/other`, Starlette `api_transformer` route `/api/ctxinfo` that echoes the session the backend sees). Only the venv guard changed
  (`assert "/qa/envs/" in rx.__file__`).
- Driver `drivers/d_shape.py <page> hello.txt [--api BASE] [--restart CMD] [--hosts RULES]` (Playwright, `--ignore-certificate-errors
  --no-proxy-server`): count 3 after 3 clicks, Set-Cookie of `/_reflex/session` (CDP), jar, `/api/ctxinfo` GET+POST from the page,
  upload, bg event (ticks 5), reload / nav `/other` / back (expect 3), fresh tab (expect 0 then 1), then with `--restart` the backend
  is restarted (`be_restart`) and the page must reconnect with count 3, inc to 4, reload 4. Prints every >=400 response, failed
  request, websocket URL, console message (React Router / vite / DevTools noise dropped).
- Backends: `be_def` writes `$W/run/<name>.sh` (srv_start.sh in its own process group). All backends: `REFLEX_SECRET_KEY=qa-c*64`,
  `GRANIAN_WORKERS=1`, Redis `redis://127.0.0.1:8639/<1 a3|2 a2|3 0.11>` (`reflex run` wipes `.states` on every start, both 0.11.0 and
  a3, so a restart check needs Redis — not a finding), NO `api_url`/`deploy_url` unless a row says so.
- Ports: proxies on 127.0.0.40:443/80 and 127.0.0.40:3600-3639; backends 127.0.0.1:8600-8638; Redis 8639.
- Known-benign in every console below: one `Failed to load resource: 404` (= /favicon.ico) and `[log] Disconnect websocket on page
  navigation/pagehide`. With the hand-written proxy, a backend restart shows `WebSocket ... Unexpected response code: 500` until the
  backend is back: that is rr_proxy.py answering an unhandled upstream connect error with 500 (real proxies give 502), not reflex.

## A. Gate 1 — FINDING-021 (page https, TLS-terminating proxy keeps Host, backend prod, NO api_url/deploy_url)

### A-i. Hand-written TLS proxy (`drivers/rr_proxy.py --tls`, keeps Host, adds X-Forwarded-For/-Proto unless `--no-xfp`)
Original repro shape (orchestrator/NOTES.md): static export built with the page's own origin as api_url (`static/orig_<ver>`,
`REFLEX_API_URL=https://127.0.0.40:3600`), backend `reflex run --env prod --backend-only --backend-port 8600` without api_url/deploy_url.
Plus the true default shape: proxy on 127.0.0.40:443 serving the export built with the DEFAULT api_url (`static/def_<ver>`), so the
page's own loopback-rewrite gives `wss://127.0.0.40/_event`.
```
source $W/drivers/lib.sh
hand_run Ai_orig_a2_h0 a2 orig_a2 3600 0          # positive control first
RESTART=1 hand_run Ai_orig_a3_h0 a3 orig_a3 3600 0
hand_run Ai_orig_a3_h1 a3 orig_a3 3600 1; hand_run Ai_orig_a3_h0_noxfp a3 orig_a3 3600 0 --no-xfp; hand_run Ai_orig_a3_h1_noxfp a3 orig_a3 3600 1 --no-xfp
hand_run Ai_orig_a2_h1 a2 orig_a2 3600 1; RESTART=1 hand_run Ai_orig_011_h0 011 orig_011 3600 0
hand_run Ai443_def_a2_h0 a2 def_a2 443 0; RESTART=1 hand_run Ai443_def_a3_h0 a3 def_a3 443 0; hand_run Ai443_def_011_h0 011 def_011 443 0
```
| run (`out/<name>.txt`) | session POST | cookie jar | count after reload / nav / back | upload | other |
|---|---|---|---|---|---|
| Ai_orig_a2_h0, Ai_orig_a2_h1 (**a2 control**) | 403, 403, tab2 403 | empty | 0 / 0 / 0 | `403 POST /_upload`, console `Upload error: HTTP error! status: 403` | console `Session request failed: 403. The backend does not trust the origin https://127.0.0.40:3600; add it to deploy_url or cors_allowed_origins ...`; API route sees `session: null`; **reproduces** |
| Ai_orig_a3_h0 (+restart) | one 200 | `__Host-reflex_session_4327e90fea3a` Secure, SameSite=None, Partitioned (partitionKey https://127.0.0.40) | 3 / 3 / 3 | 200 `hello.txt:6` | API route GET+POST sees the session; bg ticks 5 (kept after reload); restart: reconnect in 4 s, count 3, same token, inc 4, reload 4; console clean |
| Ai_orig_a3_h1, Ai_orig_a3_h0_noxfp, Ai_orig_a3_h1_noxfp | one 200 | same `__Host-` cookie | 3 / 3 / 3 | 200 | clean |
| Ai_orig_011_h0 (0.11.0, +restart) | — (no exchange) | empty | 3 / 3 / 3 | 200 | restart keeps 3 -> 4 |
| Ai443_def_a2_h0 (**a2 control**, default api_url on :443) | 403 x3 | empty | 0 / 0 / 0 | 403 | reproduces |
| Ai443_def_a3_h0 (+restart) | one 200 | `__Host-` cookie | 3 / 3 / 3 | 200 | socket `wss://127.0.0.40/_event/`; restart keeps state; clean |
| Ai443_def_011_h0 | — | empty | 3 / 3 / 3 | 200 | clean |
No a3 backend logged `Refused a browser session` in any of these (nothing was refused).

### A-ii. Real Caddy 2.6.2, `docker-example/production-compose/Caddyfile` at v0.12.0a3 (forwards `/_reflex/*`)
`caddy/compose_<ver>.Caddyfile` = the a3 file verbatim plus the global block from AGENT_BRIEF, `app:8000` -> `127.0.0.1:8600`,
`root * /srv` -> `$W/static/def_<ver>` (export with the DEFAULT api_url, as the compose Dockerfile builds it). `DOMAIN=127.0.0.40`
(Caddy issues an internal-CA cert for the IP). Caddy adds `X-Forwarded-Proto: https` itself.
```
px_run Aii_caddy_compose_a2_h0 be_a2_h0 caddy compose_a2 https://127.0.0.40/            # control
RESTART=1 px_run Aii_caddy_compose_a3_h0 be_a3_h0 caddy compose_a3 https://127.0.0.40/
px_run Aii_caddy_compose_a3_h1 be_a3_h1 caddy compose_a3 https://127.0.0.40/
RESTART=1 px_run Aii_caddy_compose_011_h0 be_011_h0 caddy compose_011 https://127.0.0.40/
```
| run | result |
|---|---|
| a2 control | `403 POST /_reflex/session` x3, `403 POST /_upload`, jar empty, count 0 after reload/nav/back — **reproduces** |
| a3 hops 0 (+restart) | `__Host-` cookie, one session POST 200, 3/3/3, upload 200, bg 5, restart: Caddy answers 502 while the backend is down, reconnect, count 3, same token, 4 after reload; console clean otherwise |
| a3 hops 1 | same, 3/3/3, upload 200 |
| 0.11.0 (+restart) | 3/3/3, upload 200, restart keeps state |
- The app's own API route `/api/ctxinfo` is not in `@backend_routes`, so Caddy's `try_files ... /404.html` answers it with the
  404 page and **status 200** (README: "add them to the @backend_routes matcher"). Same on every version; a soft-404 in the recipe,
  not reflex.

### A-iii. Real nginx 1.24, single port, exactly the headers self-hosting.md (v0.12.0a3) asks for
self-hosting.md has no complete nginx example; it asks to pass `Upgrade` (links nginx's websocket page) and the original Host
(`proxy_set_header Host $http_host;`). `nginx/sp_min.conf`: `listen 127.0.0.40:443 ssl`, `proxy_pass http://127.0.0.1:8610`,
`proxy_http_version 1.1`, `Upgrade $http_upgrade`, `Connection "upgrade"`, `Host $http_host` — and NO X-Forwarded-Proto/-For.
Backend `reflex run --env prod --single-port --frontend-port 8610 --backend-port 8610` (no api_url: the build bakes a localhost URL,
the https page rewrites it to `wss://127.0.0.40/_event`).
```
px_run Aiii_nginx_sp_min_a2_h0 sp_a2_h0 nginx sp_min https://127.0.0.40/                # control
RESTART=1 px_run Aiii_nginx_sp_min_a3_h0 sp_a3_h0 nginx sp_min https://127.0.0.40/
px_run Aiii_nginx_sp_min_a3_h1 sp_a3_h1 nginx sp_min https://127.0.0.40/
RESTART=1 px_run Aiii_nginx_sp_min_011_h0 sp_011_h0 nginx sp_min https://127.0.0.40/
```
| run | result |
|---|---|
| a2 control | 403 session x3, 403 upload, state lost on reload/nav/back — **reproduces** |
| a3 hops 0 | `__Host-` cookie, 3/3/3, upload 200, API route sees the session, bg 5 — FIXED. Restart: see anomaly below |
| a3 hops 1 | 3/3/3, upload 200 |
| 0.11.0 (+restart) | 3/3/3, upload 200, restart keeps state |
So the a3 exchange trusts the https page with no X-Forwarded-Proto at all (the shape #8165 targets).

### A-iii anomaly: one backend restart gave the tab a new client token (= FINDING-024 (b), unchanged)
First `RESTART=1 px_run Aiii_nginx_sp_min_a3_h0 ...`: after the restart the tab reconnected with a NEW sessionStorage token
(`f4b03fa1...` -> `e4bd4c5c...`), count 0, inc 1, reload 1; the old state was still in Redis db 1. The stopped backend's log
(`sp_a3_h0.1.log`, kept as `evidence/sp_a3_h0.1-shutdown-panic.txt`) ends with granian 2.8.10's
`thread 'tokio-rt-worker' panicked at .../pyo3-0.30.1/src/internal/state.rs:364:9: Cannot drop pointer into Python heap without the
thread being attached.` at SIGTERM, i.e. the worker skipped its cleanup, its socket record stayed in Redis, and
`RedisTokenManager.link_token_to_sid` treated the reconnect as a duplicate tab. That is exactly FINDING-024 (b) (pre-existing,
0.11.0 has it). Not reproduced in 9 further restarts of the same shape (`out/Aiii_nginx_sp_min_a3_h0_rerun.txt`, `out/Aiii_rep{1,2,3}.txt`,
and `drivers/d_restart_loop.py` 6/6 rounds same token + count: `out/loop_sp_a3_dbg.txt`), no further panic.
```
LOOP="$SB/envs/driver/bin/python -I $W/drivers/d_restart_loop.py"
be_up sp_a3_dbg && ngx_up sp_min && $LOOP https://127.0.0.40/ 6 --restart "bash -c 'source $W/drivers/lib.sh; be_restart sp_a3_dbg'"; ngx_down sp_min; be_stop sp_a3_dbg
```

## B. Gate 3 — deployment-shape sweep through real nginx / Caddy (every shape also on 0.11.0)
Every row: count 3 -> reload / nav / back, upload, bg event (5 ticks, kept after reload), API route `/api/ctxinfo` from the page,
fresh tab, console, backend log; rows marked (+restart) also restart the backend and require reconnect + same token + state.

### B1. Single port
- nginx single-port, self-hosting.md minimal headers: A-iii above (a3 3/3/3, upload 200, restart OK; 0.11.0 same).
- nginx single-port with the common `X-Forwarded-Proto $scheme` + `X-Forwarded-For` (`nginx/sp_xfp.conf`), hops 1:
  a3 `__Host-` cookie, 3/3/3, upload 200, clean (`out/B1_nginx_sp_xfp_a3_h1.txt`); 0.11.0 3/3/3, upload 200.
- **docker-example/production Caddyfile verbatim** (`caddy/prod_<ver>.Caddyfile`: global block, `localhost:8000` -> `127.0.0.1:8600`,
  `root * /srv` -> the export built as its Dockerfile does, `REFLEX_API_URL=http://localhost:$PORT`, `static/prod_<ver>`; `PORT=3620`),
  backend-only with Redis as the image runs it:
  ```
  PORT=3620 px_run B1_caddy_prod_direct_a3_h0 be_a3_h0 caddy prod_a3 http://127.0.0.40:3620/       # direct plain-HTTP access
  edge() { PORT=3620 DOMAIN=x caddy_up prod_$3 >/dev/null; px_run $1 $2 nginx edge3620 https://127.0.0.40/; caddy_down prod_$3 >/dev/null; }
  edge B1_caddy_prod_edge_a2_h0 be_a2_h0 a2; RESTART=1 edge B1_caddy_prod_edge_a3_h0 be_a3_h0 a3; edge B1_caddy_prod_edge_a3_h1 be_a3_h1 a3
  edge B1_caddy_prod_edge_011_h0 be_011_h0 011; edge B1_caddy_prod_edge_011_h1 be_011_h1 011
  ```
  `nginx/edge3620.conf` stands in for the TLS edge of Render/Heroku (443 -> Caddy :3620, Host kept, X-Forwarded-Proto https; Caddy
  then overwrites X-Forwarded-Proto with `http` since it does not trust the edge).
  | run | result |
  |---|---|
  | direct `http://127.0.0.40:3620/`, a3 | socket `ws://127.0.0.40:3620/_event/`; exchange 200 sets BOTH cookies (`__Host-` Secure — Chromium treats 127.0.0.40 as potentially trustworthy — and plain `reflex_session_...` SameSite=Lax); 3/3/3; upload 200 |
  | direct, 0.11.0 | 3/3/3, upload 200 |
  | TLS edge -> Caddy, a2 control | 403 session x3, 403 upload, state lost — reproduces FINDING-021 |
  | TLS edge -> Caddy, a3 hops 0 (+restart) / hops 1 | `__Host-` cookie, 3/3/3, upload 200, restart keeps state (Caddy 502 while down) |
  | TLS edge -> Caddy, 0.11.0 hops 0 / 1 | 3/3/3, upload 200 |
  The Caddyfile does not forward `/api/*`, so the API route gets the 404 page with status 200 (see A-ii).

### B2. Split deployment: static export at https://app.qa.test/, backend at https://api.qa.test/ (`nginx/split.conf`, both on 127.0.0.40:443, Chromium `--host-resolver-rules "MAP *.qa.test 127.0.0.40, MAP *.other.test 127.0.0.40"`)
Export `static/split_<ver>` with `REFLEX_API_URL=https://api.qa.test`. Backend-only on 8600.
```
H="MAP *.qa.test 127.0.0.40, MAP *.other.test 127.0.0.40"; ln -sfn $W/static/split_a3 $W/nginx/root_split
RESTART=1 px_run B2_split_doc_a3 split_doc_a3 nginx split https://app.qa.test/ --api https://api.qa.test --hosts "$H"   # etc., see run/*.sh for the env of each backend
```
| backend env (a3) | result |
|---|---|
| sessions.md: `REFLEX_API_URL=https://api.qa.test` + `REFLEX_DEPLOY_URL=https://app.qa.test` (+restart) | `__Host-` cookie on api.qa.test (partitionKey https://qa.test), 3/3/3, upload 200, API route cross-origin with credentials 200 and sees the session, restart OK |
| `REFLEX_DEPLOY_URL` only | same, works (the backend's api_url is not needed for this) |
| `REFLEX_CORS_ALLOWED_ORIGINS=https://app.qa.test` only | same, works |
| cross-site page https://app.other.test, `REFLEX_DEPLOY_URL=https://app.other.test` | works: Partitioned cookie (partitionKey https://other.test), 3/3/3, upload 200 |
| nothing | websocket 403 loop, count 0, API fetch blocked by CORS; backend warns once `Rejected an event websocket from origin 'https://app.qa.test' ... set REFLEX_DEPLOY_URL on the backend ...` |
| 0.11.0: doc env (+restart) / cross-site / nothing | works / works / same websocket 403 (pre-existing) |
Same host, other port (`nginx/splitport.conf`: export `static/p3631_a3` built with `REFLEX_API_URL=https://127.0.0.40:3631` on
https://127.0.0.40/, backend behind https://127.0.0.40:3631/): with `REFLEX_DEPLOY_URL=https://127.0.0.40` (docs) cookie, 3/3/3, upload
200 (`out/B2_splitport_doc_a3.txt`); with only `REFLEX_API_URL` on the backend the prod port comparison refuses the page: websocket 403,
count 0, backend `Rejected an event websocket from origin 'https://127.0.0.40'` (`out/B2_splitport_apionly_a3.txt`) — as documented.
Docs check: sessions.md "When the frontend is served from another origin, set api_url to the public backend URL and deploy_url to the
frontend's URL" holds (api_url matters for the export; on the backend deploy_url or cors_allowed_origins alone is enough).

### B3. `backend_path="/api"` behind an nginx subpath (`nginx/bp.conf`: `location /api/ { proxy_pass http://127.0.0.1:8600; }` prefix kept, everything else the export `static/bp_<ver>` built with `REFLEX_BACKEND_PATH=/api`)
Backend-only with `REFLEX_BACKEND_PATH=/api`, no api_url/deploy_url (the https page rewrites the default localhost URL to
`wss://127.0.0.40/api/_event`).
- a3 (+restart): exchange at `/api/_reflex/session` 200, upload at `/api/_upload` 200, `__Host-` cookie, 3/3/3, bg 5, API route (the
  api_transformer's `/api/ctxinfo`, not prefixed) sees the session, restart keeps state (`out/B3_bp_a3.txt`).
- 0.11.0 (+restart): 3/3/3, upload 200, restart OK. The a3 docs (configuration.md, self-hosting.md) now list `/_reflex/` under the prefix: true.

### B4. self-hosting.md nginx "example" verbatim = A-iii (`nginx/sp_min.conf`); there is no complete nginx config in the doc.
### B5. docker-example Caddyfiles verbatim: production-compose = A-ii, production = B1. Both work on a3 with real Caddy 2.6.2.
- compose.prod.yaml shape (Redis, several workers) + the README's instruction applied (`/api/*` added to `@backend_routes`,
  `caddy/compose_api_a3.Caddyfile`), `GRANIAN_WORKERS=3` (`run/be_a3_w3.sh`), +restart: `__Host-` cookie, 3/3/3, upload 200, API
  route sees the session, restart reconnects with the same token and state (`out/B5_caddy_compose_api_a3_w3.txt`).
- Users who applied the a2 workaround keep working on a3: nginx `sp_min` + single-port with `REFLEX_API_URL=https://127.0.0.40`
  (build + backend) or with `REFLEX_DEPLOY_URL=https://127.0.0.40`: cookie, 3/3/3, upload 200 (`out/B1_nginx_sp_min_a3_{apiurl,deployurl}.txt`).

### Log channels (all runs)
Backend logs (`$W/logs/*.log`): besides the deprecation notices of the copied app (string `disable_plugins`, implicit Radix), only the
expected one-per-worker warnings in the failing shapes (`Rejected an event websocket from origin ...`, `Refused a browser session ...`),
the single granian SIGTERM panic above, and rr_proxy's own tracebacks while a backend was down. nginx error logs: upstream connect
refused during restarts, and `upstream sent duplicate header line: "Server: granian", previous value: "Server: Caddy"` for the TLS edge in
front of the production Caddy (benign). Caddy: `dial tcp 127.0.0.1:8600: connect: connection refused` during restarts, OCSP stapling warn
for the IP cert.

## C. #8165 through the real proxies, port comparison, FINDING-036
| shape | a3 | 0.11.0 |
|---|---|---|
| nginx without X-Forwarded-Proto (A-iii) | trusted, 3/3/3 | — |
| nginx `Host $host:$server_port` (Host `127.0.0.40:443`, page `https://127.0.0.40`) `nginx/sp_hostport.conf` | trusted (default port compared), 3/3/3, upload 200 | 3/3/3 |
| non-default TLS port, nginx only on 127.0.0.40:3630, default api_url (`nginx/sp_3630.conf`) | page `https://127.0.0.40:3630/` opens `wss://127.0.0.40/_event/` (port 443): `ERR_CONNECTION_REFUSED` loop, count 0 | identical |
| same, nginx on :3630 AND :443 to the same backend (`nginx/sp_3630_443.conf`) | socket reaches :443 with Origin `https://127.0.0.40:3630`, websocket 403 (`Rejected an event websocket from origin 'https://127.0.0.40:3630' ... request Host '127.0.0.40'`), count 0 | — |
| :3630, export with `REFLEX_API_URL=https://127.0.0.40:3630`, Host `$http_host`, backend no api_url/deploy_url (`nginx/st_3630.conf`) | port 3630 == 3630: trusted, cookie, 3/3/3, upload 200 | 3/3/3, upload 200 |
| same with `Host $host` (port dropped) (`nginx/st_3630_hostonly.conf`) | websocket 403 (Host names 443), count 0 | identical |
**FINDING-036 status: unchanged.** `state.js` `getBackendURL` still sets `endpoint.port = ""` for an https page with a loopback
api_url, and self-hosting.md (v0.12.0a3, "API URL") still says the frontend "drops the port and connects to its own origin": on a
non-default TLS port it connects to port 443, not its own origin. Pre-existing (0.11.0 identical), docs only.

Session-exchange origin probes through nginx (curl, POST `{"session_token":"forged"}` to `https://127.0.0.40/_reflex/session`):
| Origin | a3 nginx-min hops 0 | a3 nginx-xfp hops 1 | a2 nginx-xfp hops 1 |
|---|---|---|---|
| `https://127.0.0.40` | 401 (trusted, bad token) | 401 | 403 (FINDING-021) |
| `https://127.0.0.40:3630` | 403 | 403 | 403 |
| `http://127.0.0.40` | 401 (trusted) | 401 (trusted although a trusted X-Forwarded-Proto says https) | 401 |
| `https://evil.example` | 403 | 403 | 403 |
Preflight `OPTIONS /_reflex/session` answers 405 for each of these origins, so a browser page on another origin (including
`http://` of the same host) cannot send the JSON POST at all. The `http://` row is a small inconsistency with the websocket check
(which rejects an http page when a trusted X-Forwarded-Proto says https) but is the same on a2 and not reachable from a browser here.

## ISSUES (reproducible from this directory alone; prelude = "Setup" above)

### X. A proxy that rewrites Host and sends X-Forwarded-Host, with `trusted_proxy_hops` set as the docs say: socket works, session exchange 403, state lost on every reload, every upload 403 (MEDIUM, regression vs 0.11.0, a2 same)
configuration.md (v0.12.0a3, CORS): "So does a reverse proxy that rewrites `Host`, unless it sends the original host as
`X-Forwarded-Host` and `trusted_proxy_hops` is set (e.g. Azure Front Door)"; self-hosting.md: "A proxy that sends the original host
as `X-Forwarded-Host` instead works when the backend trusts it through `trusted_proxy_hops`". The websocket check honours the trusted
X-Forwarded-Host, but `_trusted_origin` in `reflex/session_middleware.py` (v0.12.0a3, the function #8165 changed) compares the Origin
with `request.url.hostname`/`port`, which come from the rewritten Host, and never reads X-Forwarded-Host. This is the FINDING-021
symptom set for the Host-rewriting proxy shape that #8165 did not cover.
```
source $W/drivers/lib.sh
# nginx/sp_xfh.conf: listen 127.0.0.40:443 ssl; proxy_pass http://127.0.0.1:8610 (nginx default Host = $proxy_host = 127.0.0.1:8610),
#   Upgrade/Connection, X-Forwarded-Host $host, X-Forwarded-Proto $scheme, X-Forwarded-For
# backends: reflex run --env prod --single-port --frontend-port 8610 --backend-port 8610, REFLEX_SECRET_KEY, Redis, GRANIAN_WORKERS=1,
#   no api_url/deploy_url, REFLEX_TRUSTED_PROXY_HOPS=1 (run/sp_<ver>_h1.sh)
px_run C_nginx_sp_xfh_a3_h0 sp_a3_h0_xfh nginx sp_xfh https://127.0.0.40/     # hops 0: websocket refused (documented), warning says set trusted_proxy_hops
px_run C_nginx_sp_xfh_a3_h1 sp_a3_h1 nginx sp_xfh https://127.0.0.40/         # hops 1: the documented fix
px_run C_nginx_sp_xfh_a2_h1 sp_a2_h1 nginx sp_xfh https://127.0.0.40/
px_run C_nginx_sp_xfh_011_h1 sp_011_h1 nginx sp_xfh https://127.0.0.40/
px_run C_nginx_sp_xfh_a3_h1_deployurl sp_a3_h1_deploy nginx sp_xfh https://127.0.0.40/   # + REFLEX_DEPLOY_URL=https://127.0.0.40
```
| run (`out/<name>.txt`) | result |
|---|---|
| a3 hops 0 | websocket 403 loop, count 0; backend: `Rejected an event websocket from origin 'https://127.0.0.40' ... X-Forwarded-Host '127.0.0.40' ignored as trusted_proxy_hops is 0 ... set trusted_proxy_hops (REFLEX_TRUSTED_PROXY_HOPS) to their number` |
| **a3 hops 1** | events work (count 3, bg 5) but `403 POST /_reflex/session` x3 (incl. the new tab), `403 POST /_upload`, jar empty, count **0** after reload / nav / back, API route sees `session: null`; console (prod) `Session request failed: 403.`, `Upload error: HTTP error! status: 403`; backend once: `Refused a browser session to the page at 'https://127.0.0.40', whose origin the backend does not trust, so the page loses its state on every reload. Add the origin to deploy_url or cors_allowed_origins.` |
| a2 hops 1 | identical (403 session + upload, state lost): present since a1/a2, not introduced by a3 |
| **0.11.0 hops 1** | count kept 3/3/3, upload 200 -> regression for this shape |
| a3 hops 1 + `REFLEX_DEPLOY_URL=https://127.0.0.40` | cookie, 3/3/3, upload 200 (workaround) |
Evidence: `evidence/xfh_backend_warnings.txt`, `out/C_nginx_sp_xfh_*.txt`. The two backend warnings give contradicting advice in
sequence: the first says trusted_proxy_hops fixes it, the second (after following it) says deploy_url.

## Re-verification summary
- **FINDING-021: fixed.** Positive control a2 reproduced in all four shapes (hand TLS proxy original + :443 default api_url, real Caddy
  production-compose, real nginx single-port with self-hosting.md headers, Caddy production behind a TLS edge): `403 POST /_reflex/session`,
  `403 POST /_upload`, empty jar, count 0 after reload / nav / back. a3 in the identical shapes: one `POST /_reflex/session` 200 that sets
  `__Host-reflex_session_*` (Secure, SameSite=None, Partitioned), 3/3/3, upload 200, bg event kept, API route sees the session, websocket
  reconnect after a backend restart keeps token and state, console clean (favicon 404 only), with trusted_proxy_hops 0 and 1 and with no
  X-Forwarded-Proto at all. 0.11.0 keeps state in the same shapes.
- **FINDING-036: unchanged** (non-default TLS port: the default api_url rewrite still drops the port to 443; self-hosting.md still says
  "connects to its own origin"). Pre-existing, docs.
- **FINDING-024: unchanged** (one granian SIGTERM panic -> new client token after a restart, 1 of 11 restarts).
- New: Issue X above (Host-rewriting proxy + X-Forwarded-Host + trusted_proxy_hops, a documented shape, still loses sessions; present
  on a2, works on 0.11.0).

## Cleanup
All backends, nginx, Caddy, rr_proxy and Redis 8639 stopped by pid / process group; 127.0.0.40:443/3600/3620/3630/3631 and 8600/8610/8639
free; `.web/` deleted under `$W`.

## VERIFICATION (independent)
Verifier for `proxies_a3`, 2026-12-08. Built from the NOTES and the release tag only, with its own driver
(`verify/drivers/v_drive.py`, written independently of `d_shape.py`), its own exports, configs and backends.
Ports: backend-only 8980, single-port 8981, Redis 8999; proxies on 127.0.0.41:443 (and :3990 / :3991). Installed
`reflex/session_middleware.py` in `$SB/envs/new` and `$SB/envs/ctrl-0.12.0a2` is byte-identical to the tags `v0.12.0a3` / `v0.12.0a2`.

### Setup (rerun)
```
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/proxies_a3_verify
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a3/proxies_a3
mkdir -p $W/{src,certs,static,logs,out,drivers,nginx/logs,nginx/tmp,caddy/data,run}; cp -r $DEST/app/* $W/src/; cp $DEST/verify/drivers/* $W/drivers/
echo hello > $W/hello.txt
(cd $W/certs && openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj /CN=qa \
  -addext "subjectAltName=IP:127.0.0.41,DNS:localhost,DNS:app.qa.test,DNS:api.qa.test")
for v in a3 a2 011; do for d in exp be sp; do mkdir -p $W/${d}_$v && cp -r $W/src/* $W/${d}_$v/; done; done
setsid redis-server --port 8999 --bind 127.0.0.1 --save '' --appendonly no &
$W/drivers/v_export.sh                    # static/def_{a3,a2,011} (default api_url), static/split_a3 (api_url https://api.qa.test), static/bp_a3 (backend_path /api)
source $W/drivers/v_lib.sh                # be_def/be_up/be_stop/be_restart, ngx_conf/ngx_up/ngx_down, caddy_mk/caddy_up/caddy_down, run_px, $DRV
for v in a2 a3 011; do for h in 0 1; do
  be_def be_${v}_h$h $v $W/be_$v http://127.0.0.1:8980/ping REFLEX_TRUSTED_PROXY_HOPS=$h -- run --env prod --backend-only --backend-port 8980
  be_def sp_${v}_h$h $v $W/sp_$v http://127.0.0.1:8981/ REFLEX_TRUSTED_PROXY_HOPS=$h -- run --env prod --single-port --frontend-port 8981 --backend-port 8981
done; done      # every backend: REFLEX_SECRET_KEY=qa-d*64, GRANIAN_WORKERS=1, Redis db 1/2/3, NO api_url / deploy_url
for v in a2 a3 011; do caddy_mk compose_$v docker-example/production-compose/Caddyfile 127.0.0.1:8980 $W/static/def_$v; done
# nginx confs: verify/nginx/v_*.conf (copy to $W/nginx/); Caddyfiles: verify/caddy/ (= tag file + global block, upstream and root changed only)
```
`caddy_mk` pipes `git -C /home/user/reflex show v0.12.0a3:<path>` through sed: only `reverse_proxy app:8000|localhost:8000`, `root * /srv`
and a prepended global block (`admin off`, `default_bind 127.0.0.41`, `skip_install_trust`, `auto_https disable_redirects`) change.
Driver checks per run (`out/<name>.txt`): count 3 after 3 clicks; `/_reflex/session` statuses + Set-Cookie (CDP) + jar; upload
(`hello.txt:6`) + `/_upload` status; reload / nav `/other` / back; a NEW TAB opened after the cookie exists (0 -> inc 1 -> reload 1)
then tab 1 reload (3); a SECOND BROWSER CONTEXT (0 -> 2 -> reload 2, upload); with `RESTART=1` a backend restart (same token, count 3,
inc 4, reload 4); console, >=400 responses, failed requests.

### 1. FINDING-021 FIXED claim — CONFIRMED
Real Caddy 2.6.2, production-compose Caddyfile at v0.12.0a3, static export with the default api_url + `--backend-only`:
```
run_px V1_caddy_compose_a2_h0 be_a2_h0 caddy compose_a2 https://$IP/                    # control
RESTART=1 run_px V1_caddy_compose_a3_h0 be_a3_h0 caddy compose_a3 https://$IP/
run_px V1_caddy_compose_a3_h1 be_a3_h1 caddy compose_a3 https://$IP/
RESTART=1 run_px V1_caddy_compose_011_h0 be_011_h0 caddy compose_011 https://$IP/
```
Real nginx 1.24 in front of `--single-port` with only the self-hosting.md headers (`v_sp_min`: http/1.1, Upgrade, Connection, `Host $http_host`;
no X-Forwarded-*), plus break attempts: `v_sp_xfphttp` (adds `X-Forwarded-Proto http` while the page is https, + X-Forwarded-For), a DNS
page name (`--hosts "MAP *.qa.test 127.0.0.41"`, page `https://app.qa.test/`):
```
run_px V2_nginx_sp_min_a2_h0 sp_a2_h0 nginx v_sp_min https://$IP/ --no-ctx2           # control
RESTART=1 run_px V2_nginx_sp_min_a3_h0 sp_a3_h0 nginx v_sp_min https://$IP/;  run_px V2_nginx_sp_min_a3_h1 sp_a3_h1 nginx v_sp_min https://$IP/
RESTART=1 run_px V3_nginx_sp_xfphttp_a3_h1 sp_a3_h1 nginx v_sp_xfphttp https://$IP/;  run_px V3_nginx_sp_xfphttp_a3_h0 sp_a3_h0 nginx v_sp_xfphttp https://$IP/
run_px V3_nginx_sp_xfphttp_a2_h1 sp_a2_h1 nginx v_sp_xfphttp https://$IP/ --no-ctx2
RESTART=1 run_px V2_nginx_sp_min_011_h0 sp_011_h0 nginx v_sp_min https://$IP/ --no-ctx2;  run_px V3_nginx_sp_xfphttp_011_h1 sp_011_h1 nginx v_sp_xfphttp https://$IP/ --no-ctx2
run_px V4_nginx_sp_min_dns_a2_h0 sp_a2_h0 nginx v_sp_min https://app.qa.test/ --hosts "MAP *.qa.test $IP" --no-ctx2
RESTART=1 run_px V4_nginx_sp_min_dns_a3_h0 sp_a3_h0 nginx v_sp_min https://app.qa.test/ --hosts "MAP *.qa.test $IP"
```
| run | session POST | upload | reload / nav / back | new tab (after cookie) | 2nd context | restart |
|---|---|---|---|---|---|---|
| Caddy a2 control | 403 x3 (+tab2 403 x2, ctx2 403 x2) | 403 (+ctx2 403) | 0 / 0 / 0 | reload 0 | reload 0 | — |
| Caddy a3 hops 0 | one 200 (+ctx2 200), tab2 needs none | 200, 200 | 3 / 3 / 3 | 0 -> 1 -> reload 1; tab1 3 | 2 -> reload 2, upload 200 | reconnect 4 s, same token, 3 -> 4 -> reload 4 |
| Caddy a3 hops 1 | 200 | 200 | 3 / 3 / 3 | 1 | 2 | — |
| Caddy 0.11.0 | (no endpoint) | 200 | 3 / 3 / 3 | 1 | 2 | same token, 4 |
| nginx-min a2 control | 403 x3 (+tab2) | 403 | 0 / 0 / 0 | 0 | — | — |
| nginx-min a3 hops 0 / hops 1 | 200 | 200 | 3 / 3 / 3 | 1 | 2 | (h0) same token, 4 |
| nginx `X-Forwarded-Proto: http`, a3 hops 1 (trusted) / hops 0 | 200 | 200 | 3 / 3 / 3 | 1 | 2 | (h1) same token, 4 |
| nginx `X-Forwarded-Proto: http`, a2 hops 1 | 403 | 403 | 0 / 0 / 0 | 0 | — | — |
| nginx 0.11.0 min h0 / xfp-http h1 | — | 200 | 3 / 3 / 3 | 1 | — | (h0) same token, 4 |
| nginx-min DNS page `https://app.qa.test/` a2 control | 403 x3 | 403 | 0 / 0 / 0 | 0 | — | — |
| nginx-min DNS page a3 | 200 | 200 | 3 / 3 / 3 | 1 | 2 | same token, 4 |
a3 cookie in every working run: `__Host-reflex_session_4327e90fea3a; Max-Age=604800; HttpOnly; SameSite=None; Secure; Partitioned` (partitionKey
`https://127.0.0.41`, `https://qa.test` for the DNS page); socket `wss://<page host>/_event/`. a3 console: only `Disconnect websocket on page
navigation/pagehide` logs, the favicon 404 (single-port) and Caddy/nginx `502` websocket handshakes while the backend is down during the restart.
a2 console: `Session request failed: 403. The backend does not trust the origin https://127.0.0.41; add it to deploy_url or cors_allowed_origins ...`,
`Upload error: HTTP error! status: 403`. No a3 browser run logged `Refused a browser session` (only the curl probes below did).

Session-exchange origin probes through nginx (`verify/drivers/v_origin_probe.sh <be> <conf>`, POST `{"session_token":"forged"}`;
401 = origin trusted, forged token rejected; `out/V9_origin_probe.txt`):
| Origin | a2 min h0 | a3 min h0 | a3 xfp-http h1 | a3 xfp-https h1 |
|---|---|---|---|---|
| `https://127.0.0.41` / `https://127.0.0.41:443` | 403 / 403 | 401 / 401 | 401 / 401 | 401 / 401 |
| `https://127.0.0.41:3990` (same host, other port, prod) | 403 | 403 | 403 | 403 |
| `http://127.0.0.41` | 401 | 401 | 401 | 401 (trusted although a trusted X-Forwarded-Proto says https; same on a2, as the explorer noted) |
| `https://evil.example`, `null`, `https://127.0.0.41.evil.example`, no Origin | 403 | 403 | 403 | 403 |
The fix widens trust only to an https page on the request's own host and port; nothing cross-host or cross-port got in.

### 2. Split deployment (B2) and backend_path (B3), a3 only — CONFIRMED
```
# confs: verify/nginx/v_split.conf (app.qa.test = static/split_a3, api.qa.test -> 8980, Host $http_host), verify/nginx/v_bp.conf (/api/ -> 8980, rest = static/bp_a3)
be_def split_doc_a3 a3 $W/be_a3 http://127.0.0.1:8980/ping REFLEX_API_URL=https://api.qa.test REFLEX_DEPLOY_URL=https://app.qa.test -- run --env prod --backend-only --backend-port 8980
be_def bp_a3 a3 $W/be_a3 http://127.0.0.1:8980/api/ping REFLEX_BACKEND_PATH=/api -- run --env prod --backend-only --backend-port 8980
RESTART=1 run_px V5_split_doc_a3 split_doc_a3 nginx v_split https://app.qa.test/ --hosts "MAP *.qa.test $IP"
RESTART=1 run_px V6_bp_a3 bp_a3 nginx v_bp https://$IP/
```
- Split (docs' api_url + deploy_url): `__Host-` cookie on api.qa.test (partitionKey `https://qa.test`), session 200 (+ctx2 200), upload 200 x2,
  3/3/3, new tab 1, ctx2 2, restart same token -> 4; socket `wss://api.qa.test/_event/`; nginx log `OPTIONS /_reflex/session 200`, `POST 200`.
- backend_path /api: nginx log `POST /api/_reflex/session 200` x2, `POST /api/_upload 200` x2, socket `wss://127.0.0.41/api/_event/`, cookie,
  3/3/3, new tab 1, ctx2 2, restart same token -> 4. Console clean in both (502s only during the restart).

### 3. Anomaly claims
- **FINDING-036 unchanged — CONFIRMED.** nginx only on `127.0.0.41:3990 ssl` -> single-port (`v_sp_3990.conf`, default api_url), probe
  `verify/drivers/v_ws_probe.py https://127.0.0.41:3990/`: a3 and 0.11.0 both open `wss://127.0.0.41/_event/` (port 443), console
  `WebSocket connection to 'wss://127.0.0.41/_event/...' failed: ... net::ERR_CONNECTION_REFUSED`, count stays 0 after a click
  (`out/V7_f036_{a3,011}.txt`). `state.js` `getBackendURL` at v0.12.0a3 still sets `endpoint.port = ""`; self-hosting.md "API URL" still says
  "drops the port and connects to its own origin". LOW, docs, pre-existing.
- **docker-example Caddyfiles soft-404 — CONFIRMED** (`verify/drivers/v_soft404.sh`, `out/V8_soft404.txt`). Both Caddyfiles at the a3 tag,
  real Caddy, a3 backend: `GET /api/ctxinfo` -> `200 text/html`, body byte-identical to `404.html` (the backend itself answers
  `200 application/json {"session":null,...}`); `POST /api/ctxinfo` -> 200 HTML; any unknown page (`/does-not-exist`) -> 200 with 404.html,
  for compose (`{$DOMAIN}`, https) and production (`:{$PORT}`, http). `/_reflex/does-not-exist` is forwarded (backend 404). Pre-existing:
  the 0.11.0 Caddyfile has the same `try_files {path} {path}/ /404.html`. LOW (recipe; README tells users to add API routes to
  `@backend_routes`, but a missed route fails silently with 200 instead of 404). Also: `/other` answers `308 -> /other/` (directory
  export), and a direct load of `/other` renders the page and keeps state (`out/V8_direct_other_caddy_a3.txt`) — benign.

### New / extra observations
- **FINDING-024 (b) reproduced on a3 — unchanged, not new.** `RESTART=1 run_px V10_caddy_compose_a3_w3 be_a3_w3 ...` (Caddy compose,
  `GRANIAN_WORKERS=3`): after the restart the tab got a NEW client token (`0937b10f...` -> `d20ab2e5...`), count 0 -> inc 1 -> reload 1; the stopped
  backend's log has granian's SIGTERM panic `thread 'tokio-rt-worker' panicked at .../pyo3-0.30.1/src/internal/state.rs:364:9: Cannot drop
  pointer into Python heap without the thread being attached.` (`evidence/be_a3_w3.1-shutdown-panic.txt`). Not reproduced in 5 further
  restarts each on a3 w3 and 0.11.0 w3 (`verify/drivers/v_restart_loop.py`, `out/V11_restart_loop_*.txt`: 5/5 kept, 0 panics). Same
  mechanism as FINDING-024 (b) (granian panic skips cleanup); the explorer saw it 1 of 11 times with 1 worker; here 1 of 12 a3 restarts, 0 of 7 on 0.11.0 (FINDINGS lists the panic on 0.11.0 too).
- **Issue X corroborated** (spare time; the other verifier owns it): `v_sp_xfh.conf` (nginx default Host = upstream, `X-Forwarded-Host $host`,
  `X-Forwarded-Proto $scheme`), single-port, `REFLEX_TRUSTED_PROXY_HOPS=1`: a3 session 403 x3 (+tab2), upload 403, state 0 after reload/nav/back,
  backend `Refused a browser session to the page at 'https://127.0.0.41' ...` (`evidence/xfh_a3_h1_refused.txt`); 0.11.0 keeps 3/3/3, upload 200
  (`out/V12_nginx_sp_xfh_{a3,011}_h1.txt`).

### Verdicts
| claim | verdict |
|---|---|
| FINDING-021 fixed (Caddy compose + nginx single-port, hops 0/1, X-Forwarded-Proto http, DNS page, new tab, 2nd context, restart) | CONFIRMED (a2 control reproduces in every shape; a3 works; 0.11.0 works) |
| B2 split api_url + deploy_url (a3) | CONFIRMED |
| B3 backend_path=/api behind nginx (a3) | CONFIRMED |
| FINDING-036 unchanged | CONFIRMED (LOW, docs, pre-existing) |
| docker-example Caddyfile soft-404 | CONFIRMED (LOW, recipe, pre-existing; also unknown page paths and POSTs) |
| FINDING-024 (b) on restart | CONFIRMED unchanged (1 of 12 a3 restarts, granian SIGTERM panic) |

Cleanup: all backends, nginx, Caddy and Redis 8999 stopped by pid / process group; nothing listening on 127.0.0.41 or 8980-8999; `.web/` deleted under `$W`.
