# deploy_gaps_a2 — deployment shapes for browser sessions on reflex 0.12.0a2 (vs 0.12.0a1 / 0.11.0)

Agent notes, written incrementally. Paths `out/<file>` below are copied to `evidence/<file>` in this directory; full logs stay in `$W/logs/`.
- `SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`, `SB2=$SB/a2`, work dir `W=$SB2/apps/deploy_gaps_a2`.
- `DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/deploy_gaps_a2` (this directory): `dgapp/` (app), `drivers/`, evidence.
- Ports: FE/proxy 3460-3519, backends 8460-8518, Redis 8519 (`redis-server --port 8519 --save '' --appendonly no`).
- Venvs: `$SB2/envs/new` (a2), `$SB2/envs/ctrl-0.12.0a1` (a1), `$SB2/envs/prev` (0.11.0), own `$SB2/envs/deploy_gaps_a2-uv`
  (`reflex[db]==0.12.0a2` + `uvicorn[standard]` + `aiohttp`, built with `uv --no-config pip install --prerelease=allow --only-binary :all:`).
- App `dgapp/` = copy of `sessions_a2/apps/sessapp` (app_name `sessapp`: counter `#count`, `#pid` = worker pid of the last inc,
  bg `tick`, `rx.upload` `#up1`/`#send`, `/other`, Starlette `api_transformer` routes). Unchanged except where noted.
- Proxy `drivers/rr_proxy.py` (aiohttp, own venv): serves the exported static frontend and round-robins every backend route
  (`/_event` websocket, `/_reflex/session`, `/_upload`, `/ping`, `/api/*`) over `--up` upstreams, keeps `Host`, adds
  `X-Forwarded-For`/`-Proto`, logs `method path -> upstream status set-cookie-names` per request. `--tls cert key` for HTTPS,
  `--no-session 405` to drop `/_reflex/session`.
- Static frontend: `cd $W/dgapp && REFLEX_API_URL=http://localhost:3460 $SB2/envs/new/bin/reflex export --frontend-only --no-zip`
  (default-host api_url: the page substitutes its own host name, so the same build works on localhost, 127.0.0.1 and the LAN IP).

## 1. Backend started outside `reflex run` (granian / uvicorn, 3 workers), behind `rr_proxy.py` with the static export
The docs never give a command for this shape. They only say (sessions.md "Signing keys", self-hosting.md "Production Mode")
that "a backend started another way, such as by an ASGI server with several workers, generates a key in each worker, and
the workers reject each other's sessions". The obvious user command (0.11 upgrade guide: `app()` returns the ASGI callable):
```
cd $W/dgapp
redis-server --port 8519 --save '' --appendonly no &
APPDIR=$W/dgapp REFLEX_REDIS_URL=redis://localhost:8519 [REFLEX_SECRET_KEY=qa-<64 hex>] $W/drivers/start_bg.sh $W/logs/g1-nokey.log http://127.0.0.1:8461/ping -- \
  $SB2/envs/new/bin/granian --interface asgi --factory --workers 3 --host 127.0.0.1 --port 8461 sessapp.sessapp:app
APPDIR=$W $W/drivers/start_bg.sh $W/logs/proxy-g1.log http://127.0.0.1:3460/ -- $SB2/envs/deploy_gaps_a2-uv/bin/python -I \
  $W/drivers/rr_proxy.py --port 3460 --static $W/dgapp/.web/build/client --up http://127.0.0.1:8461
cd $W/drivers && NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python d6_flap.py http://localhost:3460/ 10 3
# uvicorn: $SB2/envs/deploy_gaps_a2-uv/bin/uvicorn --factory --workers 3 --host 127.0.0.1 --port 8461 sessapp.sessapp:app (REFLEX_ENV_MODE=prod)
```
(proxy gotcha: the 0.12 frontend opens the socket with `Sec-WebSocket-Protocol: <reflex version>`; a proxy that does not
echo the subprotocol fails the handshake with "Sent non-empty 'Sec-WebSocket-Protocol' header but no response was received".
Fixed in rr_proxy.py; real proxies (nginx/Caddy) pass it through.)

### a2 granian, 3 workers, Redis, NO key (`out/g1-nokey-flap.txt`)
- Events reach all 3 workers (pids 4756/4758/4760). Main tab: 5 of 10 inc+reload rounds came back with count 0 and a NEW
  client token. 3 fresh contexts: 9/9 reloads reset (count 0, new token): their `/_reflex/session` exchange is answered by
  another worker than the socket that issued the exchange credential -> `401`.
- Browser console (what a user/dev sees): `Failed to load resource: ... 401 (Unauthorized)` +
  `Session request failed: 401. The browser has no session cookie until the exchange succeeds; it is retried in the background.
  Check that requests to /_reflex/session reach the backend, for example through your reverse proxy.` The hint blames the
  proxy; the cause is per-worker keys. No reload loop, no "cannot connect" banner; events keep working; state just resets.
- Server log (granian, REFLEX_ENV_MODE not set): per worker, lazily at its first session use:
  `REFLEX_SECRET_KEY is not set; browser sessions reset when \`reflex run\` restarts.` (dev wording, mentions `reflex run`,
  which was not used, and says nothing about workers rejecting each other) and
  `Unrecognized session signing key. Backend instances may be using different REFLEX_SECRET_KEY values.` (once per worker).
