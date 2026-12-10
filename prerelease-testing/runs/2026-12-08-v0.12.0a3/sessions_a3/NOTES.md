# sessions_a3 — reflex 0.12.0a3 gate pass: FINDING-023 (gate 1), session regression sweep (gate 2), #8165 adversarial (2026-12-08)

Written incrementally. Paths:
```
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa
W=$SB/apps/sessions_a3            # work dir (apps, drivers, logs, out)
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a3/sessions_a3
A2=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/sessions_a2
NEW=$SB/envs/new (0.12.0a3, CPython 3.12)  CTRL=$SB/envs/ctrl-0.12.0a2  PREV=$SB/envs/prev (0.11.0)
DRV=$SB/envs/driver/bin/python
IP=192.0.2.2  (hostname -I)
KEY=qa-$(printf 'cd%.0s' $(seq 32))   # qa- + 64 hex, test-only
```
Ports: FE 3140-3159, BE 8140-8159, Redis 8159, loopback 127.0.0.20 for 80/443. Chromium /opt/pw-browsers/chromium only.
Copied from `$A2`: `apps/*` -> `$W/`, `drivers/*` -> `$W/drivers/`, `verify/f008_curl.sh` -> `$W/drivers/f008_curl_v.sh`,
`verify/drive_entgrid_v.py` -> `$W/drivers/`, `/mnt/project-files/qa-0.12.0a2/fix-f023/repro.py` -> `$W/drivers/f023_repro.py`.
Venv guard in the apps/drivers changed from `"/a2/envs/"` to `os.environ.get("QA_VENV", "/qa/envs/") in rx.__file__`
(set `QA_VENV=/qa/envs/<name>/` per run, so a run that imports the checkout or another venv fails).

## Own venvs (cwd $SB, `uv --no-config`, `--prerelease=allow --only-binary :all:`, all wheels available, no sdist needed)
```
uv --no-config venv $SB/envs/sessions_a3-py314t-a3 --python 3.14t     # likewise -py314t-a2 (3.14t), -py314-a3 / -py314-a2 (3.14)
uv --no-config pip install --python $SB/envs/sessions_a3-py314t-a3/bin/python --prerelease=allow --only-binary :all: \
   'reflex[db]==0.12.0a3' 'reflex-base==0.12.0a3' 'pydantic<2.15' 'granian==2.8.10' 'redis==8.2.1b2'   # a2: ==0.12.0a2 both
```
CPython 3.14.6 (uv-managed). 3.14t: `Py_GIL_DISABLED=1`, `sys.flags.thread_inherit_context=1`; 3.14: 0/0 unless
`PYTHON_THREAD_INHERIT_CONTEXT=1` or `-X thread_inherit_context=1`. Siblings = the a1-train set, same as `$NEW`.
CPython 3.14 `threading.Thread.start` (not `__init__`) captures `copy_context()` when the flag is set, so a3's
replacement of `Thread.start` is the right hook; `ThreadPoolExecutor` 3.14 runs work items in the worker's own context.

## A. Gate 1 — FINDING-023 (#8170)

### A.1 In-process attack matrix (`drivers/f023_matrix.py`, extends fix-f023/repro.py) — a3 HOLDS on every inherit build
```
cd $W/run    # neutral dir
QA_VENV=/qa/envs/<venv>/ $SB/envs/<venv>/bin/python [-X thread_inherit_context=0|1] $W/drivers/f023_matrix.py
# venvs/flags run: new(3.12 a3), ctrl-0.12.0a2(3.12 a2), sessions_a3-py314t-a2, -py314t-a3 (also -X thread_inherit_context=0),
# -py314-a2 / -py314-a3 with -X thread_inherit_context=1 and =0, and -py314-a3 with PYTHON_THREAD_INHERIT_CONTEXT=1
```
Each "request" = a fresh task context with an EventContext carrying session A, B or none (as SessionMiddleware sets it) plus a
user ContextVar (request id) and an otel-like ContextVar. Full table: `evidence/f023-matrix-table.txt`, raw JSON `evidence/f023-matrix-*.json`.
- Positive control: a2 on 3.14t and on 3.14 + `-X thread_inherit_context=1` returns `ok` for 14 cases that 3.12 rejects:
  lifespan plain thread / Timer (SYSTEM), no-session default executor whose worker a lifespan `to_thread` made (B's token),
  pool worker made in A's request then used by A / B / no session (A's token), plain thread, Timer, thread-from-thread,
  thread -> `call_soon_threadsafe`, default worker made by A's `to_thread` or A's `run_in_executor` then reused by B or no session.
- a3 on 3.14t, on 3.14 `-X thread_inherit_context=1`, and on 3.14 `PYTHON_THREAD_INHERIT_CONTEXT=1`: every L*/R* case is
  IDENTICAL to a3 on 3.12 (scripted diff: 0 differences). `threading.Thread.start` is replaced
  (`_start_thread_without_event_context`) only where the flag is 1; on 3.12, and on 3.14 / 3.14t with the flag 0, it is the
  original `Thread.start` (identity check against the object captured before `import reflex`).
- Documented-to-keep paths keep the caller's OWN session and never another's, on every build: `asyncio.to_thread` A->A ok,
  B with A's token rejected, B->B ok; `Thread(context=copy_context())` A->A ok, B with A's token rejected; ctx.run in a thread ok;
  `anyio.to_thread.run_sync` A->A ok, B (worker reused) with A's token rejected; `Thread(context=copy)` -> `call_soon_threadsafe` ok
  (the callback runs in the thread's explicit copy). A plain thread started INSIDE a `Thread(context=copy)` thread: rejected on a3
  (3.14 flag on), a2 3.14t ok — consistent with the docs ("a thread that starts during a request ... has no session").
- Adjacent behavior (user/otel contextvars): on a3 3.14t / inherit=1, a plain thread, a Timer, a nested thread and a pool worker
  made in A's request all see `rid-A` and the otel-like value, and NO EventContext (`ev=n`); a2 there saw the same values plus the
  EventContext. With no EventContext set, the original start path runs (values inherited). On 3.12 threads see nothing (stdlib,
  unchanged). `to_thread` sees everything incl. the EventContext on every build. So #8170 removes exactly the EventContext.
- Note (stdlib behavior, not reflex): a pool worker keeps the contextvars of the request that created it for its whole life
  (`U2b`: B's work item in a worker made by A's request sees `rid-A`) — on 3.14 inherit builds only; same on a2 and a3.

### A.2 Server-level re-run of the original repro (prod, `reflex run --env prod`, 1 granian worker) — FIXED
App: `apps/sessapp` (a2 sessapp + a3 probe routes `/api/a3probe?how=`, `/api/sync_route`; see below), one copy per venv in
`$W/t/<venv>/sessapp`. Driver `drivers/f023_server.sh <backend> lifespan_first|a_first` (curl; jars in `$JD`). FRESH server per scenario:
```
KEY=qa-cdcd...cd (64 hex); v=py314t-a2   # then py314t-a3; py314-a2 / py314-a3 with PYTHON_THREAD_INHERIT_CONTEXT=1 in the SERVER env
cd $W/t/$v/sessapp && [PYTHON_THREAD_INHERIT_CONTEXT=1] QA_VENV=/qa/envs/sessions_a3-$v/ GRANIAN_WORKERS=1 REFLEX_SECRET_KEY=$KEY \
  REFLEX_API_URL=http://localhost:3140 $SB/bin/srv_start.sh $SB/envs/sessions_a3-$v $W/t/$v/sessapp $W/logs/f023-$v-prod-<sc>.log \
  http://localhost:3140/ -- run --env prod --frontend-port 3140 --backend-port 3140
cd $W/run && JD=$W/run/jars-$v-<sc> bash $W/drivers/f023_server.sh http://localhost:3140 <sc>     # sc = lifespan_first | a_first
$SB/bin/srv_stop.sh <PGID>
```
`lifespan_first` = fix-f023 17-step sequence (+ call_soon, webhook, ctrl): lifespan `to_thread` creates the default executor's first worker.
`a_first` = session A's request creates the first default worker, then the #8170 attack list: executor reuse (no cookie / B cookie),
`threading.Timer`, thread-from-thread, thread-from-thread -> `call_soon_threadsafe`, plain thread inside `Thread(context=copy_context())`,
module-level `ThreadPoolExecutor` whose worker A's request creates then reused by B / no cookie, keep-session paths (`asyncio.to_thread`,
`Thread(context=copy_context())`, `anyio.to_thread.run_sync`, a sync Starlette endpoint) with own token and with the other session's
token, and what a thread sees of a user ContextVar + a `logging.Filter` that stamps it (`ctx*`). Evidence `evidence/f023-srv-*.txt`.

