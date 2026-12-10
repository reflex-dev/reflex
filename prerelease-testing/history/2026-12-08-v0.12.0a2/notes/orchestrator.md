# Orchestrator checks (0.12.0a2)

## The docker-example production shapes: TLS terminated in front of a backend with no api_url/deploy_url (2026-12-08 05:20 UTC)
deploy_gaps_a2 ISSUE B (verified medium) did not check uploads. `docker-example/production-compose` (Caddy terminates TLS,
proxies the backend routes to `app:8000`, keeps `Host`, adds `X-Forwarded-Proto`; the app container runs
`reflex run --env prod --backend-only` with neither `api_url` nor `deploy_url`) and `docker-example/production` on a TLS-edge
platform (its README names Render and Heroku) are this shape, and `docs/hosting/self-hosting.md` "API URL" says it needs no
`api_url`.
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; R=<this run dir>; W=$SB2/apps/orch_tls
mkdir -p $W/fe $W/be $W/certs; cp -r $R/deploy_gaps_a2/dgapp/* $W/fe/; cp -r $R/deploy_gaps_a2/dgapp/* $W/be/
(cd $W/certs && openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj /CN=localhost -addext "subjectAltName=DNS:localhost,IP:127.0.0.1")
# the page origin stands in for the default api_url rewrite on :443, which the sandbox cannot bind
(cd $W/fe && REFLEX_API_URL=https://127.0.0.1:3055 $SB2/envs/new/bin/reflex export --frontend-only --no-zip)
REFLEX_SECRET_KEY=qa-<64 hex> GRANIAN_WORKERS=1 $SB/bin/srv_start.sh $SB2/envs/new $W/be $W/be.log http://localhost:8055/ping -- run --env prod --backend-only --backend-port 8055
setsid $SB2/envs/deploy_gaps_a2-uv/bin/python -I $R/deploy_gaps_a2/drivers/rr_proxy.py --port 3055 --tls $W/certs/cert.pem $W/certs/key.pem --static $W/fe/.web/build/client --up http://127.0.0.1:8055 &
cd $R/sessions_a2/drivers && NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python -I d_cookie_matrix.py https://127.0.0.1:3055/ https://127.0.0.1:3055 $W/hello.txt --ignore-cert
```
Result on 0.12.0a2: `403 POST /_reflex/session`, `403 POST /_upload` (console `Upload error: HTTP error! status: 403`), no
cookie in the jar, count 3 -> 0 after reload, 0 after navigation and back. Events over the websocket work. The console says
`Session request failed: 403. The backend does not trust the origin https://127.0.0.1:3055; add it to deploy_url or
cors_allowed_origins to persist the browser session.`; the server logs nothing. deploy_gaps_a2's verifier showed the same
with `trusted_proxy_hops` 0 and 1, the same on a1, and state kept on 0.11.0. Cause: `reflex/session_middleware.py:316`
`_trusted_origin` compares the Origin scheme with `request.url.scheme` (http behind TLS termination) and never consults the
trusted `X-Forwarded-Proto`, while the websocket check `reflex/app.py:709` `_origin_matches_request` accepts an https
Origin on a plain-http request on purpose. Re-rated HIGH (FINDING-021): the repository's own production deployment recipes
lose every session and every upload.

## Real nginx 1.24 and Caddy 2.6.2 in front of 0.12.0a2 and 0.11.0 (2026-12-08 05:10-05:25 UTC)
The FINDING-021 repro above used a hand-written proxy. This repeats it with the real servers (Ubuntu noble packages:
`apt-get install nginx caddy`), on port 443 with the frontend's default `api_url` (`http://localhost:8000` baked at export,
which an HTTPS page rewrites to its own origin), so nothing stands in for the default rewrite. App: `deploy_gaps_a2/dgapp`.
Driver: `sessions_a2/drivers/d_cookie_matrix.py <page> <page> hello.txt --ignore-cert`. Configs and trimmed outputs: `realproxy/`.
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; P=$SB2/apps/realproxy
# Caddy: docker-example/production-compose/Caddyfile with two edits (app:8000 -> 127.0.0.1:8061, root /srv -> the export)
(cd $P/fe_a2 && $SB2/envs/new/bin/reflex export --frontend-only --no-zip)     # fe_011 with $SB2/envs/prev
REFLEX_SECRET_KEY=$KEY GRANIAN_WORKERS=1 $SB/bin/srv_start.sh $SB2/envs/new $P/be_a2 $P/be_a2.log http://127.0.0.1:8061/ping -- run --env prod --backend-only --backend-port 8061
DOMAIN=localhost XDG_DATA_HOME=$P/caddydata XDG_CONFIG_HOME=$P/caddydata caddy run --config realproxy/Caddyfile.compose --adapter caddyfile
# nginx: realproxy/nginx.conf (Upgrade + Host $http_host + X-Forwarded-Proto, as self-hosting.md asks), TLS on 443, plain on 80
REFLEX_SECRET_KEY=$KEY GRANIAN_WORKERS=1 $SB/bin/srv_start.sh $SB2/envs/new $P/sp_a2 $P/sp_a2.log http://127.0.0.1:8062/ping -- run --env prod --single-port --frontend-port 8062 --backend-port 8062
nginx -c $P/nginx.conf -p $P/nginx/
```
| shape | 0.12.0a2 | 0.11.0 |
|---|---|---|
| Caddy, production-compose Caddyfile, static export + backend-only, no api_url/deploy_url | `403 POST /_reflex/session`, `403 POST /_upload`, count 3 -> 0 after reload, nav and back | state kept (3/3/3), upload 200 |
| same, backend `REFLEX_DEPLOY_URL=https://localhost` | `__Host-` cookie set, state kept, upload 200 | — |
| nginx TLS -> `reflex run --env prod --single-port`, no api_url | 403 session and upload, state lost on reload | state kept, upload 200 |
| same, `REFLEX_API_URL=https://localhost` (build and backend) | cookie set, state kept, upload 200 | — |
| nginx plain HTTP on port 80 at 192.0.2.2 -> single-port, no api_url | events never reach the backend: the page connects to `ws://192.0.2.2:8062` directly (plain HTTP keeps the port), websocket 403 on origin | same on 0.11.0 (pre-existing; needs api_url) |

So FINDING-021 reproduces with both real proxies in the shapes the repository documents, and either `REFLEX_DEPLOY_URL` or
`REFLEX_API_URL` set to the public https origin works around it on a2. The plain-HTTP-behind-a-port-80-proxy row is not a
0.12 change.

## #8060 CORS once per request, and routes of an `api_transformer` app (2026-12-08 05:20 UTC)
The bug-fix sweep skipped #8060. App `cors/corsapp.py` (a Starlette `api_transformer` with `GET /api/hello` and
`POST /api/echo`), `cors_allowed_origins` from `QA_CORS`, `reflex run --env prod --backend-only` on a2 (8063) and 0.11.0
(8064); curl with `Origin: http://other.example:3000`, GETs and preflights. Output: `cors/cors_probe.txt`.
- a2 sends `vary: Origin` once on `/ping` and on the transformer's `/api/hello`; 0.11.0 sends `Origin, Origin, Origin` and
  `Origin, Origin`. The fix holds.
- The transformer's routes still get CORS on a2 (allow-origin, credentials, preflight 200), with `["*"]` and with the origin
  listed, the same as 0.11.0. So "Reflex no longer adds CORS middleware to the app passed as `api_transformer`" does not
  take CORS away from its routes: the Reflex layer wraps them.
- Without `cors_allowed_origins` in prod, neither version answers another origin (a2 narrows the `["*"]` default to the
  backend's own origin and `deploy_url`).
- Read, not run: an explicit `["*"]` makes the prod event websocket accept any origin (`app.py` `_socket_cors_allowed_origins`),
  while the session exchange ignores `*` (`session_middleware.py` `trusted_session_origins`). A cross-site page can then open
  a socket that carries the victim's `SameSite=None` cookie, but it has none of the victim's per-tab client tokens, so it
  gets a fresh token and fresh state, as on 0.11.0. Not driven in a browser.