- With `REFLEX_ENV_MODE=prod` (uvicorn run) the warning is the prod one: `REFLEX_SECRET_KEY is not set. Reflex generated a
  temporary key. ALL BROWSER SESSIONS RESET ON EVERY RESTART, and servers that do not share this key reject each other's sessions. ...`
  once per worker.
### a2 granian, 3 workers, Redis, shared REFLEX_SECRET_KEY (`out/g2-key-flap.txt`)
- 10/10 rounds and 3x3 fresh-context reloads keep state and token; all 3 pids answered; one session POST (200). PASS.
### a2 uvicorn --workers 3, REFLEX_ENV_MODE=prod, no key (`out/u1-nokey-prod-flap.txt`)
- Same flapping (main tab 2/8 resets, fresh contexts 6/6 resets with 401 exchange).
- ADJACENT: in this run one worker slot crash-looped (`Child process [...] died`, 104 deaths in ~3 min) printing 94x
  `The persisted lockfile is out of sync with the recovered package.json. Delete the [bold]$W/dgapp/reflex.lock[/bold]
  directory and rerun ...` (raw rich markup), and the project's `reflex.lock/bun.lock` (the file users commit) was left
  0 bytes. Each worker runs the full compile including the frontend package install (`App.__call__` -> `_compile` ->
  `install_frontend_packages`, frozen lockfile in prod); 3 workers do it concurrently. See section 1b.

## 2. Multi-replica: two `reflex run --env prod --backend-only` replicas, one Redis, behind the round-robin proxy
Replica dirs are separate copies of `dgapp` (`$W/rep1`, `$W/rep2`; replicas are separate machines in real life).
```
KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})
for i in 1 2; do P=$((8461+i)); REFLEX_REDIS_URL=redis://localhost:8519 REFLEX_SECRET_KEY=$KEYA GRANIAN_WORKERS=1 \
  REFLEX_DEPLOY_URL=http://localhost:3460 QA_TTL=30 QA_REFRESH=10 $SB/bin/srv_start.sh $SB2/envs/new $W/rep$i $W/logs/rep$i-shared.log \
  http://localhost:$P/ping -- run --env prod --backend-only --backend-port $P --loglevel info; done
APPDIR=$W $W/drivers/start_bg.sh $W/logs/proxy-rep-shared.log http://127.0.0.1:3460/ -- $SB2/envs/deploy_gaps_a2-uv/bin/python -I \
  $W/drivers/rr_proxy.py --port 3460 --static $W/dgapp/.web/build/client --up http://127.0.0.1:8462 --up http://127.0.0.1:8463
cd $W/drivers; export NO_PROXY=localhost,127.0.0.1
$SB2/envs/driver/bin/python d_replica.py http://localhost:3460/ $W/out/up.txt --renew 40     # continuity/upload/bg/renewal
$SB2/envs/driver/bin/python d_bgcross.py http://localhost:3460/ 4                            # bg task across replicas
$SB2/envs/driver/bin/python d_storm.py http://localhost:3460/ 8 --reloads 1                  # idle-window storm probe
```
### Shared key (a2) — PASS (`out/rep-shared.txt`, `out/rep-shared-bgcross.txt`)
- Reloads alternate replicas (proxy log: WS 8462, 8463, 8462, ...): 6/6 reloads keep count 3 and the token; nav /other and
  back keep it; upload `POST /_upload` 200 (`up.txt:21`), served by the other replica than the socket.
- Session renewal (ttl 30, refresh 10): POSTs every 10 s alternate replicas, all 200 with both cookies; count stays 3
  across 40 s and a final reload.