| case | a2 3.14t (control) | a3 3.14t | a2 3.14 inherit=1 (control) | a3 3.14 inherit=1 |
|---|---|---|---|---|
| `Thread.start` | `threading.Thread.start` | `reflex_base.event.context._start_thread_without_event_context` | original | replaced |
| 2 executor token=B NO cookie (worker from lifespan to_thread) | **ok:true (SYSTEM)** | No session authorizes | **ok:true** | No session authorizes |
| 3/5 executor B-token+A-cookie / A-token+B-cookie | **ok:true** | refused | **ok:true** | refused |
| 7 thread, 13 lifespan thread, 14 pool pass=none, 18 call_soon | **ok:true** | refused | **ok:true** | refused |
| a1-a3 executor worker made in A's request, reused (A / none / B) | **ok:true x3** | refused x3 | **ok:true x3** | refused x3 |
| a5 Timer / nested thread / call_soon nested / thread in ctx-param thread | **ok:true** | refused | **ok:true** | refused |
| a6 module-level pool worker made in A, then A / B / none | **ok:true x3** | refused x3 | **ok:true x3** | refused x3 |
| to_thread, Thread(context=copy), anyio, sync route: own token | ok | ok | ok | ok |
| same with the OTHER session's token | refused | refused | refused | refused |
| 8 thread_ctxcopy, 9 to_thread, 10 create_task, 11/12 lifespan direct/create_task, 1 lifespan to_thread, 15/16 pool session/system, 17 direct | ok | ok | ok | ok |
| ctrl: direct poke without cookie / with the other cookie | 403 | 403 | 403 | 403 |
| `ctx` thread/Timer/nested/pool sees user var + log filter rid | rid-A + EventContext (session A) | rid-A, NO EventContext | rid-A + EventContext | rid-A, NO EventContext |

- a3 refusal message (exact): `No session authorizes this client token: the code runs outside any request or event, such as in a plain
  thread or an executor, or its request has no valid session cookie. Pass the session that owns the client token as session_token, or
  SessionToken.SYSTEM for trusted server-side work.` Other-session case: `The session does not authorize this client token.`
- a2 control `ctx_pool` from B's cookie reports session A (`3288ce5c`): the module-level pool worker carries A's session for life. a3: `session: null`.
- Server logs clean on every run (only the `disable_plugins` / Radix deprecation lines and granian's `free-threaded Python support is experimental!`).
- Dev (GIL 3.14, `PYTHON_THREAD_INHERIT_CONTEXT=1`, FE 3141 / BE 8141, `lifespan_first` against :8141): identical to prod a3 (`evidence/f023-srv-py314-a3-inherit1-dev-lifespan_first.txt`).
- Dev on 3.14t still does not start, as in a2: `granian.errors.ConfigurationError: reload` after `[ERROR] The changes reloader is not
  supported on the free-threaded build` (granian limitation, a 30-line traceback; unchanged a2 -> a3; prod works).

### A.3 3.14t prod + Redis + GRANIAN_WORKERS=3 (not covered in a2) — fix holds; pre-existing multi-loop errors (anomaly)
```
redis-server --port 8159 --bind 127.0.0.1 --save '' --appendonly no      # own process group
... same start line with GRANIAN_WORKERS=3 REFLEX_REDIS_URL=redis://127.0.0.1:8159/0; driver run 3x lifespan_first + 2x a_first
```
- a3: no bypass case ever returned ok:true (all REJ). a2 control: bypass cases ok:true on some runs (e.g. `2 executor token=B NO cookie OK 1`,
  `a3 executor token=A cookie=B OK 1`).
- ANOMALY (pre-existing, same on 0.11.0): on free-threaded builds granian runs workers as THREADS of one process (`granian/server/mt.py`
  `WorkerThread`, each with its own event loop), and reflex's one Redis client is shared across those loops. Legit requests then fail
  intermittently: `RuntimeError: Task ... got Future <Future pending> attached to a different loop`, logged as `Redis error getting token
  owner: ...`, `Exception in callback _SelectorSocketTransport._read_ready() ... TypeError: 'NoneType' object is not callable`, and a
  traceback at shutdown in `reflex/istate/manager/redis.py:1437 close`. In the curl run ~1/3-2/3 of LEGIT API-route state accesses
  (direct poke with the owner cookie, lifespan direct, to_thread) failed with that RuntimeError on both a2 and a3. A Chromium pass
  (`d_cookie_matrix.py`: count 3, reload/nav/back 3, upload 200) still passed on a3 AND on 0.11.0 3.14t (`$SB/envs/sessions_a3-py314t-prev`,
  reflex 0.11.0 + own-era siblings), both logging 4x `different loop` + 1 traceback (`evidence/ft-redis3-*`). Not a regression; free-threaded
  multi-worker + Redis is unusable for API routes that touch state on every version tried.

### A.4 FINDING-008 stays fixed on standard CPython 3.12 (a3 `$NEW`, dev FE 3140 / BE 8140)
```
cd $W/t/new/sessapp && QA_VENV=/qa/envs/new/ REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $NEW $W/t/new/sessapp $W/logs/f008-new-dev.log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140 --loglevel debug
cd $W/run && JAR=$W/run/f008-new.jar bash $W/drivers/f008_curl_v.sh http://localhost:8140
cd $W/drivers && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $DRV d_bg_exec.py http://localhost:3140/
```
- Identical to the a2 verifier's `verify/f008-a2-dev-verify.txt` after normalizing ids/paths (scripted diff: only the traceback path and
  `context.py` line 260 -> 263 differ): webhook thread default, executor / thread / call_soon (with or without cookie), lifespan thread,
  pool pass=none raise the long `No session authorizes ...`; SYSTEM, owner, lifespan direct/create_task/to_thread, api_transformer
  lifespan, create_task/to_thread/thread_ctxcopy WITH cookie, pool session/system work (`evidence/f008-new-dev.txt`).
  bg handlers: `bg_exec-ok`, `bg_exec_inner-ERR SessionAuthorizationError ...`, `bg_exec_inner_session-ok`, console clean (`evidence/bg-new-dev.txt`).
- `/api/a3probe?how=start_impl` on 3.12: `{"Thread.start":"Thread.start","module":"threading","inherit_flag":null}` (untouched).
- #8156 worker script: see B.3 (prod + Redis).

## C. #8165 / #8166 adversarial

### C.1 Session-exchange trust decisions, curl straight to a plain-HTTP prod backend (`drivers/c8165.sh`)
```
cd $W/t/<venv>/sessapp && QA_VENV=/qa/envs/<venv>/ GRANIAN_WORKERS=1 [REFLEX_TRUSTED_PROXY_HOPS=1] REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=http://localhost:3142 \
  $SB/bin/srv_start.sh $SB/envs/<venv> $W/t/<venv>/sessapp $W/logs/c8165-<label>.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142
bash $W/drivers/c8165.sh http://localhost:3142 3142
```
POST `/_reflex/session` `{"session_token":"qa-garbage"}` without cookie: 403 `Session exchange requires a trusted Origin.` = untrusted,
401 `Invalid or expired session token.` = trusted. Table `evidence/c8165-table.txt` (a2 prod / a3 prod hops 0 / a3 prod hops 1):
- a3 newly trusts (a2 refused): `https://localhost:3142` (same host+port), `HTTPS://LOCALHOST:3142`, `https://evil@localhost:3142`,
  `https://localhost:3142/path`, `https://<H>:3142` with `Host: <H>:3142`, `https://<H>` with `Host: <H>` (port-less Host -> 443 on
  both sides), `https://public.example:443` / `Host: public.example:443`.
