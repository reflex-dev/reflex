# lifecycle lane — reflex 0.12.0a4 (control 0.11.0), 2026-12-09

Everything here: /home/user/sb/lifecycle. IP 127.0.0.63, backends 8801-8812, nginx 8840 (a4) / 8841 (0.11) / 8843-8845 (TLS split), redis 8890.

## Setup
- App: app_a4/lcapp/lcapp.py (counter, input, rx.upload, shows client token + REPLICA env); rxconfig.py reads QA_TTL/QA_MAXAGE/QA_REFRESH/QA_REDIS/QA_API_URL/QA_DEPLOY_URL. app_011 = same app under envs/v011; app_x = copy exported for the cross-site split.
- Frontends exported once: `QA_API_URL=http://127.0.0.63:8840 reflex export --frontend-only --no-zip` (0.11: :8841; app_x: QA_API_URL=https://api.qa.test:8844 QA_DEPLOY_URL=https://app.front.test:8843).
- `./be.sh <a4|011|appdir> <port> <label> [ENV=VAL..]` backend-only prod, same REFLEX_SECRET_KEY (file KEYA), Redis; `QA_SKEW=<s>` shifts time.time() in that replica (skew/sitecustomize.py on PYTHONPATH; QA_SKEW_FILE=<file> for a clock that steps at runtime). `./bestop.sh <labels>`.
- `./ngx.sh <name> <port> <static root> "<extra proxy directives>" <upstream ports..>` real nginx 1.24, default round robin, Host kept, `worker_shutdown_timeout 1s` so `nginx -s reload` drops websockets. `LOCS='_event|_upload|ping'` = a 0.11-era config that does not forward /_reflex/.
- Drivers (node + playwright): drivers/d_skew.js, d_sweep.js, d_sticky.js, d_step.js (clock), d_drop.js (socket drop / offline / idle), d_tabs.js (cold tabs + lock), d_ttl.js (short TTLs), d_upfast.js (upload right after connect), d_3pc.js (cross-site, 3PC blocked).

## 1. Clock skew between replicas (A normal, B shifted), `./sweep.sh <skew> <N> <reloadDelayMs>`
decode() needs `iat <= int(now) < exp`, no leeway.
| skew of B | result |
| 0 | 20/20 clean |
| -0.1 s, -0.3 s | 3/40 cold loads: `POST /_reflex/session` 401, console "Session request failed: 401.", retried after 1 s (a reload inside that second starts fresh) |
| -1 s (reload 0.3 s after load) | 14/30 loads with 401, 19/30 lost state on reload, 10/30 upload 403 |
| -2 s (d_skew, steps 1-2 s apart) | 3/4 lost state on reload, 3/4 upload 403 |
| -30 s (reload 5 s after load) | 15/24 lost state on reload, 12/24 upload 403 |
| +30 s | 14/24 lost, 14/24 upload 403 |
- d_sticky (-30 s, reload at +3 s, then wait 40 s): 10/10 lost state, 9/10 upload still 403 after 40 s: tab's socket session != cookie session until the next reload (state.js cookieNotAccepted path; its hint is dev only).
- Backend logs: nothing on either replica. Prod console: only "Session request failed: 401." Dev hint (state.js) says "Backends may be using different REFLEX_SECRET_KEY values."
- One backend, clock stepped back 5 s (d_step.js): reload 1 s later = fresh state 3/3; heals after the step.
- 0.11.0, B at -30 s: 8/8 clean.

## 2. Browser without the cookie
- Set-Cookie stripped (`proxy_hide_header Set-Cookie;`) or /_reflex/ not forwarded (LOCS): `node drivers/d_drop.js http://127.0.0.63:8840/ a4` (nginx reload) and `offline:4`: before count=3 text=hello -> after reconnect count=0 text='' new token, no banner, no console line about it, backend silent. 0.11.0 same drivers: token and state kept.
- With the cookie: reconnect onto the other replica keeps token and state.
- Idle 80 s behind nginx default proxy_read_timeout 60 s: socket NOT dropped (engine.io ping) -> hypothesis refuted.
- Cross-site split (https://app.front.test:8843 -> https://api.qa.test:8844) and cross-site iframe, Chromium with `--test-third-party-cookie-phaseout`: partitioned cookie kept, reload/drop/upload fine.

## 3. Cold tabs + navigator.locks (`node drivers/d_tabs.js <url> <N> <mode>`)
- normal, 8 tabs: all hydrated < 0.8 s, 1 exchange.
- hang1 (first tab's POST never answered): the other 7 tabs sit unhydrated (static page, no banner) for 10.3 s.
- hangall, 6 tabs: tabs hydrate at 0.3, 10, 20, 30, 40, 50 s.
- close1 (first tab closed at 3 s): the others hydrate at once.

## 4. HTTP across replicas
- Upload fired as soon as the page hydrates, Redis, RR: 16/16 ok; exchange delayed 1.5 s: 8/8 ok (upload waits for the exchange).
- No Redis, two replicas in one app dir: a4 kept state (shared disk manager), 0.11 lost it on reload. Unsupported; no new message.

## 5. Short TTLs (backend C)
- TTL 20 / MAXAGE 45 / REFRESH 8, a click every 2 s: at 47.9 s renewal -> socket reconnects, count 21 -> 0, typed text gone, no toast, no console line. Click in flight lands on the fresh state. After the rollover two refresh chains run (POSTs at 55.9/56.2, 64.2/65.5, 73.5/74.9).
- TTL 40 / MAXAGE 40 / REFRESH 30: renewal at 30 s (cookie still ends at 40, next renewal at 60). At 53 s: events still accepted on the socket, upload 403 + toast "Your session has expired. Reload the page and try again."

## 6. Mode mismatch
- A enforce, B REFLEX_SESSION_TOKEN_MODE=off: tab whose socket started on B loses state on the first reload that lands on A (2/4). No 403s.
- Cookie codec: no change to encode/decode since the a3 changelog commit (git log on reflex_base/session.py) -> a3/a4 mix not run.
