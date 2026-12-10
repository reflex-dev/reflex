# Shared brief: adversarial probe of reflex 0.12.0 sessions + proxies (2026-12-09)

Reflex 0.12.0 final ships tomorrow. We are looking for PRACTICAL weaknesses in the new
fail-closed browser-session system and proxy handling that real users would hit and that
are better fixed before the release. Investigate only: no PRs, no issues, no pushes, no
edits to the repo checkout. You are one of four parallel agents; stay in your lane (your
prompt names it) and in your own directories, IPs and ports.

## What changed in 0.12 (read the code, it is short)
- Source of truth: /home/user/reflex (detached at the release train tip = PyPI 0.12.0a4). READ ONLY.
  - reflex/session_middleware.py (cookie handling, session endpoint, origin trust, forwarded headers)
  - packages/reflex-base/src/reflex_base/session.py (JWT cookie codec, client tokens, authorize, modes)
  - reflex/app.py: `_cors_allowed_origins`, `_SocketOriginCheck`, `EventNamespace.on_connect/on_session_refresh/on_event`, upload
  - packages/reflex-frontend/src/utils/state.js: `ensureSession`, the `session_token` / `new_token` handlers, `reconnect`
  - docs/api-routes/sessions.md and docs/hosting/self-hosting.md = what users are told
- Model: an HttpOnly signed cookie (`__Host-reflex_session_<hash>`; plus a plain `reflex_session_<hash>` for
  plain-HTTP pages) is the session; each tab has a client token (sessionStorage) HMAC-bound to the session.
  Default mode `enforce`: a tab whose token the session does not own gets a NEW token = fresh state.
  A socket that connects without a cookie gets a session in-band and a 60 s "exchange" credential, which the
  page POSTs to `/_reflex/session`; that POST needs a trusted Origin (own Host, trusted X-Forwarded-Host
  with `trusted_proxy_hops` + Sec-Fetch-Site same-origin, api_url, deploy_url, explicit cors_allowed_origins,
  dev localhost origins) or it answers 403 and the page loses state on every reload and uploads 403.
- PRs in scope: #8132 plain-HTTP sessions, #8141/#8156 modify_state fail-closed, #8165 TLS proxy,
  #8166 key rotation, #8170 free-threaded, #8186 X-Forwarded-Host + fixation fix, open PR #8197.

## Already known: do NOT re-report (FINDING-001..041)
Prior QA: /mnt/project-files/qa-0.12.0a3/FINDINGS.md (titles of 020-041 near lines 91-275),
/mnt/project-files/qa-0.12.0a3/{proxies_a3,replicas_a3,sessions_a3}/NOTES.md, /mnt/project-files/qa-0.12.0a4/NOTES.md.
/mnt/project-files is a slow network mount: always use a trailing slash on directories, read specific
files, NEVER grep/find recursively over it. Skim the headings of the NOTES file closest to your lane so you
know what was covered (single-port/split/backend_path behind nginx+Caddy with Host kept, X-Forwarded-Host
with trusted hops, replicas with different keys, 3-step key rotation, cookie matrix on localhost/LAN,
free-threaded, cross-site fixation attempt). Already documented-by-design (not findings): session ends at
`session_token_max_age` (7 d) with fresh state; uploads 403 without a cookie; apps on one host need
different app_name; `cors_allowed_origins=["*"]` does not authorize the exchange.

## Environment
- Venvs (shared, do not modify): /home/user/sb/envs/a4 (reflex 0.12.0a4 from PyPI, plus redis, requests,
  python-socketio[client], aiohttp, websocket-client, playwright python pkg) and /home/user/sb/envs/v011
  (reflex 0.11.0 control). Need another package? Make your own venv under your work dir with `uv`.
  Always use `uv`/the venv's python, never bare pip. Use the 0.11.0 control to decide "regression vs 0.11.0".
- Installed: nginx, caddy, redis-server, openssl, bun, node 22. apache2/haproxy etc: `apt-get install -y` works.
  Run YOUR OWN proxy instances (e.g. `nginx -p <your dir> -c <your conf>` with its own pid/log paths,
  caddy with `{ admin off; default_bind <ip>; skip_install_trust; auto_https disable_redirects }`),
  bound to your loopback IP. Do not start/stop system services. Own redis: `redis-server --port <yours> --bind 127.0.0.1 --save "" --daemonize yes`.
- Kill only processes you started (by pid/port). NEVER `pkill -f reflex`/`pkill nginx`/`killall`: three other agents run the same things.
- Browser: Chromium + Playwright are preinstalled; `require('playwright')` works from any directory in node and
  `chromium.launch()` needs no options. Do not run `playwright install`. From Python use
  `executable_path='/opt/pw-browsers/chromium'`. Fake hostnames: launch with
  `args: ['--host-resolver-rules=MAP *.qa.test <your ip>']` and `ignoreHTTPSErrors: true`; self-signed certs via openssl.
- Reflex apps: `reflex init --template blank` in your dir, then write a small app (counter state, a text
  input, an rx.upload with a handler, show `State.router.session.client_token`). Set
  `REFLEX_TELEMETRY_ENABLED=false`. Prod: `reflex run --env prod` (add `--single-port` for one port, the
  usual self-hosted shape) with `REFLEX_SECRET_KEY=$(python -c "import secrets;print(secrets.token_hex(32))")`.
  First prod build takes a minute or two (bun install needs the network; it works through the sandbox proxy).
  To compare versions run the same app dir copy under each venv (separate copies: `.web` is per version).
- Scratch + notes: your work dir /home/user/sb/<lane>/ . Keep a NOTES.md there with exact repro commands/configs.

## What counts
A weakness = something a real deployment or user would plausibly hit: state lost, uploads/events refused,
connect loops, a security hole (fixation, hijack, spoofed headers, CSRF, credential leak), or an error
message / log / doc line that sends the user in the wrong direction. Confirm EMPIRICALLY (real proxy, real
browser or raw HTTP as appropriate) before claiming; mark anything only reasoned from code as "unconfirmed".
For each: check 0.11.0 behaviour for the same shape (regression or pre-existing?).
Leads in your prompt are hypotheses, not conclusions: refute them if they are wrong, and say so.

## Report back (final message, concise, no padding)
1. New weaknesses, most severe first. For each: title; severity (HIGH/MEDIUM/LOW); regression vs 0.11.0 (yes/no/n.a.);
   minimal repro (config + commands + observed vs expected, exact log/console lines); who hits it in practice;
   suggested fix direction in one line; should it block 0.12.0 final (your view, with the reason).
2. Shapes/attacks you tested that held up (one line each).
3. Anything you could not test and why.
If nothing real turns up, say so in a few lines. Do not inflate severity; do not report known findings.