- Still refused in prod (as intended): https on another port (`https://localhost:9999`, `:3143`), `https://localhost` (443) vs a :3142
  request, another host name (`https://127.0.0.1:3142` to localhost), `https://localhost:3142.evil.example`, `wss://`, `ftp://`, `null`,
  no Origin, `https://public.example` vs `Host: public.example:80`.
- `REFLEX_TRUSTED_PROXY_HOPS` 0 vs 1: identical. The exchange ignores `X-Forwarded-Proto` (https Origin + `XFP: http` -> trusted;
  `XFP: https` changes nothing) and `X-Forwarded-Host` (`https://localhost` + trusted `XFH: localhost` -> still 403), while the event
  socket check (`reflex/app.py` `_SocketOriginCheck` / `_origin_matches_request`) honors both and also rejects userinfo / non-canonical
  origins. Inconsistent, but only non-browser clients can send those forms (see C.2), so no finding.
- Real credentials (`drivers/d_grab_credential.py` captures the WS bootstrap credential a real Chromium page would exchange and aborts
  the page's own POST), `evidence/c8165-real-credential-a3-prod.txt`: forged `Origin: https://localhost:3142` -> 200 and ONLY
  `__Host-reflex_session_...; ...; SameSite=None; Secure; Partitioned`; `Origin: http://localhost:3142` -> 200 + both cookies;
  `https://localhost:3143` and `https://localhost` -> 403. Replaying the same credential works again (pre-existing, unrelated).

### C.2 Does the forged https Origin matter? — no fixation / downgrade path (reasoned + tested)
- The exchange turns a credential the CALLER already holds into a cookie returned to the same caller. A non-browser client could
  already present a trusted Origin in a2 (`Origin: http://localhost:3142`, the api_url origin, or any `http://<Host>` matching its own
  Host header), so forging `https://...` adds no capability. A browser cannot forge Origin; an attacker page's fetch carries the
  attacker's origin (untrusted unless it is the app's own host+port in prod).
- The https form sets only the Secure `__Host-` cookie, so it cannot plant a plain cookie: no downgrade. Cookie READING
  (SessionMiddleware) is unchanged a2 -> a3 (diff: only `_trusted_origin` and the new warning), so the a2 planted-cookie fixation
  results (`$A2/NOTES.md` "Downgrade / fixation") still apply.