- bg task `tick` started on one replica, tab reloaded 1-2x right after so the socket lands on the other replica:
  4/4 rounds deliver all 5 ticks (Redis carries the bg task's deltas across replicas).
- Logs: no warnings besides the app's own deprecations.
### Replicas with DIFFERENT keys (a2: rep1 KEYA, rep2 KEYB) — FAIL, client loop (`out/rep-diffkeys-*.txt`)
- `d6_flap.py http://localhost:3460/ 8 3`: main tab 12 problems (state 0 after reload, AND `inc` clicks lost:
  "after inc expected 1 got 0"); fresh contexts reset on every reload; the main context alone made 9,036
  `POST /_reflex/session` in ~110 s (~80/s, proxy log), all 200, alternating with ~80 websocket opens/s.
- Deterministic repro `d_storm.py http://localhost:3460/ 8 --reloads 1`: in an 8 s idle window one tab makes 768
  `/_reflex/session` POSTs (all 200) and opens 851 websockets, sees 8 different client tokens in 8 one-second samples,
  and an `inc` click is lost (count stays 0). The browser console shows NOTHING (every exchange "succeeds").
  Server logs: one `Warning: Unrecognized session signing key. Backend instances may be using different
  REFLEX_SECRET_KEY values.` per replica, then silence. With `--reloads 3` the phase happened to land on one replica and
  the tab was quiet (count 1 after inc).
- Mechanism (proxy log `logs/proxy-rep-shared.log` t=95.5..300): socket on replica B gets a cookie signed by A ->
  B issues a new client token + exchange credential -> the POST lands on A, which ignores B's credential, keeps its own
  cookie session and answers 200 with A's client token -> `state.js` sees `getToken() !== previousToken` after a
  successful exchange (`session_token` handler, ~line 1930) and disconnects + reconnects the socket immediately, with no
  backoff -> the socket lands on B again -> repeat. A strict per-request round-robin balancer with two upstreams
  phase-locks this forever; a random balancer would exit the loop with p~1/2 per cycle.
- The SAME loop with the documented rolling key rotation state: rep1 `REFLEX_SECRET_KEY=KEYB,KEYA` (restarted first),
  rep2 still `KEYA` (`out/rep-rolling-rotation-storm.txt`): 795 POSTs + 877 socket opens in 8 s, inc lost.
  The guide's "Changing the key" says "Put the new key first and the old key after it ... Restart every backend": while the
  restart rolls, replicas on the old ring cannot verify cookies signed with the new key.
- a1 control (`$SB2/envs/ctrl-0.12.0a1`, own a1 export, Redis db 1): identical (774 / 785 POSTs in 8 s, inc lost,
  `out/ctrl-a1-diffkeys-storm.txt`).
- 0.11.0 baseline (`$SB2/envs/prev`, own export, Redis db 2): two replicas behind the same proxy: no session POSTs,
  state kept, flap 0 problems (`out/prev-replicas-*.txt`). (0.11 has no keys; new-feature.)

## 3. HTTPS behind a TLS-terminating proxy (self-signed cert, Chromium `--ignore-certificate-errors`)
`openssl req -x509 -newkey rsa:2048 -nodes -keyout $W/certs/key.pem -out $W/certs/cert.pem -days 2 -subj /CN=localhost -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:192.0.2.2"`;
proxy `rr_proxy.py --port 3465 --tls cert key --up http://127.0.0.1:8465` (no `--static`: proxies every path; keeps Host;
adds `X-Forwarded-Proto: https`).
- Self-hosting.md "API URL" says a single-port prod deployment behind a TLS proxy "needs no api_url configuration", and that
  the frontend "drops the port and connects to its own origin". It drops the port but does NOT keep the page's port:
  page `https://localhost:3465/` -> socket `wss://localhost/_event/` (port 443), `ERR_CONNECTION_REFUSED` loop
  (`out/tls-hops0.txt` first run, `state.js` `getBackendURL`: `endpoint.port = ""`). Same code in 0.11.0 (pre-existing;
  only matters for TLS on a non-default port). Worked around with `REFLEX_API_URL=https://127.0.0.1:3465` (127.0.0.1 is not
  rewritten).
- a2 prod single port (`reflex run --env prod --frontend-port 8465 --backend-port 8465`, `REFLEX_API_URL=https://127.0.0.1:3465`,
  Redis, GRANIAN_WORKERS=3, key) behind the TLS proxy, trusted_proxy_hops 0: `d_replica.py https://127.0.0.1:3465/ ... --ignore-cert`
  -> only `__Host-reflex_session_...` (Secure, SameSite=None, partitionKey https://127.0.0.1) in the jar (no plain cookie,
  Origin is https), 6/6 reloads keep 3 + token, nav ok, upload 200, bg ticks 5 after reload and 10 on the page, one session
  POST 200, no console errors besides favicon. PASS (`out/tls-hops0.txt`).
- The self-hosting claim, emulated: static frontend built for `https://127.0.0.1:3465` (the page's own origin, as the
  port-dropping rewrite gives on 443), backend `--backend-only` WITHOUT api_url/deploy_url (the doc says none is needed),
  TLS proxy keeps Host: the socket works, but `POST /_reflex/session` -> 403 and the console says
  `Session request failed: 403. The backend does not trust the origin https://127.0.0.1:3465; add it to deploy_url or
  cors_allowed_origins to persist the browser session.`; count back to 0 after every reload. Identical with
  `REFLEX_TRUSTED_PROXY_HOPS=1` (X-Forwarded-Proto: https is not used for the exchange's origin check:
  `_trusted_origin` compares the Origin scheme with `request.url.scheme`, which is http behind TLS termination)
  (`out/tls-noapiurl.txt`). The sessions guide says the opposite of self-hosting.md ("Set api_url to the public backend URL,
  including when TLS terminates at a reverse proxy").
- Same build with `REFLEX_DEPLOY_URL=https://127.0.0.1:3465` on the backend: state kept across reloads (PASS); and with a
  proxy that answers `/_reflex/session` with 405 (#8061): console `Session request failed: 405 ... Check that requests to
  /_reflex/session reach the backend ...` once, background retries (3 in 4 s), events work, every reload fresh state —
  as documented (`out/tls-deployurl.txt`).

## 4. Cross-site iframe embedding (parent `http://localhost:3461/`, app `http://127.0.0.1:3460/`)
Parent page `parent/index.html` (`python -m http.server 3461 --bind 127.0.0.1 -d $W/parent`), app = static export served by
`rr_proxy.py --port 3460 --static $W/dgapp/.web/build/client --up http://127.0.0.1:8462`, backend
`reflex run --env prod --backend-only --backend-port 8462` (key, Redis db 4). Driver `d_iframe.py http://localhost:3461/ [opt]`
(persistent Chromium profile per run; inc x3 inside the frame, reload the top page twice, reload the frame).
- a2 default Chromium: 3 / 3 / 3 kept, token kept; jar holds only `__Host-reflex_session_...` for 127.0.0.1, Secure,
  SameSite=None, `partitionKey http://localhost` (the plain Lax cookie is not stored/sent cross-site, as the guide says);
  one session POST 200. PASS (`out/iframe-a2.txt`).
- a2 `--test-third-party-cookie-phaseout`: identical (partitioned cookies survive the phase-out). PASS.
- a2 with the profile preference "block third-party cookies" (`profile.block_third_party_cookies=true`,
  `cookie_controls_mode=1`): the iframe shows `Application Error / SecurityError: Failed to read the 'localStorage' property
  from 'Window': Access is denied for this document.` (screenshot `out/iframe-a2-block3pc.png`), no socket, no session POST.
  Chromium denies all storage to the third-party frame; the frontend reads localStorage unguarded. 0.11.0 (own export, same
  parent): identical Application Error (`out/iframe-prev.txt`) -> pre-existing; this is FINDING-007 with a far more common
  trigger (a user who blocks third-party cookies, or a browser that does so by default, viewing any embedded Reflex app).
  Nothing reaches the developer: no server log line, the only signal is the frame's own console.
- 0.11.0 default Chromium iframe: 3/3/3 kept (token in sessionStorage, no cookies).
- EmbedPlugin (`reflex_base.plugins.embed.EmbedPlugin`, exists in 0.11.0 and a2): it mounts the app into a host-page
  element (no iframe). Its only documentation is one line in sessions.md ("List the host origins of an EmbedPlugin
  explicitly"); `docs/api-reference/plugins.md` does not mention it. Not run (time).

## 5. Background tabs, short ttl/refresh (backend QA_TTL=20 QA_REFRESH=8 QA_MAX_AGE=600) — `d_freeze.py`
- `Page.setWebLifecycleState frozen` has no effect in headless Chromium (visibilityState stays `visible` even behind another
  tab; the proxy log shows renewals every 8 s during the "freeze"). Recorded as a tooling limit; used a debugger pause
  instead (`Debugger.pause` stops all JS timers and socket handlers, like a suspended tab/laptop).
- Debugger pause 35 s (> ttl 20): the browser drops the expired cookie during the pause (`cookies while frozen []`); on
  resume the overdue refresh fires over the still-open socket, the exchange returns 200, the cookie is back, count 3 and the
  token are kept, inc -> 4, reload keeps 4. PASS. (`out/pause-a2.txt`)
- Debugger pause 135 s (> ttl, < engine.io pingInterval+pingTimeout 145 s): same, PASS.
- Debugger pause 165 s (> ttl and > pingInterval+pingTimeout): the server dropped the socket; on resume the tab reconnects
  without a cookie (expired) -> new client token, count 0, no console message (`out/pause-a2-165s.txt`). This is the
  documented idle expiry (`session_token_ttl`), shown here only to confirm there is no error loop.
- `session_token_max_age` rollover (a1 anomaly "renewal POSTs sometimes doubled after rollover"): a2 prod + Redis +
  GRANIAN_WORKERS=3, `QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=60`, `d_renew.py http://localhost:3466/`: exactly one Set-Cookie pair
  per 10 s before and after the rollover (Max-Age 30,30,30,30,20,10, rollover at 65 s then 30,30,30); count 3 -> 0 at the
  rollover, silently (documented). No doubling in this run (`out/maxage-a2.txt`). a1 control not re-run (time); the a1
  observation was intermittent.

## 6. REFLEX_SECRET_KEY rotation, prod + Redis + GRANIAN_WORKERS=3 (a2) — `drivers/run_keys_a2.sh $SB2/envs/new a2`
One tab kept open across restarts (`d5_restart.py`), reload after each restart (`out/keys-a2.txt`):
| round | key ring | count after reload (expected if kept) | token | server log |
|---|---|---|---|---|
| r1 | KEY1 -> KEY1 | 3 (3) kept | same | - |
| r2 | -> KEY2,KEY1 | 4 (4) kept, cookie not re-signed until renewal | same | - |
| r3 | -> KEY2 | 0 (5) reset (documented: old key removed) | new | `Unrecognized session signing key ...` x1 |
| r4 | -> KEY2,KEY1 | 1 (1) kept (cookie already on KEY2) | same | - |
| r5 | -> none | 0 (2) reset (generated key) | new | `REFLEX_SECRET_KEY is not set ...` + `Unrecognized ...` x2 |
| r6 | -> none | 0 (1) reset | new | same |
Identical to the a1 matrix (`../../2026-12-04-v0.12.0a1/sessions/NOTES.md` section 5). The only console errors are the
websocket connection failures during each restart's outage. (A first run of this script was invalid: `start()` reused the
loop variable `i`; fixed with `local j`.)
- Single-instance rotation is fine; the multi-replica rolling version of the same procedure is not (section 2).

## 1b. ASGI-server workers compile concurrently into the shared `.web` / `reflex.lock` — `drivers/lockrace.sh`
`lockrace.sh <venv> <granian|uvicorn> <label>`: fresh copy of dgapp, `reflex export --frontend-only`, then the ASGI server with
`REFLEX_ENV_MODE=prod`, 3 workers, Redis, key, for 60 s; reports worker deaths, lockfile errors, `reflex.lock` md5 before/after.
- Each worker's `rx.App.__call__` runs the full `_compile` including `install_frontend_packages` (`reflex run` sets
  `REFLEX_SKIP_COMPILE` for its workers; a user who starts granian/uvicorn directly gets no such guard).
- Original occurrence (`$W/dgapp`, uvicorn, after earlier granian runs in the same dir): one worker slot crash-looped
  (104 `Child process [...] died` in ~3 min), 94x `The persisted lockfile is out of sync with the recovered package.json.
  Delete the [bold].../dgapp/reflex.lock[/bold] directory and rerun ...` (unrendered rich markup), and
  `reflex.lock/bun.lock` + `.web/bun.lock` were truncated to 0 bytes at worker start (03:40:56) -> every respawn fails
  again (`evidence/u1-uvicorn-prod-crashloop-excerpt.txt`).
- `lockrace.sh` reruns: a2 uvicorn 1 of 3 runs had a worker die with `FileNotFoundError: '.web/app/_document.js'` in
  `purge_web_pages_dir` (another worker deleted it; uvicorn respawned it, `evidence/lockrace-a2-uvicorn-3-traceback.txt`);
  a2 granian 0 of 2; 0.11.0 granian 0 of 2 (0.11 has no frozen-lockfile install). Intermittent race; `reflex.lock` md5
  unchanged in every rerun.

## Cleanup
All servers, proxies, http.server and Redis 8519 stopped by process group / shutdown; ports 3460-3466 and 8461-8465 free;
every `.web/` under `$W` deleted.

## ISSUES (repro from this directory alone)
Prelude (any shell):
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/deploy_gaps_a2
R=$SB2/apps/repro_deploy; mkdir -p $R && cp -r $DEST/drivers $DEST/parent $R/ && for d in fe rep1 rep2; do mkdir -p $R/$d && cp -r $DEST/dgapp/* $R/$d/; done
# own venv for the proxy (aiohttp) and uvicorn:
cd $SB && uv --no-config venv $SB2/envs/deploy_gaps_a2-uv --python 3.12 && uv --no-config pip install --python $SB2/envs/deploy_gaps_a2-uv/bin/python \
  --prerelease=allow --only-binary :all: 'reflex[db]==0.12.0a2' 'pydantic<2.15' 'uvicorn[standard]' aiohttp
redis-server --port 8519 --save '' --appendonly no &
(cd $R/fe && REFLEX_TELEMETRY_ENABLED=false REFLEX_API_URL=http://localhost:3460 $SB2/envs/new/bin/reflex export --frontend-only --no-zip)
```

### A. Replicas whose signing keys differ (including mid rolling key rotation) put every tab into a tight session/socket loop (HIGH, since a1, new-feature)
```
KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})
REFLEX_REDIS_URL=redis://localhost:8519 REFLEX_SECRET_KEY=$KEYA GRANIAN_WORKERS=1 REFLEX_DEPLOY_URL=http://localhost:3460 \
  $SB/bin/srv_start.sh $SB2/envs/new $R/rep1 $R/rep1.log http://localhost:8462/ping -- run --env prod --backend-only --backend-port 8462
REFLEX_REDIS_URL=redis://localhost:8519 REFLEX_SECRET_KEY=$KEYB GRANIAN_WORKERS=1 REFLEX_DEPLOY_URL=http://localhost:3460 \
  $SB/bin/srv_start.sh $SB2/envs/new $R/rep2 $R/rep2.log http://localhost:8463/ping -- run --env prod --backend-only --backend-port 8463
#   (rolling-rotation variant: rep1 REFLEX_SECRET_KEY="$KEYB,$KEYA", rep2 REFLEX_SECRET_KEY=$KEYA)
APPDIR=$R $R/drivers/start_bg.sh $R/proxy.log http://127.0.0.1:3460/ -- $SB2/envs/deploy_gaps_a2-uv/bin/python -I \
  $R/drivers/rr_proxy.py --port 3460 --static $R/fe/.web/build/client --up http://127.0.0.1:8462 --up http://127.0.0.1:8463
cd $R/drivers && NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python d_storm.py http://localhost:3460/ 8 --reloads 1   # also try --reloads 2
grep -c "POST /_reflex/session" $R/proxy.log
```
Expected: a few session POSTs. Actual (a2): `session_posts 768, ws_opened 851, distinct_tokens_seen 8, after_inc '0'`, console
empty; proxy log alternates `WS -> 8463 open/closed` and `POST /_reflex/session -> 8462 200` every ~12 ms; each replica logs
`Unrecognized session signing key ...` once. Rolling rotation variant: 795 POSTs / 877 sockets in 8 s. a1 control
(`$SB2/envs/ctrl-0.12.0a1`, a1 export): 774 / 785 POSTs. 0.11.0 (`$SB2/envs/prev`, 0.11 export): 0 POSTs, state kept.
Whether a tab enters the loop depends on the balancer's phase (strict per-request round robin locks it in); with
`--reloads 3` the same tab was quiet. Mechanism: `state.js` `session_token` handler reconnects the socket whenever a successful
exchange returns a client token different from the current one, with no backoff and no loop detection.

### B. Single-port prod behind a TLS-terminating proxy without api_url (as self-hosting.md says works): session exchange 403, state lost on every reload (MEDIUM, since a1, regression yes)
```
mkdir -p $R/certs && cd $R/certs && openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj /CN=localhost -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
mkdir -p $R/tlsfe && cp -r $DEST/dgapp/* $R/tlsfe/ && (cd $R/tlsfe && REFLEX_TELEMETRY_ENABLED=false REFLEX_API_URL=https://127.0.0.1:3465 $SB2/envs/new/bin/reflex export --frontend-only --no-zip)
REFLEX_TRUSTED_PROXY_HOPS=1 REFLEX_SECRET_KEY=$KEYA REFLEX_REDIS_URL=redis://localhost:8519/3 GRANIAN_WORKERS=1 \
  $SB/bin/srv_start.sh $SB2/envs/new $R/rep1 $R/tls-be.log http://localhost:8465/ping -- run --env prod --backend-only --backend-port 8465
setsid $SB2/envs/deploy_gaps_a2-uv/bin/python -I $R/drivers/rr_proxy.py --port 3465 --tls $R/certs/cert.pem $R/certs/key.pem \
  --static $R/tlsfe/.web/build/client --up http://127.0.0.1:8465 > $R/tls-proxy.log 2>&1 &
cd $R/drivers && NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python d_storm.py https://127.0.0.1:3465/ 4 --reloads 2 --ignore-cert
```
(The static build is pointed at the page's own origin because the port-dropping rewrite would otherwise send the socket to
port 443, which this sandbox cannot bind; on a real :443 deployment the default api_url gives the same origin.)
Actual (a2, hops 0 and 1; a1 the same): `POST /_reflex/session 403`, console `Session request failed: 403. The backend does
not trust the origin https://127.0.0.1:3465; add it to deploy_url or cors_allowed_origins ...`, count 0 after the reloads,
events work. With `REFLEX_DEPLOY_URL=https://127.0.0.1:3465` on the backend: state kept. self-hosting.md "API URL": "a
single-port production deployment behind a TLS-terminating proxy that keeps the Host header needs no api_url configuration
at all"; sessions.md: "Set api_url to the public backend URL, including when TLS terminates at a reverse proxy".
`_trusted_origin` compares the Origin scheme with `request.url.scheme` (http behind TLS termination) and ignores the trusted
`X-Forwarded-Proto`. 0.11.0 has no session exchange; its reload continuity rides the sessionStorage token (shown for the
proxy and iframe shapes above).

### C. Starting the backend with an ASGI server's own workers: each worker compiles into the shared .web/reflex.lock; intermittent worker crash, once a 0-byte committed bun.lock and a permanent crash loop (MEDIUM, intermittent, since unknown)
```
$R/drivers/lockrace.sh $SB2/envs/deploy_gaps_a2-uv uvicorn rr1    # repeat; or granian with $SB2/envs/new
# or the original sequence: in one app dir run granian --factory --workers 3 (dev env) then
# REFLEX_ENV_MODE=prod uvicorn --factory --workers 3 --port 8461 sessapp.sessapp:app, and watch the log and reflex.lock/
```
Evidence: `evidence/u1-uvicorn-prod-crashloop-excerpt.txt` (94 lockfile errors with raw `[bold]` markup, 104 worker deaths,
`reflex.lock/bun.lock` 0 bytes), `evidence/lockrace-a2-uvicorn-3-traceback.txt` (`FileNotFoundError: '.web/app/_document.js'`).
Hit 2 of 4 uvicorn starts on a2, 0 of 2 granian on a2, 0 of 2 granian on 0.11.0.

## VERIFICATION (independent)
Verifier work dir `V=$SB2/apps/verify_deploy_gaps_a2` (fresh copies of `dgapp/`, own exports, own processes). Ports: proxy 4000 (http) / 4005 (TLS),
replicas 9002/9003, TLS backend 9005, ASGI-server runs 9008/9009/9010, Redis 9019 (`redis-server --port 9019 --save '' --appendonly no`).
Evidence: `verify/` (this directory). Verifier helper copies: `verify/rr_proxy_v.py` (rr_proxy.py + `--random` uniform upstream choice),
`verify/lockrace_v.sh` (lockrace.sh with the verifier's dir/ports), `verify/restarts_v.sh` (N uvicorn starts in an exported dir).
Own venv: `$SB2/envs/verify_deploy_gaps_a2-prevuv` = `reflex==0.11.0` + `uvicorn[standard]` (`uv --no-config pip install --only-binary :all:`).
All servers, proxies and Redis stopped by process group; `.web/` deleted under `$V`.

### Issue A (replicas with different keys / rolling key rotation -> session+socket loop): CONFIRMED, NARROWED (balancer-dependent), severity high kept
```
KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})
(cd $V/fe && REFLEX_API_URL=http://localhost:4000 $SB2/envs/new/bin/reflex export --frontend-only --no-zip)      # a1: $V/ctrlfe with ctrl-0.12.0a1
REFLEX_REDIS_URL=redis://localhost:9019 REFLEX_SECRET_KEY=$KEYA GRANIAN_WORKERS=1 REFLEX_DEPLOY_URL=http://localhost:4000 \
  $SB/bin/srv_start.sh $SB2/envs/new $V/rep1 $V/logs/rep1-diff.log http://localhost:9002/ping -- run --env prod --backend-only --backend-port 9002
(same for rep2 on 9003 with $KEYB)
APPDIR=$V $V/drivers/start_bg.sh $V/logs/proxy-diff.log http://127.0.0.1:4000/ -- $SB2/envs/deploy_gaps_a2-uv/bin/python -I \
  $V/drivers/rr_proxy.py --port 4000 --static $V/fe/.web/build/client --up http://127.0.0.1:9002 --up http://127.0.0.1:9003
cd $V/drivers && NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python d_storm.py http://localhost:4000/ 8 --reloads 1   # and 2
```
| run | session POSTs / sockets in the 8 s idle window | tokens seen | count after inc+reloads / after_inc | console |
|---|---|---|---|---|
| a2, KEYA vs KEYB, strict RR, reloads 1 | 784 / 864 | 8 | 0 / 0 (inc lost) | empty |
| a2, KEYA vs KEYB, strict RR, reloads 2 | 795 / 877 | 8 | 0 / 0 (inc lost) | empty |
| a2 rolling rotation (rep1 `KEYB,KEYA`, rep2 `KEYA`), RR, reloads 1 | 771 / 852 | 8 | 0 / 0 | empty |
| a2 rolling rotation, RR, reloads 2 | 0 / 0 (phase landed quiet) | 1 | 0 / 1 (state lost, no loop) | empty |
| a1 control (ctrl-0.12.0a1 replicas + a1 export), RR, reloads 1 / 2 | 785 / 865, then 0 / 0 | 8 / 1 | 0 / 0, then 0 / 1 | empty |
| a2, KEYA vs KEYB, **uniform random** balancer (`rr_proxy_v.py --random`), reloads 1/2/3 | 0, 0, 1 (11 POSTs / 13 sockets across all 3 runs incl. reloads) | 1 | 1, 0, 0 (2 of 3 runs lost state) | empty |
| a2 **two-phase order**: rep1 `KEYA,KEYB` (old key still first), rep2 `KEYA`, RR, reloads 1/2 | 0 / 0 | 1 | 1 / 2 (kept) | empty |
Server logs: one `Warning: Unrecognized session signing key. Backend instances may be using different REFLEX_SECRET_KEY values.` per replica, then silence
(`verify/a2-diffkeys-server-warnings.txt`). Proxy log (`verify/proxy-diffkeys-loop-excerpt.txt`): `WS -> 9003 open`, `POST /_reflex/session -> 9002 200`, `WS -> 9003 closed`, every ~10 ms.
- Not an environment artifact: no proxy env on the servers, same host name throughout, prod mode, a1 reproduces identically.
- Narrowing: the sustained tight loop needs a balancer that deterministically alternates the socket and the POST between two replicas
  (strict per-request round robin with little other traffic, e.g. nginx's default `upstream` round robin for a low-traffic app). With a uniform random
  balancer the loop ends within a few cycles (p(continue) ~ 1/4 per cycle) and what remains is the documented consequence (state resets on reload).
- The rolling-rotation case is the documented procedure (sessions.md "Changing the key" step 1: `new,old`, "Restart every backend"); during the
  restart window, replicas on the old ring cannot verify cookies the new replicas sign. Adding the new key in SECOND position (verify-only) on every
  replica, then promoting it, avoids the mixed state entirely (last table row), so the guide could prescribe a two-phase rotation.
- Root cause: `packages/reflex-frontend/src/utils/state.js` (v0.12.0a2) lines 1917-1938: after a successful exchange, `getToken() !== previousToken`
  -> `currentSocket.disconnect(); await currentSocket.reconnect();` with no backoff / loop cap; combined with `reflex/session_middleware.py`
  `session_endpoint` line 371: `session = request.scope.get("reflex.session")` wins over the payload credential, so a replica whose key verifies the
  cookie answers 200 with ITS client token while ignoring the socket replica's credential.
- Regression class: new-feature (0.11.0 has no signing keys / exchange; the reporter's 0.11 baseline stands; not re-run by the verifier).

### Issue B (TLS-terminating proxy, no api_url/deploy_url -> session exchange 403): CONFIRMED, regression vs 0.11.0 confirmed, severity medium kept
```
openssl req -x509 -newkey rsa:2048 -nodes -keyout $V/certs/key.pem -out $V/certs/cert.pem -days 2 -subj /CN=localhost -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
(cd $V/tlsfe && REFLEX_API_URL=https://127.0.0.1:4005 $SB2/envs/new/bin/reflex export --frontend-only --no-zip)   # prev: $V/prevtlsfe, a1: $V/ctrltlsfe
REFLEX_TRUSTED_PROXY_HOPS=1 REFLEX_SECRET_KEY=$KEYA REFLEX_REDIS_URL=redis://localhost:9019/4 GRANIAN_WORKERS=1 \
  $SB/bin/srv_start.sh $SB2/envs/new $V/tlsbe $V/logs/tls-be-hops1.log http://localhost:9005/ping -- run --env prod --backend-only --backend-port 9005
APPDIR=$V $V/drivers/start_bg.sh $V/logs/tls-proxy-hops1.log https://127.0.0.1:4005/ -- $SB2/envs/deploy_gaps_a2-uv/bin/python -I \
  $V/drivers/rr_proxy.py --port 4005 --tls $V/certs/cert.pem $V/certs/key.pem --static $V/tlsfe/.web/build/client --up http://127.0.0.1:9005
cd $V/drivers && NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python d_storm.py https://127.0.0.1:4005/ 4 --reloads 2 --ignore-cert
```
| backend | result |
|---|---|
| a2, hops 1, no api_url/deploy_url | `POST /_reflex/session` 403 on every load; console `Session request failed: 403. The backend does not trust the origin https://127.0.0.1:4005; add it to deploy_url or cors_allowed_origins ...`; count 0 after inc + 2 reloads; events work (`verify/tls-noapiurl-a2-hops1.txt`) |
| a2, hops 0 | identical (`verify/tls-variants-a2.txt`) |
| a2, `REFLEX_DEPLOY_URL=https://127.0.0.1:4005` | state kept (1, then 2), no console errors |
| a2, `REFLEX_API_URL=https://127.0.0.1:4005` on the backend (sessions.md advice) | state kept, no console errors |
| a1 control, hops 1 | identical 403 + console message, count 0 (`verify/tls-noapiurl-ctrl-a1.txt`) |
| **0.11.0** (own 0.11 export + 0.11 backend, same proxy) | state kept across both reloads (1, then 2 after inc), no console errors (`verify/tls-noapiurl-prev.txt`) -> regression for this shape |
- Root cause: `reflex/session_middleware.py:316` (v0.12.0a2) `if page.scheme != request.url.scheme or hostname != request.url.hostname: return False`.
  Behind TLS termination granian reports scheme `http`, and `_trusted_origin` never consults the trusted `X-Forwarded-Proto` (hops=1 does not help).
  The websocket check in the same release deliberately accepts this: `reflex/app.py:709` `_origin_matches_request` docstring "An https origin matches a
  request that arrived over plain http, since a TLS-terminating proxy need not send X-Forwarded-Proto". The two origin checks disagree; the socket
  connects while the exchange is refused.
- Docs conflict: self-hosting.md "API URL" (single-port behind a TLS-terminating proxy "needs no api_url configuration at all") vs sessions.md
  "Set api_url to the public backend URL, including when TLS terminates at a reverse proxy". The failure is loud (console names the fix), so medium.
- Not an environment artifact: the emulation (static build pointed at the page's own https origin, Host kept) is what the port-dropping rewrite
  produces on :443. Uvicorn (proxy_headers on by default for 127.0.0.1) would rewrite the scheme to https; `reflex run`'s default server granian does not.

### Issue C (ASGI-server workers compile concurrently into .web/reflex.lock): RECLASSIFIED as pre-existing (0.11.0 has it too); severity medium
```
$V/drivers/lockrace_v.sh $SB2/envs/deploy_gaps_a2-uv uvicorn a2uv{1,2,3} 60          # a2, 3 workers, 3 fresh exports
$V/drivers/restarts_v.sh $SB2/envs/deploy_gaps_a2-uv $V/lockrace-a2uv1 a2w4 6 15 4     # a2, 6 starts x 4 workers, same dir
# original sequence: granian --interface asgi --factory --workers 3 (dev env, port 9010, 45 s) in $V/lockrace-a2uv2, then
$V/drivers/restarts_v.sh $SB2/envs/deploy_gaps_a2-uv $V/lockrace-a2uv2 a2seq 3 20 3
$V/drivers/lockrace_v.sh $SB2/envs/verify_deploy_gaps_a2-prevuv uvicorn prevuv{1,2} 60  # 0.11.0 + uvicorn
```
- a2: 1 of 12 uvicorn starts had a worker die with `FileNotFoundError: [Errno 2] No such file or directory: '.web/app/_document.js'` in
  `purge_web_pages_dir` (uvicorn respawned it, /ping 200) (`verify/a2-uvicorn-document-js-excerpt.txt`, start 3 of `verify/restarts-a2-after-granian-dev.txt`).
  The granian-dev-then-uvicorn-prod sequence did NOT truncate `reflex.lock/bun.lock` here (86869 bytes, md5 unchanged in every run). No lockfile errors on a2.
- **0.11.0 + uvicorn --workers 3: 1 of 2 starts** hit `Failed to read .../reflex.lock/package.json: Expecting value: line 1 column 1 (char 0); treating it as
  empty.` -> `The persisted lockfile is out of sync with the recovered package.json. Delete the [bold].../reflex.lock[/bold] directory ...` (the same raw
  rich markup) -> `Child process [...] died` (`verify/prev-0.11.0-uvicorn-lockrace-excerpt.txt`, `verify/lockrace-prev-uvicorn.txt`). So the race, the
  message and its unrendered markup all predate 0.12; the reporter's "0.11 has no frozen-lockfile install" basis came from granian-only 0.11 runs.
- Root cause: `reflex/app.py:1346-1366` (v0.12.0a2) `App.__call__` runs `self._compile(...)` (frontend package install at `app.py:2145`) in every worker;
  only `reflex run` sets `REFLEX_SKIP_COMPILE=true` for its workers (`reflex/utils/exec.py:1072`, `reflex/reflex.py:1141`). The docs mention "a backend
  started another way, such as by an ASGI server with several workers" (sessions.md, self-hosting.md) but give no command and no warning to export
  `REFLEX_SKIP_COMPILE`/pre-compile.
- The 0-byte committed `bun.lock` + permanent crash loop remains a single observation by the reporter (not reproduced in 15 verifier starts).
