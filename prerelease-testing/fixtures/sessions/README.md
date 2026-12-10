# sessions: the 0.12 session / proxy gate

The gate that held the 0.12.0 final: the browser-session middleware (`/_reflex/session`, the `__Host-` and plain
session cookies, Origin trust, `trusted_proxy_hops`) driven through **real nginx 1.24 and Caddy 2.6.2** on TLS, through
replicas behind a strict round-robin proxy, and over plain HTTP on localhost / 127.0.0.1 / a LAN address. Adapted from
the 0.12.0a4 / a5 re-gate; every check here found or held a release blocker in 0.12 (FINDING-020, -021, -041, the
#8186 fixation guard, #8210 clock leeway).

Re-verifies (see `../REGISTRY.md`, re-verify rows 18-23): SESS-01, SESS-09 (cookie matrix), SESS-06, SESS-16 (proxy
shapes, Host rewriting + X-Forwarded-Host, fixation), SESS-05 (replicas with different keys), SESS-22 (clock skew),
SESS-03, SESS-07 (`app.modify_state` from threads, `threads/`), plus the #8180-#8183 / #8185 fixes (`fixapp/`).

## Files

| file | what |
|---|---|
| `setup.sh` | stages everything into `$W` (`$SB/apps/sessions`): venvs (`SPEC_<label>` builds a missing one), the `rr` venv (aiohttp) and `driver` venv, a self-signed cert for 127.0.0.42/.43 and `*.qa.test`, per-label copies of the apps, Redis on 8799, then per label the static exports (`drivers/export.sh`: default, split hosts, `backend_path=/api`, the round-robin variant) and the proxy configs (`drivers/setup_px.sh`) |
| `run_gate.sh` | runs the checks below for each label in `$LABELS`; per-label summaries in `$W/out/<label>/`, per-check driver output in `$W/out/` |
| `lib.sh` | `be_def` / `be_up` / `be_stop` / `be_restart` (each backend a re-runnable script in `$W/run/`, logs `$W/logs/<name>.<n>.log`), nginx and Caddy up/down, `run_px` (backend + proxy + `v_drive.py`), the rr proxy |
| `bin/start_bg.sh`, `srv_start.sh`, `srv_stop.sh` | start a command in its own session and wait for a URL; stop a session (TERM, then KILL) |
| `app/` (`sessapp`) | counter, upload (`hello.txt:6`), background ticks, `/other`, a Starlette `api_transformer` route `/api/ctxinfo` that echoes the session the backend sees; `QA_MAX_AGE` / `QA_TTL` / `QA_REFRESH` set the session config |
| `fixapp/` | the #8180-#8183 / #8185 page: hostile upload names, `rx.redirect` / `rx.download` script urls, SharedState pushes old and new style, `rx.html` / `rx.markdown` sanitizing |
| `evil/evil.html` | the attacker page on 127.0.0.43 (fixation attempt) |
| `skew/sitecustomize.py` | shifts `time.time()` by `QA_SKEW` seconds (replica 2 in `g_skew.sh`) |
| `drivers/v_drive.py` | one page URL in Chromium: 3 clicks, Set-Cookie (CDP), jar, upload, reload / nav / back, a second tab, a second context, and with `--restart` a backend restart (same token, count kept, inc, reload) |
| `drivers/g_probes.sh` | curl probes through nginx: session POST (`401` = origin trusted then the forged credential refused, `403` = origin refused) and websocket upgrade (`101` / `403`) per Origin / `X-Forwarded-Host` / `Sec-Fetch-Site`, for hops 0 and 1, pass-through and Host-rewriting nginx |
| `drivers/g_browser.sh` | G1: FINDING-041 shapes (nginx and Caddy rewriting Host, hops 0 / 1, `deploy_url`); G2: the cross-site fixation attempt (`g2_xsite.py`) with and without `cors_allowed_origins="*"` |
| `drivers/g_shapes.sh` | G4: FINDING-021 shapes: the docker-example production-compose Caddyfile **of the tag** (hops 0 and 1), nginx with only the self-hosting doc's headers, split hosts (`app.qa.test` / `api.qa.test`), `backend_path=/api` |
| `drivers/g_fixes.sh` | G7 / G8 on `fixapp` (`g7_fix.py`, `g8_san.py`): upload names, script urls, SharedState pushes, debug endpoints, `rx.html` / `rx.markdown` sanitizing |
| `drivers/g_020.sh` | G6: FINDING-020 loop count: two `--backend-only` replicas with different keys behind `rr_proxy.py` (3760, strict per-request round robin), `d_gate1.py` counts session POSTs, socket opens and lost clicks over a 60 s idle window |
| `drivers/g_cookie.sh` | G5: plain-HTTP cookie matrix (`d_cookie_matrix.py`): dev and prod single port, pages on localhost / 127.0.0.1 / `$LAN` |
| `drivers/g_skew.sh` | two replicas with the same key and shared Redis, replica 2's clock shifted by -5 / -30 / -90 s |
| `threads/repro.py` | in-process: `app.modify_state` from lifespan, `to_thread`, plain threads, executors and pool workers, with and without a session (CPython 3.14 / 3.14t; FINDING-023) |
| `expected/` | the 0.12.0 outputs of every check (label `new`), to diff a new run against |

## Run

Needs root (nginx and Caddy bind 127.0.0.42:443 / 127.0.0.43:443), `nginx`, `caddy`, `redis-server`, `openssl`, `uv`,
Chromium at `/opt/pw-browsers/chromium`, and a non-loopback address for the LAN column (`hostname -I`; override `LAN`).

```bash
export SB=<scratch>
LABELS=new SPEC_new='reflex==0.13.0' bash setup.sh     # a minute or two, mostly the four exports per label
LABELS=new bash run_gate.sh                            # about 13 minutes a label (f020 idles 2 x 60 s)
LABELS=new bash run_gate.sh probes browser             # or any subset: probes browser shapes fixes f020 cookie skew
diff <(sed 's/_new/_L/g' expected/browser-0.12.0.txt) <(sed 's/_new/_L/g' $SB/apps/sessions/out/new/browser.txt)
```

Add a control label (`LABELS="new prev"`, `SPEC_prev='reflex==0.12.0'`) to see a difference against the previous final
in the same run. Each label gets its own Redis db; the docker-example Caddyfile comes from `v<version>` in
`$REFLEX_REPO` (default `/home/user/reflex`, tags fetched by `setup.sh`), or `GREF_<label>`.

`threads/repro.py` runs on its own (3.14 venvs from `uv python install 3.14 3.14t`):

```bash
$SB/envs/th-314/bin/python -I -X thread_inherit_context=0 threads/repro.py
$SB/envs/th-314/bin/python -I -X thread_inherit_context=1 threads/repro.py
$SB/envs/th-314t/bin/python -I threads/repro.py
```

Ports: backend-only 8780, single port 8781, cookie matrix 3740 / 3742 / 8740, replicas 8762 / 8763 behind 3760,
Redis 8799.

## Expected (0.12.0, re-run 2026-12-10; `expected/`)

Every check gave the same result on the 0.12.0 final as on 0.12.0a5 (diffed after normalizing labels, the LAN address,
blob ids and timings); the one new line is a shutdown panic noted below.

- **probes** (`expected/probes-0.12.0.txt`, the same table as on a5): a session POST from a cross-site Origin
  gets 403 in every shape, except where the request also claims `Sec-Fetch-Site: same-origin` and carries the
  attacker host as `X-Forwarded-Host` through a pass-through proxy with hops 1 (401: trusted origin, forged credential
  refused); a browser never sends that combination cross-site, which G2 shows. Behind the Host-rewriting nginx, hops 0
  refuses even the own origin (403, websocket 403) and hops 1 trusts it only with `Sec-Fetch-Site: same-origin`. The
  websocket refuses `null` everywhere and `evil.example` everywhere except with a matching client `X-Forwarded-Host`
  through the pass-through proxy at hops 1, and accepts a missing Origin.
- **browser**: G1a nginx `X-Forwarded-Host` hops 1 and G1b Caddy Host rewrite: count 3, upload 200, reload / nav /
  back 3, second tab and second context fresh, restart keeps the token and the count (G1a). G1c hops 0: the websocket
  is refused (count 0) with the `trusted_proxy_hops` hint in the log. G1d with `deploy_url`: passes. G2: the
  fixation attempt from 127.0.0.43 gets 403 under `cors_allowed_origins="*"` and a failed preflight (405) without it;
  no cookie is planted.
- **shapes**: G4a-e (the v0.12.0 compose Caddyfile with hops 0 and 1, nginx with the self-hosting doc's headers,
  split hosts, `backend_path=/api`): all pass, restarts included.
- **fixes**: hostile upload names land as `_CON.txt`, `_NUL`, `ctl_x.txt`, `evil.txt`; `javascript:` / `vbscript:` /
  `data:` redirects and non-concatenated upload-url downloads are blocked with their console messages; SharedState
  pushes reach both members (old-style token: `n` 100, the orphan of STATE-43); `/_all_routes`, `/_active_connections`,
  `/_clone_state` 404 (also with `REFLEX_ADD_ALL_ROUTES_ENDPOINT=1`); listing `rx.plugins._ScreenshotPlugin` fails at
  startup with `AttributeError`; `rx.html` / `rx.markdown` state payloads are sanitized, `sanitize=False` and literal
  payloads run (React error #231 for the literal `onerror` string is expected).
- **f020**: replicas with different keys: 2 session POSTs and 0 socket opens per tab in the first 8 s and in the 60 s
  idle window, 0 of 5 clicks lost; reload lands on a fresh session (count 0, the other replica's key; expected with
  different keys); totals 8 / 10 session POSTs (one 401) for 1 / 2 reloads; proxy log 18 session POSTs, 16 socket opens.
- **cookie**: localhost and 127.0.0.1 keep both cookies (`__Host-` partitioned + plain `SameSite=Lax`); the LAN page
  gets only the plain cookie (Chromium blocks `__Host-` over http: `InvalidPrefix`) and the backend logs the not-Secure
  warning once; every case count 3, upload 200, reload / nav / back 3, new tab 0 → 1, in dev and prod.
- **skew**: -5 s and -30 s keep state (token same, count 6); -90 s loses state on reload with one 401 and one warning
  "Rejected a session credential issued 90 seconds ahead of this backend's ...".
- **threads** (`expected/threads-0.12.0.txt`): identical on 3.14 with `thread_inherit_context=0` and `=1` and on
  3.14t: lifespan `to_thread` / `create_task` and request-side `to_thread` / `copy_context()` threads run; plain
  threads, executor and pool workers are rejected with `SessionAuthorizationError`.

Known noise: once in the run, granian 2.8.10 printed `thread 'tokio-rt-worker' panicked ... Cannot drop pointer into
Python heap without the thread being attached` while a backend was being stopped for a restart (G4c). The server was
already shutting down and came back normally; not seen on a5 (granian 2.8.9).