- DNS rebinding to a plain-HTTP backend (`Host: evil.example:3142` + `Origin: http://evil.example:3142`) was already trusted in a2
  and yields a cookie for evil.example only (the attacker's own jar). The https variant needs TLS against a plain backend: impossible.
- Dev (C.4) trusts an https page on ANY port of the backend's host, as a2 did for http pages: only code already running on the dev
  host can serve such a page.

### C.3 #8166 backend warning for a refused untrusted origin — works; no log injection
- Chromium, prod a3, `REFLEX_CORS_ALLOWED_ORIGINS='*'` (socket accepts any origin, exchange still refuses a wildcard),
  `REFLEX_API_URL=http://127.0.0.20:3142`, page `http://127.0.0.1:3142` (`drivers/d_console.py`; a page on 192.0.2.2 calling a
  127.0.0.x API is blocked by Chromium `net::ERR_BLOCKED_BY_LOCAL_NETWORK_ACCESS_CHECKS`, so both hosts are loopback):
  - a3 console (exact): `Session request failed: 403.` once per page load, nothing else; count 3 -> 0 after reload, no cookie.
    Backend, once: `Warning: Refused a browser session to the page at 'http://127.0.0.1:3142', whose origin the backend does not
    trust, so the page loses its state on every reload. Add the origin to deploy_url or cors_allowed_origins. This warning is logged
    once per worker.`
  - a2 control: console `Session request failed: 403. The backend does not trust the origin http://127.0.0.1:3142; add it to
    deploy_url or cors_allowed_origins to persist the browser session.`; backend silent.
- Dev a3 (FE 3141 / BE 8141, `REFLEX_API_URL=http://127.0.0.1:8141`, page `http://127.0.0.20:3141`): console keeps the full hint
  (same text as a2 dev) AND the backend logs the new warning once (`evidence/untrusted-{new,ctrl-0.12.0a2}-{prod,dev}.txt`).
- Log injection (`drivers/raw_origin.py`, raw socket, fresh 1-worker prod per probe, then a second untrusted origin
  `http://second.example`), `evidence/logwarn-injection.txt`: ESC/ANSI and bare CR -> granian answers 400 before the app (the
  second origin is then the one logged); bare LF and CRLF -> granian splits the header, the Origin is just `http://evil.example`;
  NEL `\x85` -> logged as `'...\x85Warning: injected after NEL'` (repr-escaped, one logical line); TAB -> `\t`; U+2028 sent as UTF-8
  -> latin-1 mojibake, `\x80` escaped; quotes/backslash escaped; a 300-char origin is clipped to 200 chars. Once per worker holds
  (the second origin is never logged after the first). No log-line injection.
- Nit (anomaly, low): `Origin: null` (sandboxed iframe, file:// page) is logged as `Refused a browser session to the page at 'null'
  ... Add the origin to deploy_url or cors_allowed_origins`, but adding `null` there cannot work (`_origin('null')` is dropped from the
  trusted list), so the advice is a dead end for that case.
- Nit (same class as FINDING-028): any client can send one exchange with an untrusted Origin and use up this once-per-worker
  warning (it then names an attacker-chosen origin), hiding a later genuine misconfiguration in that worker's log.

### C.4 Dev: any port (`c8165.sh http://localhost:8140 8140`, a2 vs a3 dev) — `evidence/c8165-dev-table.txt`
Dev trusts every port of the backend's host: a2 for `http://` pages only, a3 for `http://` and `https://` (e.g. `https://localhost:9999`,
`https://localhost` -> 401 on a3, 403 on a2). Other host names stay refused (`https://127.0.0.1:8140` to a localhost backend -> 403).

### C.5 #8165 in a real browser through a TLS-terminating proxy on 127.0.0.20:443 (no api_url) — fixed shape works
```
cd $W/tls && openssl req -x509 -newkey rsa:2048 -nodes -keyout key20.pem -out cert20.pem -days 2 -subj /CN=qa -addext "subjectAltName=IP:127.0.0.20,DNS:localhost"
QA_XFP=none|http|https QA_BIND=127.0.0.20 setsid $DRV -I $W/drivers/tls_proxy3.py 443 3142 $W/tls/cert20.pem $W/tls/key20.pem &   # keeps Host
cd $W/t/<venv>/sessapp && env -u REFLEX_API_URL QA_VENV=/qa/envs/<venv>/ REFLEX_TRUSTED_PROXY_HOPS=<0|1> GRANIAN_WORKERS=1 REFLEX_SECRET_KEY=$KEY \
  $SB/bin/srv_start.sh $SB/envs/<venv> $W/t/<venv>/sessapp $W/logs/tls20-<label>.srv.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142
cd $W/drivers && $DRV d_cookie_matrix.py https://127.0.0.20/ https://127.0.0.20 $W/out/hello.txt --ignore-cert
```
(`tls_proxy3.py` = a2 `tls_proxy.py` + `QA_XFP` to send https / http / no X-Forwarded-Proto and `QA_BIND`.) `evidence/tls20-*.txt`:
- a2 control, no XFP: `403 POST https://127.0.0.20/_reflex/session`, `403 POST .../_upload`, jar empty, after reload 0, console
  `Session request failed: 403. The backend does not trust the origin ...` (FINDING-021 shape reproduces).
- a3, no XFP / trusted `XFP: http` (hops 1) / trusted `XFP: https` (hops 1): count 3 kept on reload / nav / back, upload 200, jar =
  `__Host-reflex_session_4327e90fea3a` (Secure, partitionKey https://127.0.0.20), console clean, no backend warning.

## B. Gate 2 — session regression sweep

### B.1 Cookie matrix (`drivers/d_cookie_matrix.py <page> <backend> $W/out/hello.txt`) — unchanged from a2, all pass
```
# dev (default api_url):  cd $W/t/new/sessapp && QA_VENV=/qa/envs/new/ REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $NEW $W/t/new/sessapp $W/logs/f008-new-dev.log http://localhost:3140/ -- run --frontend-port 3140 --backend-port 8140 --loglevel debug
#   for h in localhost 127.0.0.1 192.0.2.2: $DRV d_cookie_matrix.py http://$h:3140/ http://$h:8140 $W/out/hello.txt
# prod 1 worker:          ... GRANIAN_WORKERS=1 REFLEX_API_URL=http://localhost:3142 ... run --env prod --frontend-port 3142 --backend-port 3142 ; pages http://$h:3142/
# prod + Redis 3 workers: ... GRANIAN_WORKERS=3 REFLEX_REDIS_URL=redis://127.0.0.1:8159/0 REFLEX_API_URL=http://localhost:3142 ... (same pages, LAN 4x)
```
Client env `NO_PROXY=localhost,127.0.0.1,192.0.2.2 no_proxy=...`. Evidence `evidence/matrix-a3-{dev,prod,prod-redis3}-<host>.txt`.
- Every mode x host: count 3, upload `hello.txt:13` (200), state 3 after reload / navigation to /other / back, a new tab starts at 0
  (per-tab state, documented), no bad responses, console only the favicon 404 and `Disconnect websocket on page navigation`.
- `/_reflex/session` Set-Cookie (exact, every mode/host): `__Host-reflex_session_4327e90fea3a=...; Path=/; Max-Age=604800; HttpOnly;
  SameSite=None; Secure; Partitioned` + `reflex_session_4327e90fea3a=...; Path=/; Max-Age=604800; HttpOnly; SameSite=Lax` (the page
  sends an `http://` Origin). Jar: localhost / 127.0.0.1 keep both (partitionKey `http://localhost` / `http://127.0.0.1`); 192.0.2.2
  blocks `__Host-` (`InvalidPrefix`) and keeps the plain one. This is what `sessions.md` @v0.12.0a3 documents (plain cookie on
  plain-HTTP pages, `__Host-` Secure Partitioned otherwise).
- Plain-HTTP warning (`Session cookies for the page at 'http://192.0.2.2:3142' are not Secure ...`): once in dev, once per worker in
  prod (exactly 3 lines with 3 workers). No other warning or traceback.
- Same-origin GET from the LAN page in prod: `/api/ctxinfo` GET -> `{"session":null}`, POST -> the session (unchanged, FINDING-022 mechanism).

### B.2 FINDING-002 / FINDING-008 stay fixed
- FINDING-002: LAN page (dev, prod, prod + Redis 3 workers) keeps state across reload, upload 200 (B.1). Fixed, unchanged.
- FINDING-008: A.4 (3.12 dev), and prod + Redis 3 workers `f008_curl_v.sh http://localhost:3142` identical except `webhook thread
  default: {"pending":true}` (the result dict lives in the worker that ran the thread; `/api/result` hit another worker — test artifact)
  (`evidence/f008-new-prod-redis3.txt`).

### B.3 #8156 worker process on Redis (`drivers/worker_script.py`, cwd = app dir, against the prod + Redis 3-worker server)
```
cd $W/t/new/sessapp && QA_VENV=/qa/envs/new/ REFLEX_REDIS_URL=redis://127.0.0.1:8159/0 REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=http://localhost:3142 $NEW/bin/python $W/drivers/worker_script.py http://localhost:3142
```
`none: SessionAuthorizationError: No session authorizes ...`, `system: OK`, `owner: OK`, `other: The session does not authorize this
client token.`, server reads `count 77` — identical to a2 (`evidence/worker-8156-a3.txt`).

### B.4 Status of FINDING-022 / 026 / 027 / 028 on a3
- FINDING-022 UNCHANGED. Real rxe 0.9.15 grid (`$SB/envs/new-ent`, reflex 0.12.0a3), account stub on 8158:
  ```
  cd $W && QA_FIXTURE_TOKEN=qa-fixture-token QA_ACCOUNT_PORT=8158 QA_ACCOUNT_AUDIT=$W/logs/acct_audit.log setsid $DRV -I /home/user/reflex-testing/prerelease-testing/fixtures/enterprise/account_stub.py > $W/logs/acct_stub.log 2>&1 &
  cd $W/t/new-ent/entgrid && CI=true REFLEX_SECRET_KEY=$KEY REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8158 REFLEX_API_URL=http://192.0.2.2:3146 \
    $SB/bin/srv_start.sh $SB/envs/new-ent $W/t/new-ent/entgrid $W/logs/entgrid-a3-prod-http.log http://localhost:3146/ -- run --env prod --frontend-port 3146 --backend-port 3146
  cd /tmp && NO_PROXY=localhost,127.0.0.1,192.0.2.2 no_proxy=... $DRV -I $W/drivers/drive_entgrid_v.py http://192.0.2.2:3146 a3-prod-http-lan
  ```
  5/7 PASS (bump ws, bg ticker, state grid, /coldefs x2); `/model` and `/ssrm` rows=0, both `403 GET http://192.0.2.2:3146/abstract-wrapper-data?...`
  body `{"detail":"The session does not authorize this client token."}`, `req_cookie: true`, `req_origin: null`; jar = plain
  `reflex_session_9f58ddf8812d` only (`evidence/entgrid-a3-prod-http-lan.json`, `evidence/entgrid-a3-prod-http-lan-model.png`). Same as a2.
- FINDING-026 UNCHANGED. Dev `REFLEX_API_URL=http://192.0.2.2:8140`, page `http://localhost:3140`: both Set-Cookie lines, blocked
  `InvalidPrefix` + `SchemefulSameSiteLax`, jar [], after reload 0, `403 POST http://192.0.2.2:8140/_upload`, console only `Upload error:
  HTTP error! status: 403`; the exchange returns 200 (localhost:3140 is a trusted dev origin), so the new #8166 warning does not fire
  and the backend still logs nothing (`evidence/f026-a3-dev*.txt`).
- FINDING-027 (Chromium part) REPRODUCES, unchanged. Parent `http://127.0.0.20:3145/?src=<app>` (`$W/parent/index.html` served by
  `cd $W/parent && setsid $DRV -I -m http.server 3145 --bind 127.0.0.20`), `drivers/d_iframe.py`, prod a3 1 worker
  (`REFLEX_API_URL=http://localhost:3142`):
  - app `http://192.0.2.2:3142/` in the cross-site frame: count 3, upload `''` (`403 POST http://192.0.2.2:3142/_upload`, console
    `Upload error: HTTP error! status: 403`), after parent reload 0, jar empty.
  - app `http://localhost:3142/` in the frame: passes (count 3 kept, upload 200, jar `__Host-reflex_session_...` partitionKey
    `http://127.0.0.20`) — like Firefox in the a2 Mac thread.
  - 0.11.0 (`$PREV`, same app/parent): both pass (count 3 kept, upload 200). Regression vs 0.11.0 for the LAN-app case, as filed.
  (`evidence/f027-{new,prev}-iframe-*.txt`)
- FINDING-028 UNCHANGED. a2 VERIFICATION ISSUE 2 repro via `tls_proxy3.py 3143 3142` (XFP https), prod hops 1, 1 worker,
  `REFLEX_API_URL=https://192.0.2.2:3143`: forged `Origin: http://attacker.invalid` still gets the plain cookie, the plain cookie is
  read, and the log says `Warning: Session cookies for the page at 'http://attacker.invalid' are not Secure, ...` — on a2 control and
  a3 alike (`evidence/f028-{ctrl-0.12.0a2,new}.txt`). The new #8166 refused-origin warning can be used up the same way (C.3).

### B.5 #8166 frontend paths in the session sweep (two tabs racing, restarts, renewal) — no regression
- `drivers/d_restart_tabs.py <page> <ctrl dir> 3`: two tabs of one context open at the same moment (no cookie yet, both exchange a
  credential), count 3 / 5, reload, then the backend (prod + Redis + 3 workers) is restarted from outside: round 1 same key, round 2
  ANOTHER key (`qa-efef...`, no rotation), round 3 that key again. Orchestration loop in this NOTES' history; essentially:
  ```
  start(){ cd $W/t/new/sessapp && QA_VENV=/qa/envs/new/ GRANIAN_WORKERS=3 REFLEX_REDIS_URL=redis://127.0.0.1:8159/0 REFLEX_SECRET_KEY=$1 REFLEX_API_URL=http://localhost:3142 \
    $SB/bin/srv_start.sh $NEW $W/t/new/sessapp $W/logs/restart-<lab>-$2.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142; }
  start $KEY r0; $DRV d_restart_tabs.py http://<host>:3142/ $CT 3 &   # wait $CT/ready0
  stop; start $KEY r1; touch $CT/go1; (wait ready1); stop; start $KEY2 r2; touch $CT/go2; (wait ready2); stop; start $KEY2 r3; touch $CT/go3
  ```
  Results (`evidence/restart-a3-{192.0.2.2,localhost}.txt`): setup 3/5 with distinct per-tab tokens and ONE session cookie (adoption
  race resolved), reload keeps 3/5. Same-key restart: LAN 3/5 kept, tokens kept, 0 session POSTs. Other key: 0/0 and new tokens
  (documented reset), exactly 2 session POSTs (one per tab), backend `Unrecognized session signing key` x2, no loop. Key2 again: kept.
  Console: only `ERR_CONNECTION_REFUSED` socket retries while the server was down (21 per tab over 3 restarts).
  - localhost run, round 1: tab 1 lost its state (0, new token) on a same-key restart while tab 2 kept 5 — the r0 server log has
    `thread 'tokio-rt-worker' ... panicked ... Cannot drop pointer into Python heap without the thread being attached` at SIGTERM:
    this is FINDING-024 (b) (pre-existing granian 2.8.10 panic skips the lifespan cleanup), not #8166 (`evidence/restart-localhost-r0-panic.txt`).
- `drivers/d_crosstab.py` (QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=120, prod 1 worker), LAN and localhost pages: both tabs keep 3/5 for 71 s,
  renewal POSTs in pairs every 6-12 s (15 / 14 POSTs), no bad responses, console only the favicon 404 — same pattern as a2's
  `crosstab-a2.txt` (`evidence/crosstab-a3-*.txt`).

### A.5 Extra #8170 checks
- Below `threading.Thread` nothing inherits: `_thread.start_new_thread` / `_thread.start_joinable_thread` never copy contextvars on 3.14t or
  3.14 with the flag (`drivers/raw_thread_ctx.py`: `{'start_new_thread': None, 'start_joinable_thread': None, 'threading.Thread':
  'parent-value'}`), so replacing `Thread.start` covers the whole inheritance mechanism.
- Edge behavior of the replacement inside an EventContext on 3.14t (`drivers/patch_edges.py`): double `start()` still raises
  `RuntimeError: threads can only be started once`; a `Thread` subclass's `run` sees the user var and no EventContext; name/daemon kept;
  `threading.excepthook` still gets the thread's exception; the CALLER keeps its EventContext.
- 0.11.0 has no session checks, so FINDING-023 has no 0.11 analogue. One 3.14t-only behavior change vs 0.11.0 (and a2): a thread started
  inside an event handler / request no longer sees the EventContext at all (`EventContext.get()` raises LookupError there); on 3.12 that
  was always so, so code that relied on it only ever worked on free-threaded builds. Documented in a3 `sessions.md`. Not a finding.
- `sessions.md` @v0.12.0a3 statements checked against behavior: create_task / to_thread / `ctx.run(copy_context())` keep the session;
  "a thread, or an executor's worker thread, that starts during a request or a lifespan task has no session either" on free-threaded
  and `PYTHON_THREAD_INHERIT_CONTEXT=1`; `Thread(context=copy_context())` keeps it; lifespan create_task / to_thread run as SYSTEM.
  All hold.

## ISSUE: the documented "proxy rewrites Host + sends X-Forwarded-Host -> set trusted_proxy_hops" recipe (e.g. Azure Front Door) still loses state on every reload and 403s uploads (FINDING-021 residual; #8165 covers only Host-keeping proxies)
The a3 docs prescribe it in three places: `docs/changelog/upgrading/upgrading-to-0-11.md:119` ("Proxy that rewrites `Host` and sends
the original as `X-Forwarded-Host`, such as Azure Front Door | Set `trusted_proxy_hops`"), `docs/hosting/self-hosting.md:109`,
`docs/advanced_onboarding/configuration.md:154`; the event-socket warning says the same. `_trusted_origin` (session exchange,
`reflex/session_middleware.py`) compares the Origin only with `request.url` (the rewritten Host) and never reads the trusted
`X-Forwarded-Host`, so the socket connects but `POST /_reflex/session` answers 403.
Repro (hand proxy = nginx's default `proxy_set_header Host $proxy_host` + `X-Forwarded-Host $host` + `X-Forwarded-Proto https`):
```
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/sessions_a3; DRV=$SB/envs/driver/bin/python; KEY=qa-$(printf 'cd%.0s' $(seq 32))
mkdir -p $W/x $W/tls $W/logs $W/out $W/drivers && cp -r $DEST/apps/sessapp $W/x/ && cp $DEST/apps/hello.txt $W/out/ && cp $DEST/drivers/{tls_proxy3.py,d_cookie_matrix.py} $W/drivers/
cd $W/tls && openssl req -x509 -newkey rsa:2048 -nodes -keyout key20.pem -out cert20.pem -days 2 -subj /CN=qa -addext "subjectAltName=IP:127.0.0.20,DNS:localhost"
QA_HOST_REWRITE=1 QA_XFP=https QA_BIND=127.0.0.20 setsid $DRV -I $W/drivers/tls_proxy3.py 443 3142 $W/tls/cert20.pem $W/tls/key20.pem &
cd $W/x/sessapp && QA_VENV=/qa/envs/new/ REFLEX_TRUSTED_PROXY_HOPS=1 GRANIAN_WORKERS=1 REFLEX_SECRET_KEY=$KEY \
  $SB/bin/srv_start.sh $SB/envs/new $W/x/sessapp $W/logs/xfh.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142   # no REFLEX_API_URL
cd $W/drivers && NO_PROXY=localhost,127.0.0.1,127.0.0.20 no_proxy=localhost,127.0.0.1,127.0.0.20 $DRV d_cookie_matrix.py https://127.0.0.20/ https://127.0.0.20 $W/out/hello.txt --ignore-cert
```
- a3, hops 1 (the documented fix): socket accepted (count 3), then `403 POST https://127.0.0.20/_reflex/session`, `403 POST .../_upload`,
  jar empty, after reload 0, console `Session request failed: 403.`; backend `Warning: Refused a browser session to the page at
  'https://127.0.0.20', whose origin the backend does not trust, ... Add the origin to deploy_url or cors_allowed_origins.`
  (`evidence/tls20-a3-xfh-hops1.txt`, `tls20-a3-xfh-hops1-backend-warning.txt`).
- a3, hops 0: the socket is refused with the warning that recommends exactly this setting: `... X-Forwarded-Host '127.0.0.20' ignored as
  trusted_proxy_hops is 0); the untrusted X-Forwarded-Host names that origin, so if only your reverse proxies can reach the backend, set
  trusted_proxy_hops (REFLEX_TRUSTED_PROXY_HOPS) to their number; ...` (`tls20-a3-xfh-hops0*.txt`).
- a3 hops 1 + `REFLEX_DEPLOY_URL=https://127.0.0.20`: works (state kept, upload 200) — the workaround the new backend warning names.
- a2 control, hops 1: same 403s (not new in a3; a2 failed it on the scheme too). 0.11.0 (`$PREV`), hops 1: passes (count 3 kept, upload
  200). Regression vs 0.11.0: yes. Not run against a real nginx / Azure Front Door (hand proxy only); `proxies_a3` has real nginx.

## Low issues / anomalies (repro in the sections named)
1. ANOMALY (pre-existing, same on 0.11.0): free-threaded 3.14t + Redis + `GRANIAN_WORKERS>1` -> granian runs workers as threads with
   separate event loops sharing reflex's one Redis client: intermittent `RuntimeError ... attached to a different loop` on legit API-route
   state access, `TypeError: 'NoneType' object is not callable` in `_SelectorSocketTransport._read_ready`, traceback at shutdown in
   `reflex/istate/manager/redis.py:1437`. Repro: A.3 (curl driver, and `d_cookie_matrix.py` on `$SB/envs/sessions_a3-py314t-a3` vs
   `$SB/envs/sessions_a3-py314t-prev`). Low (experimental interpreter; granian warns), not a regression.
2. LOW (new text in a3): the #8166 warning for `Origin: null` advises adding the origin to deploy_url / cors_allowed_origins, which cannot
   work for `null`. Repro: C.1 `c8165.sh` (its second probe sends `Origin: null` first on a fresh worker) -> `Refused a browser session to
   the page at 'null' ...` in the log (`evidence/warning-null-origin.txt`).
3. LOW (same class as FINDING-028): one request with any untrusted Origin uses up the #8166 once-per-worker warning, so a genuine
   misconfiguration later is not logged by that worker, and the log names an attacker-chosen origin. Repro: C.3 `raw_origin.py`
   sequence (`evidence/logwarn-injection.txt`: the second origin is never logged).
4. ANOMALY (unchanged since a2): `reflex run` (dev) on 3.14t dies with `granian.errors.ConfigurationError: reload` after `[ERROR] The
   changes reloader is not supported on the free-threaded build` (30-line traceback). A.2.
5. Observation: the session exchange accepts non-canonical / userinfo Origins and ignores trusted X-Forwarded-Proto/Host, unlike the
   socket check (C.1). Only the X-Forwarded-Host part has a user-visible effect (the ISSUE above).

## Artifact map
- `apps/sessapp` = a2 sessapp + guard `QA_VENV` + a3 probes (`/api/a3probe?how=timer|nested_thread|call_soon_nested|nested_in_ctx_param|
  shared_pool|to_thread|thread_ctx_param|anyio|ctx|ctx_timer|ctx_nested|ctx_to_thread|ctx_pool|ctx_here|start_impl`, `/api/sync_route`).
  `apps/entgrid` = a2 entgrid (rxe AG Grid). `apps/parent/index.html` = cross-site iframe parent. `apps/hello.txt` = upload file (13 B).
  Copy an app to a scratch dir before running it; never run inside DEST. Run copies used here: `$W/t/<venv>/sessapp`.
- `drivers/`: new `f023_matrix.py`, `f023_server.sh`, `c8165.sh`, `raw_origin.py`, `d_grab_credential.py`, `d_console.py`, `d_iframe.py`,
  `d_restart_tabs.py`, `raw_thread_ctx.py`, `patch_edges.py`, `tls_proxy3.py`; reused `f023_repro.py` (fix-f023), `f008_curl_v.sh`,
  `worker_script.py` (guard updated), `d_cookie_matrix.py`, `d_bg_exec.py` + `qa.py`, `d_crosstab.py`, `drive_entgrid_v.py`, `tls_proxy.py`.
- `evidence/`: everything cited above (`$W/out/<file>` -> `evidence/<file>`). Full server logs stay in `$W/logs/` (not copied).
- Own venvs: `$SB/envs/sessions_a3-py314t-a3`, `-py314t-a2`, `-py314-a3`, `-py314-a2`, `-py314t-prev` (0.11.0 on 3.14t).

## Cleanup
Every server, proxy and helper was started in its own process group and stopped by PGID (`srv_stop.sh` / `kill -- -<pgid>`): all sessapp /
entgrid servers, the TLS proxies (3143 and 127.0.0.20:443), the iframe parent (127.0.0.20:3145), the account stub (8158) and Redis
(8159, `shutdown nosave`). Ports 3140-3159 / 8140-8159 and 127.0.0.20 free at the end. `.web/` deleted from every app copy.

## Summary
- FINDING-023: FIXED. a2 positive control reproduces the bypass on 3.14t and on 3.14 + PYTHON_THREAD_INHERIT_CONTEXT=1 (SYSTEM via a
  lifespan-made executor worker; B writing A's state via request-made workers, Timer, nested threads, module-level pools). a3 refuses every
  case, in prod 1 worker, prod + Redis 3 workers and dev (GIL 3.14), identical to a3 on 3.12; documented keep-session paths keep only
  the caller's own session; user / logging / otel-style contextvars still reach threads on 3.14t; 3.12 `Thread.start` untouched.
- FINDING-008 fixed (3.12 dev, prod + Redis, worker process). FINDING-002 fixed (LAN dev / prod / Redis). Cookie matrix unchanged and
  as documented. FINDING-022, 026, 027 (Chromium: LAN app in a cross-site plain-HTTP iframe; 0.11.0 passes), 028: unchanged.
- #8165: prod refuses an https Origin on another port; a forged https Origin gains nothing (only the caller's own credential, Secure
  cookie only, no downgrade); hops 0/1 make no difference; dev trusts any port. Real browser through a Host-keeping TLS proxy without
  X-Forwarded-Proto now works. BUT a Host-rewriting proxy with trusted X-Forwarded-Host (the documented Azure Front Door recipe) still
  loses state on every reload (ISSUE above; regression vs 0.11.0, same on a2; workaround deploy_url).
- #8166: prod console now `Session request failed: 403.` only, dev keeps the hint, backend warns once per worker, quoted/clipped, no log
  injection. Restarts / key change / two-tab race / renewal: no loop, no regression.

## VERIFICATION (independent)

Verifier worked from this NOTES.md and the explorer's scripts only. Ports FE/BE 3900 (prod single port), Redis 8919, real nginx
1.24.0 / Caddy 2.6.2 on 127.0.0.21:443. Scripts, the app copy and evidence are in `verify/` (about 220 KB).
```
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; V=$SB/apps/sessions_a3_verify; DEST=<this dir>
mkdir -p $V/{drivers,nginx/tmp,caddy,tls,out,logs,run,t}
cp $DEST/verify/drivers/* $DEST/drivers/{d_cookie_matrix.py,f023_server.sh} $V/drivers/; cp $DEST/verify/proxy/nginx_gen.sh $V/nginx/gen.sh
cp $DEST/verify/proxy/Caddyfile $V/caddy/; cp $DEST/verify/apps/hello.txt $V/out/
for v in new ctrl-0.12.0a2 prev sessions_a3v-py314t-a3 sessions_a3v-py314t-a2 sessions_a3v-py314t-prev; do mkdir -p $V/t/$v; cp -r $DEST/verify/apps/sessapp $V/t/$v/; done
cd $V/tls && openssl req -x509 -newkey rsa:2048 -nodes -keyout key21.pem -out cert21.pem -days 2 -subj /CN=qa -addext "subjectAltName=IP:127.0.0.21,DNS:localhost"
```
`verify/apps/sessapp` is the explorer's sessapp plus two routes: `/api/seen` (echoes Starlette `request.url` and the Host / Origin /
X-Forwarded-* / Forwarded headers the backend received) and `/api/vbypass` (the bypass probe in V.2). Own venvs, created from cwd `$SB`
with `uv --no-config ... --prerelease=allow --only-binary :all:` like the explorer's: `$SB/envs/sessions_a3v-py314t-a3` and `-a2`
(CPython 3.14.6t, `thread_inherit_context=1`, GIL off; `uv pip list` diff shows only reflex/reflex-base a3 vs a2). Also
`-py314t-prev` (`reflex[db]==0.11.0`, no `--prerelease`). Backend start: `start_be.sh <venv> <label> [ENV=..]`, which runs a prod single
port on 3900 with 1 granian worker and no api_url/deploy_url unless they are passed in.

### V.1 ISSUE "Host-rewriting proxy + X-Forwarded-Host + trusted_proxy_hops loses state / uploads 403": CONFIRMED, real nginx and real Caddy
nginx (`gen.sh <variant>`; the `default` variant keeps nginx's default `Host $proxy_host` (= `127.0.0.1:3900`) and sets `X-Forwarded-Host $host`,
`X-Forwarded-Proto $scheme`, `X-Forwarded-For` and the websocket Upgrade/Connection headers):
```
$V/nginx/gen.sh default && (cd $V/nginx && setsid nginx -p $V/nginx/ -c $V/nginx/nginx.conf)      # stop: nginx -p $V/nginx/ -c $V/nginx/nginx.conf -s quit
$V/drivers/start_be.sh new new-hops1 REFLEX_TRUSTED_PROXY_HOPS=1                                  # or ctrl-0.12.0a2 / prev
$V/drivers/ngx_variant_run.sh <default|named|xfport|forwarded|keephost> <label> $V/logs/ngx-new-hops1.log   # reloads nginx, curl probe + Chromium matrix
# Caddy: QA_CADDY_DIR=$V/caddy XDG_DATA_HOME=$V/caddy/data XDG_CONFIG_HOME=$V/caddy/config setsid caddy run --config $V/caddy/Caddyfile --adapter caddyfile
#        (header_up Host {upstream_hostport}; Caddy adds X-Forwarded-Host/Proto/For itself); then $V/drivers/proxy_run.sh <label> <backend log>
```
Backend sees (`/api/seen` through nginx): `"url":"http://127.0.0.1:3900/api/seen"`, `host: 127.0.0.1:3900`, `x-forwarded-host: 127.0.0.21`,
`x-forwarded-proto: https`, `origin: https://127.0.0.21`. Caddy sends the same set.

| run (page `https://127.0.0.21/`, Chromium) | ws events (count after 3 clicks) | `POST /_reflex/session` | upload | after reload | backend |
|---|---|---|---|---|---|
| a3, nginx default, hops 1 | 3 | **403** x2 | **403**, `''` | **0** | `Refused a browser session to the page at 'https://127.0.0.21' ... Add the origin to deploy_url or cors_allowed_origins.` |
| a3, nginx `Host backend.internal:3900` (named origin host, like AFD), hops 1 | 3 | 403 | 403 | 0 | same |
| a3, nginx default + `X-Forwarded-Port 443`, hops 1 | 3 | 403 | 403 | 0 | same |
| a3, nginx default, **hops 2** | 3 | 403 | 403 | 0 | same warning |
| a3, nginx `Forwarded: for=..;host=127.0.0.21;proto=https` only (no XFH), hops 1 | **0**, ws 403 x22 | none sent | n/a | 0 | `Rejected an event websocket ... X-Forwarded-Host None trusted ...` (Forwarded: is honored nowhere; by code 0.11.0 also reads only X-Forwarded-Host, `v0.11.0:reflex/app.py:693`) |
| a3, nginx default, hops 0 | 0, ws 403 | 403 | n/a | 0 | ws warning recommends `set trusted_proxy_hops (REFLEX_TRUSTED_PROXY_HOPS)`. Setting it leads to row 1 |
| a3, nginx default, hops 1 + `REFLEX_DEPLOY_URL=https://127.0.0.21` | 3 | 200, `__Host-reflex_session_4327e90fea3a` Secure Partitioned | 200 `hello.txt:13` | **3** | no warning (**workaround works**) |
| a3, nginx `Host $host` (control: Host-keeping), hops 1 | 3 | 200 | 200 | 3 | none |
| a3, **Caddy** `header_up Host {upstream_hostport}`, hops 1 | 3 | 403 | 403 | 0 | refused-session warning |
| a2 control, nginx default, hops 1 | 3 | 403 | 403 | 0 | (a2 console hint `The backend does not trust the origin https://127.0.0.21 ...`) |
| **0.11.0**, nginx default, hops 1 | 3 | (no endpoint, 405 to curl) | **200** | **3** | none |
| **0.11.0**, Caddy Host rewrite, hops 1 | 3 | n/a | 200 | 3 | none |

Console on a3 (prod), exactly: `Session request failed: 403.` (x2), `Upload error: HTTP error! status: 403`, plus resource-403 lines.
Evidence: `verify/evidence/ngx-*.txt`, `caddy-*.txt`, `backend-warnings-ngx-*.txt`.

Code path (v0.12.0a3): `reflex/session_middleware.py:297` `_trusted_origin` (called from `session_endpoint` at `:383`, refusal and the
once-per-worker warning at `:383-397`) compares the Origin's host only with `request.url.hostname` (`:324-327`) and its port with
`request.url.port` (`:331-333`). Starlette builds `request.url` from the `Host` header, which here is the proxy's rewritten upstream host. It never
reads `X-Forwarded-Host` and never sees `trusted_proxy_hops`. The websocket check, `reflex/app.py:775` `_SocketOriginCheck.__call__`, adds the
trusted `X-Forwarded-Host` entry to the hosts it matches (`:797-803`, via `_trusted_forwarded_value(..., hops, appended=False)`) before
`_origin_matches_request` (`:807`). So one proxy config passes the socket check and fails the exchange. Upload 403 follows from the missing
cookie (`session_authorization_error`, `session_middleware.py:278`). The same code is on `origin/main` @2143dc05d and on the release branch @7d0d2a0b4
(no forwarded-header handling in `session_middleware.py`).

Refutation attempts:
- Documented for 0.12? Yes, as the websocket rule, in the docs shipped at v0.12.0a3: `docs/hosting/self-hosting.md:109` ("A proxy that sends the original
  host as `X-Forwarded-Host` instead works when the backend trusts it through `trusted_proxy_hops`"), `docs/advanced_onboarding/configuration.md:154`
  ("... unless it sends the original host as `X-Forwarded-Host` and `trusted_proxy_hops` is set (e.g. Azure Front Door)"), the 0.11 upgrade table
  `upgrading-to-0-11.md:119`, the `trusted_proxy_hops` docstring (`reflex_base/config.py:174`), and the hops-0 websocket warning, which tells
  the user to set it. Nothing in the 0.12 docs says the session exchange honors X-Forwarded-Host. `sessions.md` limits the no-config case to a
  proxy "that keeps the `Host` header" and lists the trusted origins as own origin / deploy_url / api_url / cors_allowed_origins. That is accurate
  but does not warn the reader. The open upgrade guide (`origin/claude/project-thread-f7qvak` @f51e0da `upgrading-to-0-12.md`) has no mention of
  Host rewriting, X-Forwarded-Host or trusted_proxy_hops, so a 0.11 user who followed the 0.11 table gets no notice.
- hops 2, X-Forwarded-Port and `Forwarded:` change nothing for the exchange. `Forwarded:` alone also breaks the socket on 0.11/0.12 alike.
  `REFLEX_DEPLOY_URL=https://<public host>` fixes it, and the backend's refused-session warning names deploy_url, so the remedy can be found from the log.
- Platforms (reasoned, not tested): Azure Front Door (the docs' own example; it sends the origin's host name as Host by default and adds
  X-Forwarded-Host). **Apache httpd mod_proxy with defaults** (`ProxyPreserveHost Off` rewrites Host; `ProxyAddHeaders On` adds
  X-Forwarded-Host/For/Server). The self-hosting alert names Apache, and this is its out-of-the-box shape. nginx configs that keep the default `$proxy_host`
  and add `X-Forwarded-Host $host`; Caddy with `header_up Host {upstream_hostport}` (as for a PaaS/HTTPS upstream). Not affected: Host-keeping
  proxies (Traefik, ingress-nginx, AWS ALB, GCP LB/Cloud Run, Fly, Render, Heroku, Caddy/nginx with `Host $host`). CloudFront rewrites Host but
  sends no X-Forwarded-Host by default, so it needs deploy_url on 0.11 and 0.12 alike. Vercel/Netlify rewrites cannot carry the websocket anyway.

Verifier severity: **HIGH (regression vs 0.11.0, same on a2, not new in a3)**. A deployment shape the 0.12 tree still documents as working loses all
state on every reload and every upload returns 403, while the socket and events work, so it looks half-broken. 0.11.0 works with the same config.
It is not a security issue. There is a one-variable workaround (`REFLEX_DEPLOY_URL`), and the backend warning points at it, which
keeps it from being a blocker of the FINDING-023 kind. Fix before final, by either (a) code: `_trusted_origin` also matches the trusted
X-Forwarded-Host as the socket check does, or (b) docs: self-hosting.md:109 / configuration.md:154 and the 0.12 upgrade guide say a Host-rewriting proxy
needs `REFLEX_DEPLOY_URL` from 0.12 on.

### V.2 FINDING-023 (#8170): CONFIRMED FIXED on 3.14t prod 1 worker; verifier bypass refused
```
cd $V/run && QA_VENV=/qa/envs/sessions_a3v-py314t-<a2|a3>/ $SB/envs/sessions_a3v-py314t-<a2|a3>/bin/python $V/drivers/f023_repro_v.py   # fix-f023 repro.py + venv guard
$V/drivers/start_be.sh sessions_a3v-py314t-<a2|a3> <label> REFLEX_API_URL=http://localhost:3900     # FRESH server per scenario
cd $V/run && JD=$V/run/jars-<x> bash $V/drivers/f023_server.sh http://localhost:3900 lifespan_first
cd $V/run && JD=$V/run/jars-<y> bash $V/drivers/vbypass.sh http://localhost:3900                     # fresh server
```
- In-process (`evidence/f023-inproc-py314t.txt`): a2 `ok` for all 9 cases. a3 `rejected` for lifespan plain thread, no-session default executor (worker
  from lifespan to_thread), pool A/B, A plain thread; `ok` for lifespan to_thread / create_task, A copy_context thread, A to_thread.
- Server, prod, 1 granian worker, lifespan_first (`evidence/f023-srv-py314t-{a2,a3}-lifespan_first.txt`): `start_impl` a2 `Thread.start`, a3
  `_start_thread_without_event_context` (`reflex_base.event.context`). **a2: `2 executor token=B NO cookie: {"ok":true,"count":0}`**, 3 (B-token,
  A-cookie) and 5 (A-token, B-cookie) `ok:true`, 7/13/14/18 `ok:true`. **a3: 2, 3, 4, 5, 7, 13, 14, 18, 19 -> `SessionAuthorizationError: No session
  authorizes this client token ...`**. Keep paths (8 ctxcopy, 9 to_thread, 10 create_task, 11/12 lifespan, 15/16 pool session/system, 17) `ok`.
  Controls 6/20 are 403 on both.
- Verifier bypass, not in the explorer's list (`/api/vbypass`, `evidence/f023-vbypass-py314t-{a2,a3}.txt`): a stdlib queue-based worker pool,
  `multiprocessing.pool.ThreadPool(1)`, created lazily inside session A's request (its `DummyProcess.start` calls `threading.Thread.start(self)`,
  and it also starts 3 handler threads), then reused. **a2: `v2 mp_pool token=A cookie=B: {"ok":true}`, `v3 ... NO cookie: {"ok":true}`; the worker
  reports `event_ctx: true, session: 569fc619` (A's) to B's request.** a3: v1/v2/v3 all `No session authorizes ...`, worker `event_ctx: false,
  session: null`. Also `loop.run_in_executor(<ThreadPoolExecutor warmed at import>)`: refused on a2 and a3, since the worker has the import-time context.
  Bypass refused. `_thread.start_new_thread` was already shown by the explorer not to copy contextvars, and the patch is the only stdlib inheritance
  path, so I found no stdlib route around it. Out of scope: code that saved the original `threading.Thread.start` before reflex was imported (the
  patch cannot see it).

### V.3 LOW claims
- `Origin: null` advice: **CONFIRMED, LOW, new text in a3 (not a regression).** Fresh a3 prod: `Refused a browser session to the page at 'null' ... Add the
  origin to deploy_url or cors_allowed_origins.` I followed the advice with `REFLEX_CORS_ALLOWED_ORIGINS=null` (config shows `['null']`): the exchange still
  returns 403 and logs the same warning again. Worse, the explicit list turns off same-origin for the socket: ws upgrade `Origin: null` -> 101 but the
  app's own `Origin: http://localhost:3900` -> **403** (documented consequence of an explicit cors list). Following the advice literally breaks the
  app, so the wording should name the cause (sandboxed iframe / file:// page) instead (`evidence/low-null-origin-a3*.txt`).
- Once-per-worker warning used up by a forged request: **CONFIRMED, LOW, same class as FINDING-028.** Fresh a3 (hops 1, nginx Host rewrite): one curl
  `Origin: http://forged.example` directly to the backend, then a real Chromium page through nginx gets the 403s. The log has exactly 1 `Refused a browser
  session` line, naming `'http://forged.example'` (`evidence/low-warning-usedup-a3.txt`). The same once-per-worker, any-client-can-trigger
  pattern already exists for the websocket rejection warning in 0.11.0 (`v0.11.0:reflex/app.py:705-751`, `_warned`), so the new warning follows an
  existing design.
- 3.14t + Redis + 3 granian workers "attached to a different loop": **CONFIRMED, LOW, not a regression.** a3 (own venv, `GRANIAN_WORKERS=3`,
  `REFLEX_REDIS_URL=redis://127.0.0.1:8919/0`; the process shows `granian-worker` threads in one PID): 6 owner-cookie `/api/poke` calls -> 5 failed with
  `RuntimeError: Task <... granian/_futures.py:15 ...> got Future <Future pending> attached to a different loop`, 1 ok; across 3 lifespan_first
  runs, legit to_thread / lifespan direct / owner poke fail intermittently. The log has `Redis error getting token owner: ... attached to a different
  loop` and `TypeError: 'NoneType' object is not callable` in `_read_ready`. Every bypass case was still refused. 0.11.0 on 3.14t (own
  `sessions_a3v-py314t-prev`), same setup: 5/9 legit pokes failed with the same RuntimeError, plus lifespan direct 1/3
  (`evidence/redis3-*.txt`).

### V.4 Anything new
- Nothing new beyond the above. The V.1 table adds two facts the explorer did not have: a real Caddy shows the same failure, and `X-Forwarded-Port`, hops 2
  and `Forwarded:` do not help. Neither main nor the release branch has changed `_trusted_origin` since a3.

Cleanup: every server, nginx (`-s quit`), Caddy (process group) and Redis (`shutdown nosave`) stopped. Ports 3900-3919 / 8900-8919 and
127.0.0.21:443 are free. `.web/` deleted from every verifier app copy. Verifier venvs `$SB/envs/sessions_a3v-py314t-{a3,a2,prev}` kept.
