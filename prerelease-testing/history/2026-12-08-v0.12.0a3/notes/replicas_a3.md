# replicas_a3 — reflex 0.12.0a3 gate pass: FINDING-020, replica + rotation drivers, replicas behind nginx, #8166 adversarially

Agent notes, written incrementally. Evidence files referenced as `evidence/<file>` are in this directory; full logs stay in `$W/logs/`.

## Setup (reproducible from this directory)
```
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa
W=$SB/apps/replicas_a3
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a3/replicas_a3
mkdir -p $W/{logs,out,run} && cp -r $DEST/drivers $W/ && for d in dgapp fe-new fe-ctrl fe-prev new-rep1 new-rep2 ctrl-rep1 ctrl-rep2 prev-rep1 prev-rep2; do mkdir -p $W/$d && cp -r $DEST/dgapp/* $W/$d/; done
# own venv for the aiohttp proxy and uvicorn (a3), and a 0.11.0 + uvicorn venv pinned to $SB/envs/prev's freeze:
cd $SB && uv --no-config venv $SB/envs/replicas_a3-uv --python 3.12 && uv --no-config pip install --python $SB/envs/replicas_a3-uv/bin/python \
  --prerelease=allow --only-binary :all: 'reflex[db]==0.12.0a3' 'pydantic<2.15' 'uvicorn[standard]' aiohttp
cd $SB && uv --no-config pip freeze --python $SB/envs/prev/bin/python > $W/prev-freeze.txt && uv --no-config venv $SB/envs/replicas_a3-prevuv --python 3.12 && \
  uv --no-config pip install --python $SB/envs/replicas_a3-prevuv/bin/python --only-binary :all: -r $W/prev-freeze.txt 'uvicorn[standard]'
setsid redis-server --port 8519 --bind 127.0.0.1 --save '' --appendonly no &
$W/drivers/export_all.sh      # static exports fe-new (a3), fe-ctrl (a2), fe-prev (0.11.0), REFLEX_API_URL=http://localhost:3460 (default-host api_url)
```
- App `dgapp/` = the a2 `deploy_gaps_a2/dgapp` (app_name `sessapp`: `#count`/`#inc`, `#pid`, bg `tick` -> `#ticks`, `rx.upload` `#up1`/`#send` -> `#uploaded`,
  `/other` with `#ocount`, `QA_TTL`/`QA_REFRESH`/`QA_MAX_AGE` env knobs for `session_token_ttl`/`_refresh_interval`/`_max_age`). Only change: the venv guard
  now asserts `"/qa/envs/" in rx.__file__`.
- Venvs: `$SB/envs/new` (reflex 0.12.0a3 / reflex-base 0.12.0a3), `$SB/envs/ctrl-0.12.0a2` (positive control), `$SB/envs/prev` (0.11.0), own
  `$SB/envs/replicas_a3-uv` (a3 + uvicorn 0.56.0 + aiohttp 3.14.5; same reflex package set as `new`), `$SB/envs/replicas_a3-prevuv` (0.11.0 + uvicorn).
- Drivers (`drivers/`): `rr_proxy.py` (a2, strict per-request round robin, serves the static export), `rr_proxy_v.py` (a2 verifier, `--random`),
  `rr_proxy3.py` (= rr_proxy_v + `--failover`: on an upstream connect error try the next upstream, as nginx's default `proxy_next_upstream error`
  does; forwards the whole `/_reflex/` prefix), `pair.sh` (two `reflex run --env prod --backend-only` replicas 8462/8463, GRANIAN_WORKERS=1, Redis
  8519 db 0/1/2 for new/ctrl/prev, `REFLEX_DEPLOY_URL=http://localhost:3460`, + proxy on :3460; `pair.sh rep <i> ...` restarts one replica),
  `d_storm.py` (a2), `d_gate1.py` (new: per-tab POSTs/sockets/tokens over an idle window, lost clicks, reload, nav, second tab, console),
  the a2 `d_replica.py`, `d6_flap.py`, `d5_restart.py`, `d_renew.py`, `run_keys_a2.sh` (paths adapted, see section B).
- Keys: `KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})`.
- Ports: proxy 3460, replicas 8462/8463, single-instance 3466, Redis 8519; nginx on 127.0.0.30:443.

## A. Gate 1 — FINDING-020 (replicas with different keys behind a strict round-robin balancer)
Exact a2 "ISSUES / A" shape: two `reflex run --env prod --backend-only` replicas (GRANIAN_WORKERS=1, Redis 8519, `REFLEX_DEPLOY_URL=http://localhost:3460`)
behind `rr_proxy.py` (strict per-request round robin) serving the version's own static export on :3460.
```
KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})
$W/drivers/pair.sh up ctrl ctrl-diff "$KEYA" "$KEYB" rr_proxy.py         # positive control a2; a3: `pair.sh up new new-diff ...`
cd $W/drivers && NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python d_storm.py http://localhost:3460/ 8 --reloads 1     # also 2, 3
NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python d_gate1.py http://localhost:3460/ --idle 60 --reloads 1              # also 2, 3
$W/drivers/pair.sh down
# old one-step rotation state: pair.sh up <ver> <lbl> "$KEYB,$KEYA" "$KEYA" rr_proxy.py
# random balancer:             pair.sh up <ver> <lbl> "$KEYA" "$KEYB" rr_proxy_v.py --random ; then d_storm r1..5 and d6_flap.py ... 8 3
# 0.11.0 same shape:           pair.sh up prev prev-pair - - rr_proxy.py ; d_gate1 --idle 60 --reloads 1 ; d_replica.py http://localhost:3460/ $W/out/up.txt
```
| run | idle window: session POSTs / socket opens / tokens | clicks lost (of 5) | reload keeps state | console (prod) |
|---|---|---|---|---|
| **a2 control**, KEYA vs KEYB, d_storm reloads 1 / 2 | 781 / 863 / 8 in 8 s, then 0/0/1 (phase landed quiet) | inc lost (after_inc 0) / kept | no | empty |
| a2 control, d_gate1 60 s, reloads 1 | 654 / 735 / 8 in first 8 s; **5592 / 5661 / 60 in 60 s** | **5 of 5** | no | one `Session request failed: 401 ...` at load |
| a2 control, old step-1 state (`KEYB,KEYA` + `KEYA`), reloads 1 / 2 / 3 | 767/850/8, 0/0/1, 763/847/8 in 8 s | lost / kept / lost | no | empty |
| **a3**, KEYA vs KEYB, d_storm reloads 1 / 2 / 3 | 2 / 1 / 1 each (the tail of the reload's single reconnect) | 0 | no | empty |
| a3, d_gate1 60 s, reloads 1 / 2 / 3 | 2 / 0 / 1 in first 8 s and **2 / 0 / 1 in 60 s**, each run | **0 of 5**, each run | no (0, new token), nav shows the same 0 | `Session request failed: 401.` once at first load (first POST hit the other replica) |
| a3, old step-1 state, d_storm reloads 1/2/3 + d_gate1 60 s | 2 / 1 / 1 in 8 s; 2 / 0 / 1 in 60 s | 0 | no | empty |
| a3, KEYA vs KEYB with QA_TTL=30 QA_REFRESH=10, d_gate1 60 s (proxy log) | 9 POSTs in 60 s (5 x 200 + 4 x 401: every renewal's first POST lands on the replica that cannot verify the credential, the 1-s retry succeeds), 0 socket opens, 1 token | 0 | no | `Session request failed: 401.` once per renewal cycle (default refresh interval is 3.5 days, so this is rare) |
| a2 control, **uniform random** balancer, d_storm r1..5 + d6_flap 8 rounds | 1/1, 0/0, 0/0, 0/0, 1/0 in 8 s; flap: main tab 6 of 8 reloads reset | 0 | 2 of 8 | `Session request failed: 401 ...` |
| a3, uniform random balancer, same | 1/0, 1/1, 0/0, 0/0, 0/0 in 8 s; flap: main tab 4 of 8 reloads reset, fresh contexts 8 of 9 | 0 | about half | `Session request failed: 401.` |
| a3 **dev** (`reflex run --backend-only` x2 with KEYA/KEYB behind rr_proxy, dev frontend :3461 with `REFLEX_API_URL=http://localhost:3460`) | 2 / 0 / 1 and 1 / 0 / 1 in 8 s | 0 | no | `[error] The backend of this connection did not accept the session cookie, so this page keeps the session of its connection. Backends may be using different REFLEX_SECRET_KEY values.` once per page load |
| **real nginx** upstream (default RR), TLS 127.0.0.30:443, `REFLEX_DEPLOY_URL=https://127.0.0.30` on both replicas, **a2 control**, d_storm r1/r2/r3 | **784/867/8**, 0/0/1, **783/866/8** in 8 s (nginx access log: 1807 POSTs / 1809 sockets for 3 tabs) | inc lost / kept / lost | no | empty |
| same nginx shape, **a3** | 2/1/1 each; d_gate1 60 s: 2 / 0 / 1 (nginx: 18 POSTs / 15 sockets for 3 tabs) | 0 | no | `Session request failed: 401.` once |
| **0.11.0** replicas, same proxy (no keys) | 0 / 0 / 1 in 60 s | 0 | **yes** (6/6 reloads, nav, upload 200, bg ticks 5 after reload) | none |
- nginx variant commands: `UPOPTS= $W/drivers/ngx.sh start $W/fe-ngx-<ctrl|new>/.web/build/client; DEPLOY_URL=https://127.0.0.30 $W/drivers/pair.sh up <ctrl|new> <lbl> "$KEYA" "$KEYB" none;
  NO_PROXY=localhost,127.0.0.1,127.0.0.30 $SB/envs/driver/bin/python d_storm.py https://127.0.0.30/ 8 --reloads 1 --ignore-cert` (`fe-ngx-ctrl` = a2 export with the default api_url;
  see section C for the nginx setup). Without `REFLEX_DEPLOY_URL` the a2 control behind TLS nginx hits FINDING-021 (403 on every exchange, so no loop) — that is why
  the control needs deploy_url here; a3 needs none (#8165). Evidence `evidence/nginx-diffkeys-storm.txt`.
- a3 per page load (d6_flap, 8 rounds + 3 fresh contexts x 3 reloads, strict RR): 101 POSTs / 93 socket opens in total (~2 + 2 per load, "reconnects once");
  **every** reload reset the count and the token (8/8 main tab, 9/9 fresh contexts) — with strict RR the phase always puts the reloaded socket on the
  replica that cannot read the cookie. Evidence `evidence/a3-diffkeys-flap.txt`, `evidence/a3-diffkeys-proxy-excerpt.txt`.
- a3 d_replica on the mismatched pair (`evidence/a3-diffkeys-replica.txt`): reloads reset, **upload `POST /_upload` 403** (console `Upload error: HTTP error! status: 403`;
  the tab's token belongs to the socket's replica, the cookie to whichever replica answered the last exchange, so an upload succeeds only when it lands
  on the replica whose key verifies the cookie AND whose session owns the token), bg `tick` started before a reload delivers 0 ticks after it (state of the old token).
  `d_uploads.py http://localhost:3460/ $W/out/up.txt 6 [--reload-first 1]` (`evidence/a3-diffkeys-uploads.txt`): fresh tab, 6 uploads: 403,200,403,200,403,200;
  after one reload: **6 of 6 uploads 403** (the reload left the tab on the socket replica's token with the other replica's cookie; neither replica
  accepts that pair, until the next renewal — 3.5 days by default — or a reload with a luckier phase). Console: `Upload error: HTTP error! status: 403`.
- Server logs (a3, both prod and dev): exactly one `Warning: Unrecognized session signing key. Backend instances may be using different REFLEX_SECRET_KEY values.`
  per replica process, then nothing (same as a2). No traceback.
- Verdict: the loop is gone in every shape (strict RR, old one-step rotation, random, dev). What remains with mismatched keys is what the docs predict
  ("A server with a different key rejects the sessions that the other servers issued", Troubleshooting "The backend logs `Unrecognized session signing key`
  ... reloads lose their state"): state resets on reload (always, under strict RR), uploads 403 (50 % on a fresh tab, 100 % after a reload under strict RR), background results lost across a reload.
  The user sees no error in prod except an occasional `Session request failed: 401.`; the operator gets one log line per replica. Acceptable for a
  configuration the docs forbid; the 3-step rotation (section B) never enters this state.

## B. Gate 2 — replica and rotation drivers (a3)
### B1. Two replicas, SAME key, strict RR (`QA_TTL=30 QA_REFRESH=10 pair.sh up new new-shared "$KEYA" "$KEYA" rr_proxy.py`)
- `d_replica.py http://localhost:3460/ $W/out/up.txt --renew 40`: 6/6 reloads keep count 3 + token, nav ok, upload 200, bg ticks 5 after an immediate reload,
  10 on the page, renewal window 40 s keeps 3, final reload keeps 3; session POSTs all 200; console only the favicon 404. PASS (`evidence/new-shared-replica.txt`).
- `d_bgcross.py http://localhost:3460/ 4`: 4/4 rounds deliver all ticks across replicas (`evidence/new-shared-bgcross.txt`). `d_storm.py ... 8 --reloads 1`: 1 POST, 0 sockets, kept. PASS.
### B2. NEW 3-step rotation (sessions.md at v0.12.0a3) as a rolling restart while a tab keeps clicking
Driver `drivers/roll.sh` + `drivers/d_roll.py`: the main tab clicks `inc` every 1 s for the whole run; a second browser context ("idle") clicks twice and
then sits; at each checkpoint `R` both reload and the driver checks count + token. Proxy `rr_proxy3.py --failover` (strict RR; a refused upstream is
skipped, like nginx's default `proxy_next_upstream error`). Replicas restart one at a time (`srv_stop` = SIGTERM, then `reflex run` again, ~2 s; 6 s gap).
```
cd $W && QA_TTL=60 QA_REFRESH=10 $W/drivers/roll.sh new rot3 KEYA "1=KEYA,KEYB" "2=KEYA,KEYB" R "1=KEYB,KEYA" "2=KEYB,KEYA" S25 R "1=KEYB" "2=KEYB" R
# old one-step procedure (a2 docs) for comparison:
cd $W && GAP=12 QA_TTL=60 QA_REFRESH=10 $W/drivers/roll.sh new rot1old KEYA "1=KEYB,KEYA" R "2=KEYB,KEYA" R "1=KEYB" R "2=KEYB" R
# 0.11.0 rolling restarts, no keys: $W/drivers/roll.sh prev rollprev - "1=-" "2=-" R "1=-" "2=-" R "1=-" "2=-" R
```
(Step 3 was run 25 s after step 2, not `session_token_max_age` later: with QA_REFRESH=10 both tabs' cookies had been renewed, i.e. re-signed with the new key,
which is the precondition the wait guarantees; waiting the real max_age would end every pre-step-2 session anyway, as documented.)
| run | clicks / final count / lost | live resets | checkpoints 1/2/3 (main, idle) | session POSTs | console | server log |
|---|---|---|---|---|---|---|
| a3 3-step, run 1 (`evidence/rot3-new.txt`) | 86 / 86 / 0 | none | kept, kept, kept (both) | 15 x 200 + 1 x 502 | one WS handshake 502 + `Session request failed: 502.` (proxy artifact: two concurrent requests both retried the same down upstream; fixed in rr_proxy3.py, then rerun) | nothing |
| a3 3-step, run 2 (`evidence/rot3b-new.txt`) | 86 / 52 / 0 | **1** at t=39 s (count 34 -> 0, new token) right after rep2's restart; idle context reset too at checkpoint 2 | kept / main kept after its live reset, idle reset / kept | 17 x 200 | none | rep2: `thread 'tokio-rt-worker' panicked ... Cannot drop pointer into Python heap without the thread being attached.` at its SIGTERM (`evidence/rot3b-rep2-granian-panic.log`) = **FINDING-024(b), unchanged**, not the rotation |
| a3 3-step, run 3 (`evidence/rot3c-new.txt`) | 87 / 87 / 0 | none | kept, kept, kept (both) | 16 x 200 | none | nothing |
| a3 OLD one-step procedure, rolling (`evidence/rot1old-new.txt`) | 68 / 51 / 0 | **1** at t=21.6 s (count 17 -> 0) inside the mixed window (rep1 `B,A`, rep2 `A`) | kept x4 after the reset | 11 x 200 | none | `Unrecognized session signing key` x1 |
| 0.11.0 rolling restarts x6 (`evidence/rollprev.txt`) | 62 / 62 / 0 | none | kept x3 | none | none | nothing |
- No loop in any run (main tab 9-11 socket opens over ~95 s = one per restart of its replica + 3 reloads).
- The OLD procedure's live reset (no reload, no error anywhere in the browser): a renewal POST carrying only the cookie (signed by rep1 with KEYB) reached
  rep2 (KEYA only) -> rep2 could not verify it, there was no credential in the body, so `session_endpoint` created a brand-new session and answered 200 with
  a new client token -> the frontend reconnected to adopt it -> fresh state. The a3 3-step procedure never enters this mixed state; the docs change is needed
  and sufficient.
### B3. a2 single-instance rotation script, prod + Redis + GRANIAN_WORKERS=3 (`drivers/run_keys_a3.sh` = run_keys_a2.sh with this pass's paths)
`mkdir -p $W/k6 && cp -r $W/dgapp/* $W/k6/ && cd $W && ./drivers/run_keys_a3.sh $SB/envs/new a3` (`evidence/keys-a3.txt`):
| round | key ring | count after reload (expected if kept) | token | server log |
|---|---|---|---|---|
| r1 | KEY1 -> KEY1 | 3 (3) kept | same | - |
| r2 | -> KEY2,KEY1 | 4 (4) kept | same | - |
| r3 | -> KEY2 | 0 (5) reset (documented: old key removed without waiting) | new | `Unrecognized session signing key` x2 |
| r4 | -> KEY2,KEY1 | 1 (1) kept | same | - |
| r5 | -> none | 0 (2) reset (generated key) | new | `REFLEX_SECRET_KEY is not set. Reflex generated a temporary key.` + `Unrecognized ...` |
| r6 | -> none | 0 (1) reset | new | same |
Identical to the a2 matrix (deploy_gaps_a2 section 6). Only console errors: the websocket failures during each restart's outage. PASS.

## C. Gate 3 — two replicas, SAME key, behind real nginx 1.24 (upstream default round robin), TLS on 127.0.0.30:443
Config `configs/nginx.conf.tmpl` = `drivers/nginx.conf.tmpl` (`configs/nginx.rendered-example.conf` is the file the first run used, plain `server` lines; rendered by `drivers/ngx.sh start <static-dir>`, prefix `$W/nginx`, self-signed cert for IP 127.0.0.30): nginx serves the
static export (`try_files $uri $uri.html $uri/index.html /404.html`) and forwards, per self-hosting.md at v0.12.0a3, `/_event` (websocket: `Upgrade`/`Connection`,
`proxy_set_header Host $http_host`), `/ping`, `/_upload`, `/_health`, `/_all_routes` and every path under `/_reflex/` to `upstream { server 127.0.0.1:8462; server 127.0.0.1:8463; }`.
The exports for this shape use the DEFAULT api_url (`fe-ngx-new` a3, `fe-ngx-prev` 0.11.0: `reflex export --frontend-only --no-zip` without REFLEX_API_URL), so the
page at `https://127.0.0.30/` rewrites `http://localhost:8000` to `wss://127.0.0.30/_event`. Replicas: `reflex run --env prod --backend-only`, GRANIAN_WORKERS=1,
Redis, the same `REFLEX_SECRET_KEY`, **no deploy_url / api_url / trusted_proxy_hops** (the doc says a proxy that keeps Host needs none).
```
for d in ngx-new ngx-prev; do mkdir -p $W/fe-$d && cp -r $W/dgapp/* $W/fe-$d/; done
(cd $W/fe-ngx-new && $SB/envs/new/bin/reflex export --frontend-only --no-zip); (cd $W/fe-ngx-prev && $SB/envs/prev/bin/reflex export --frontend-only --no-zip)
mkdir -p $W/nginx/{tmp,logs} && cd $W/nginx && openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj /CN=qa -addext "subjectAltName=IP:127.0.0.30,DNS:localhost"
DEPLOY_URL=none QA_TTL=30 QA_REFRESH=10 $W/drivers/pair.sh up new ngx-new "$KEYA" "$KEYA" none     # 0.11.0: pair.sh up prev ngx-prev - - none
UPOPTS= $W/drivers/ngx.sh start $W/fe-ngx-new/.web/build/client                                   # UPOPTS= : plain "server host:port;" lines (nginx defaults)
cd $W/drivers && NO_PROXY=localhost,127.0.0.1,127.0.0.30 $SB/envs/driver/bin/python d_replica.py https://127.0.0.30/ $W/out/up.txt --renew 40 --ignore-cert
NO_PROXY=localhost,127.0.0.1,127.0.0.30 $SB/envs/driver/bin/python d_gate1.py https://127.0.0.30/ --idle 8 --reloads 2 --ignore-cert
$W/drivers/ngx.sh stop; $W/drivers/pair.sh down
# full 3-step rotation through nginx, rolling restarts (ngx.sh default UPOPTS=max_fails=0, see below):
$W/drivers/ngx.sh start $W/fe-ngx-new/.web/build/client
cd $W && PROXY=none DEPLOY_URL=none URL=https://127.0.0.30/ IGN=--ignore-cert QA_TTL=60 QA_REFRESH=10 $W/drivers/roll.sh new ngxrot3c KEYA "1=KEYA,KEYB" "2=KEYA,KEYB" R "1=KEYB,KEYA" "2=KEYB,KEYA" S25 R "1=KEYB" "2=KEYB" R
# 0.11.0: ngx.sh start $W/fe-ngx-prev/.web/build/client; PROXY=none DEPLOY_URL=none URL=https://127.0.0.30/ IGN=--ignore-cert $W/drivers/roll.sh prev ngxrollprev - "1=-" "2=-" R "1=-" "2=-" R "1=-" "2=-" R
```
| check | a3 | 0.11.0 |
|---|---|---|
| reload persistence (6 reloads), nav /other and back | kept (count 3, same token), both upstreams used (13 / 12 backend requests) | kept |
| upload | `POST /_upload` 200, `#uploaded` = `up.txt:13` | 200 |
| bg `tick` + immediate reload / on the page | 5 / 10 | 5 / 10 |
| renewal window 40 s (QA_TTL=30 QA_REFRESH=10) + final reload | kept, 5 session POSTs all 200 | n/a |
| d_gate1 (idle 8 s, 5 clicks, reload, nav, 2nd tab) | 1 POST / 0 sockets in 8 s, 0 lost clicks, reload kept 6, tab2 own state | — |
| cookies | only `__Host-reflex_session_*` (Secure, SameSite=None, partitionKey https://127.0.0.30) — #8165 trusts the https page over plain-HTTP upstream | none |
| console / server log | console only `Disconnect websocket on page navigation`; no server warning | same |
| 3-step rotation, rolling, through nginx (`evidence/ngxrot3c-new.txt`) | 86 clicks / final 86 / **0 lost**, no reset, checkpoints kept x3 (main + idle context), 26 session POSTs all 200, 18 socket opens (one per restart + reloads), console clean, no server warning | rolling restarts x6: 62/62, kept x3 (`evidence/ngxrollprev.txt`) |
- nginx operational note (not a Reflex finding): with nginx's default passive health check (`max_fails=1 fail_timeout=10s`) the first two runs
  (`evidence/ngxrot3b-new.txt`, `evidence/ngxrot3b-nginx-no-live-upstreams-excerpt.txt`) got 27-33 websocket 502s and 7-11 session 502s from
  `no live upstreams`: when one replica restarts, nginx marks the OTHER one failed as well for up to 10 s, because a websocket's success is only recorded when it
  closes, so the replica that came back is still counted as failed (the 6-s and even a 12-s gap between restarts hit it). Reflex rode it out (0 lost clicks, state
  kept; console `Session request failed: 502.` and WebSocket 502 handshake errors). With `server ... max_fails=0;` (nginx still skips a refused upstream) the run is
  clean. self-hosting.md gives no upstream block at all; a hint that rolling restarts behind nginx want `max_fails=0` or a health-checking balancer would help.

### C2. Workers behind nginx (single upstream: `NGX_PORTS=8462 $W/drivers/ngx.sh start $W/fe-ngx-new/.web/build/client`), shared key, Redis
```
# reflex's own granian, 3 workers:
GRANIAN_WORKERS=3 DEPLOY_URL=none QA_TTL=30 QA_REFRESH=10 $W/drivers/pair.sh rep 1 new gw3 "$KEYA"
# ASGI servers started directly (app dirs exported first, as a user building the static frontend would):
for d in asgi-gr asgi-uv; do mkdir -p $W/$d && cp -r $W/dgapp/* $W/$d/ && (cd $W/$d && $SB/envs/new/bin/reflex export --frontend-only --no-zip); done
APPDIR=$W/asgi-gr REFLEX_ENV_MODE=prod REFLEX_REDIS_URL=redis://localhost:8519/0 REFLEX_SECRET_KEY=$KEYA QA_TTL=30 QA_REFRESH=10 $W/drivers/start_bg.sh $W/logs/asgi-gr-key.log \
  http://127.0.0.1:8462/ping -- $SB/envs/new/bin/granian --interface asgi --factory --workers 3 --host 127.0.0.1 --port 8462 sessapp.sessapp:app
APPDIR=$W/asgi-uv REFLEX_ENV_MODE=prod REFLEX_REDIS_URL=redis://localhost:8519/0 REFLEX_SECRET_KEY=$KEYA QA_TTL=30 QA_REFRESH=10 $W/drivers/start_bg.sh $W/logs/asgi-uv-key.log \
  http://127.0.0.1:8462/ping -- $SB/envs/replicas_a3-uv/bin/uvicorn --factory --workers 3 --host 127.0.0.1 --port 8462 sessapp.sessapp:app
cd $W/drivers && NO_PROXY=localhost,127.0.0.1,127.0.0.30 $SB/envs/driver/bin/python d_replica.py https://127.0.0.30/ $W/out/up.txt --renew 25 --ignore-cert
for k in 1 2 3; do NO_PROXY=localhost,127.0.0.1,127.0.0.30 $SB/envs/driver/bin/python d_gate1.py https://127.0.0.30/ --idle 4 --reloads $k --ignore-cert; done
```
| backend | reloads / nav / upload / bg / renewal | d_gate1 x3 | log |
|---|---|---|---|
| `reflex run --env prod --backend-only`, GRANIAN_WORKERS=3 (`evidence/gw3-replica.txt`) | kept / ok / 200 / 5,10 / kept | 0 lost clicks, reload kept, 4 POSTs all 200 | 3 workers spawned, no warnings |
| `granian --factory --workers 3`, REFLEX_ENV_MODE=prod, key (`evidence/asgi-gr-key-replica.txt`) | kept / ok / 200 / 5,10 / kept | same | clean; `reflex.lock` md5 unchanged |
| `uvicorn --factory --workers 3`, REFLEX_ENV_MODE=prod, key (`evidence/asgi-uv-key-replica.txt`) | kept / ok / 200 / 5,10 / kept | same | **one worker died at start**: `FileNotFoundError: [Errno 2] No such file or directory: '.web/app/_document.js'` in `purge_web_pages_dir` -> `empty_dir`, `Child process [5622] died`, respawned (`evidence/f025-uvicorn-document-js-traceback.txt`) = **FINDING-025 unchanged** (1 of 1 uvicorn starts here); `reflex.lock` md5 unchanged |
- FINDING-029 (workers started without a key; `evidence/f029-granian-nokey-*.txt`): granian `--workers 3` behind nginx, no key: every reload resets (dev env 3/3,
  prod env 2/3), 401 on the exchange when it reaches another worker. **Changed (browser side):** the prod build's console now says only
  `Session request failed: 401.` (no proxy hint, no hint at all); a dev frontend (`reflex run --frontend-only`, `REFLEX_API_URL=http://localhost:8462`) says
  `Session request failed: 401. The browser has no session cookie until the exchange succeeds; it is retried in the background. Backends may be using different
  REFLEX_SECRET_KEY values.` — no longer blames the proxy. **Unchanged (server side):** each granian worker with REFLEX_ENV_MODE unset still logs
  `REFLEX_SECRET_KEY is not set; browser sessions reset when \`reflex run\` restarts.` (x3, mentions `reflex run`, which was not used, and not the per-worker key);
  with REFLEX_ENV_MODE=prod the prod warning (`... servers that do not share this key reject each other's sessions ...`) x3; `Unrecognized session signing key` x3.

- 0.11.0 in the same worker shapes behind nginx (`fe-ngx-prev`): `reflex run --env prod --backend-only` GRANIAN_WORKERS=3 and `uvicorn --factory --workers 3`
  (`$SB/envs/replicas_a3-prevuv`, own 0.11 export in `$W/asgi-uvprev`): 6/6 reloads kept, nav, upload 200, bg 5/10, no worker death in that one start.

## D. #8166 adversarially on ONE healthy backend (single-port prod `reflex run --env prod` on :3466, Redis, GRANIAN_WORKERS=1, QA_TTL=60 QA_REFRESH=15)
`drivers/d_8166.py <new|ctrl> <label>` restarts the server itself through `drivers/single.sh`. Tabs: context A holds A1 + A2 (shared cookie), context B holds B1.
```
mkdir -p $W/new-single $W/ctrl-single && cp -r $W/dgapp/* $W/new-single/ && cp -r $W/dgapp/* $W/ctrl-single/; echo "hello upload" > $W/out/up.txt
redis-cli -p 8519 -n 3 flushdb; cd $W/drivers && QA_TTL=60 QA_REFRESH=15 NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python d_8166.py new new2 > $W/out/d8166-new2.txt
python3 $W/drivers/show8166.py $W/out/d8166-new2.txt          # control: redis db 4, `d_8166.py ctrl ctrl1`
```
| scenario | a3 (`evidence/d8166-a3.txt`) | a2 control (`evidence/d8166-ctrl-a2.txt`) |
|---|---|---|
| S1 restart, same key | all 3 tabs reconnect, a click registers, counts 4/6/8 kept, reload kept x3, tokens same, uploads 200 x3; 1-2 session POSTs per tab | identical |
| S2 restart with a NEW key (all open tabs) | one reset per tab (documented: old key gone), each tab's click registers at once after reconnect; uploads 200 x3 BEFORE any reload (A1/A2 did not split the cookie); reload kept x3, click, reload kept x3, uploads 200; 1-2 POSTs per tab | identical |
| S3 backend down 10 s, clicks during the outage, up with the same key | queued clicks applied on reconnect (A1 2 -> 4, B1 2 -> 3), reload kept x3, no reset | identical |
| S4 B1 paused in the debugger (suspended/hidden tab) across a key change, then resumed | B1 resumes, reconnects, one reset (key change), click registers, reload kept x2, upload 200; 2 POSTs, 3 socket opens | identical |
| S5 context A's cookies deleted mid-session | A1 click without reload works; upload without cookie 403 (expected); reload -> fresh state (expected), then kept; upload 200; A2 adopted A1's new cookie session at its next renewal (one reconnect) | identical |
| S6 legit adoption: cookies deleted, fresh tab A3 opens (new cookie session), A1/A2 renew | A1 and A2 each make **one** reconnect (1 socket open, 2 POSTs 200) and adopt A3's session (new token, fresh state), click works, upload 200, reload kept | identical |
- Totals: no loop anywhere (max 2-3 session POSTs per tab per scenario), no `cookieNotAccepted`-style stuck tab: after every scenario each tab's clicks
  register, uploads succeed (except the deliberate no-cookie upload in S5) and reloads keep state. a2 and a3 behave identically on a single backend, so
  #8166 changes nothing there. The prod console never shows the new hint (it is dev-only by design).
- Dev `reflex run` without a key, restarted with 3 tabs open (`drivers/d_devrestart.py`, `evidence/devrestart-new.txt`): one reset per tab (documented),
  reload kept afterwards, console shows only the websocket refusals during the outage — **no false "did not accept the session cookie ... different
  REFLEX_SECRET_KEY values" message** on a single dev server. Server log after the restart: `Unrecognized session signing key. Backend instances may be using
  different REFLEX_SECRET_KEY values.` x1 (pre-existing a2 wording; on one dev server the key changed because `reflex run` regenerated it).
- Reasoning check (state.js v0.12.0a3): `cookieNotAccepted` is set only when the reconnect opened to adopt the cookie's session receives a new-session
  credential, and is cleared on every disconnect. On one healthy backend that reconnect always carries a cookie the backend can verify (it was just set by
  that backend), so the flag cannot be set; I found no sequence that sets it there. Where it is set (replicas with different keys), the tab keeps working on its
  socket's session; only reloads lose state.

- Short renewal + max-age rollover (`GRANIAN_WORKERS=3 QA_TTL=30 QA_REFRESH=10 QA_MAX_AGE=60 $W/drivers/single.sh start new maxage "$KEYA"`, then
  `d_renew.py http://localhost:3466/`, which now also clicks and reloads at the end; `evidence/maxage-a3.txt`): exactly one Set-Cookie pair per 10 s
  (Max-Age 30,30,30,30,20,10, rollover at 65 s, then 30,30,30), count 3 -> 0 at the rollover (documented), after it a click registers (0 -> 1) and a reload keeps 1.
  Same as a2 (deploy_gaps_a2 section 5). No console error besides the favicon 404.

## Re-verification summary
- **FINDING-020: fixed.** Positive control a2 (same commands, same session): 781 POSTs / 863 sockets / 8 tokens in 8 s (5592 / 5661 / 60 in 60 s, 5 of 5 clicks lost);
  through real nginx RR 784 / 867. a3: 2 POSTs / 1 socket / 1 token in 8 s and 2 / 0 / 1 in 60 s, 0 clicks lost, in every shape tried (strict RR proxy, real nginx RR,
  old one-step rotation state, uniform random balancer, dev mode, short renewal). What remains with mismatched keys is the documented state loss on reload,
  plus uploads 403 (see ISSUES 1).
- FINDING-024: unchanged. granian `tokio-rt-worker panicked ... Cannot drop pointer into Python heap without the thread being attached` at SIGTERM in 2 of ~60
  a3 graceful stops (`evidence/rot3b-rep2-granian-panic.log`: that replica's tab got a new token and empty state; `evidence/keys-a3-setup-granian-panic.log`: the open tab was on another worker
  and kept its state); 0 of 16 stops on 0.11.0 here — too few to call a difference.
- FINDING-025: unchanged (1 of 1 `uvicorn --workers 3` starts: a worker died with `FileNotFoundError: '.web/app/_document.js'`, respawned).
- FINDING-029: changed — browser side fixed (prod console says only `Session request failed: 401.`; dev hint now names REFLEX_SECRET_KEY instead of the proxy),
  server side unchanged (granian worker without REFLEX_ENV_MODE still logs `REFLEX_SECRET_KEY is not set; browser sessions reset when \`reflex run\` restarts.`).

## ISSUES (reproducible from this file + drivers/)
### 1. Replicas with different keys (a forbidden config): after a reload every upload is refused with 403; nothing in the docs or the prod console links it to the keys (LOW, docs; new feature, not a regression)
```
KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})
$W/drivers/pair.sh up new new-diff "$KEYA" "$KEYB" rr_proxy.py
cd $W/drivers && echo "hello upload" > $W/out/up.txt && NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python d_uploads.py http://localhost:3460/ $W/out/up.txt 6 --reload-first 1
$W/drivers/pair.sh down
```
Actual (a3): `upload statuses: [[403], [403], [403], [403], [403], [403]]`; without the reload `[[403], [200], [403], [200], [403], [200]]`
(`evidence/a3-diffkeys-uploads.txt`). Console (prod): `Upload error: HTTP error! status: 403` only. Server: one `Unrecognized session signing key` line per replica
at first occurrence, then nothing. Cause: after #8166 the tab keeps its socket's client token (`cookieNotAccepted`) while the cookie belongs to the other replica's
session, so neither replica accepts the cookie + token pair until a renewal (3.5 days by default) or a luckier reload. sessions.md Troubleshooting "Uploads return 403"
says "The session expired or the browser has no session cookie. Reload the page"; the reload does not help here, and the "Unrecognized session signing key" item mentions
only that "reloads lose their state". 0.11.0 replicas (no keys) upload fine. Not a blocker: the docs forbid different keys and the 3-step rotation never creates the state.

## Cleanup
All replicas, proxies, nginx (127.0.0.30), dev servers and Redis 8519 stopped (process groups / `nginx -s quit` / `redis-cli shutdown`); ports 3460-3467, 8462-8467,
8519 and 127.0.0.30:443 free; every `.web/` under `$W` deleted.

## VERIFICATION (independent)
Verifier pass, worked from the sections above and `drivers/` only. Own ports 4000 (proxy / static), 9002-9003 (replicas), 4001 (dev frontend),
Redis 9019, nginx on 127.0.0.31:443. Scripts and trimmed evidence: `verify/drivers/`, `verify/evidence/`. Counting is my own: `verify/drivers/v_probe.py`
attaches a CDP `Network` listener per tab (POST `/_reflex/session`, `webSocketCreated` + handshake status, the token in each socket.io CONNECT frame,
sessionStorage token sampled every second) and is cross-checked against the proxy log.

### Setup
```
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; V=$SB/apps/replicas_a3_verify; DEST=.../replicas_a3
mkdir -p $V/{logs,out,run,drivers} && cp $DEST/verify/drivers/* $V/drivers/ && for d in fe-new fe-ctrl new-rep1 new-rep2 ctrl-rep1 ctrl-rep2 dev-new dev-ctrl; do mkdir -p $V/$d && cp -r $DEST/dgapp/* $V/$d/; done
$V/drivers/export_v.sh new; $V/drivers/export_v.sh ctrl          # static exports, REFLEX_API_URL=http://localhost:4000
setsid redis-server --port 9019 --bind 127.0.0.1 --save '' --appendonly no &
KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64}); P="NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"
```
`vpair.sh`/`vroll.sh`/`vngx.sh` are `pair.sh`/`roll.sh`/`ngx.sh` with my ports (`MODE=dev` added to vpair for dev replicas); the proxy venv is the explorer's
`$SB/envs/replicas_a3-uv` (aiohttp), used read-only. `verify/drivers/d_roll.py` is `drivers/d_roll.py` plus a per-second sample of the idle context's
token/count (`idle_trace`) and a dump of every session exchange (cookie, `Reflex-Client-Token`, response) and the first socket frames.

### 1. FINDING-020 FIXED claim — CONFIRMED
```
$V/drivers/vpair.sh up ctrl ctrl-diff "$KEYA" "$KEYB" rr_proxy.py        # a3: vpair.sh up new new-diff ...; old step-1 state: "$KEYB,$KEYA" "$KEYA"
cd $V/drivers && env $P $SB/envs/driver/bin/python v_probe.py http://localhost:4000/ gate --reloads K [--idle 60]   # K = 0..3
env $P ... v_probe.py http://localhost:4000/ twotabs --reloads K --idle 60 ; ... idle --reloads 1 --idle 135 ; ... storm --idle 60
MODE=dev DEPLOY_URL=http://localhost:4001 $V/drivers/vpair.sh up <new|ctrl> dev-diff "$KEYA" "$KEYB" rr_proxy.py
REFLEX_API_URL=http://localhost:4000 $SB/bin/srv_start.sh <venv> $V/dev-<new|ctrl> $V/logs/fe.log http://localhost:4001/ -- run --env dev --frontend-only --frontend-port 4001
```
Window = idle window after the page settled (POSTs / socket opens / distinct CONNECT-frame tokens / distinct sessionStorage tokens).
| run | 8 s window | 60 s window | clicks lost | evidence |
|---|---|---|---|---|
| **a2 control** prod, KEYA vs KEYB, reloads 0 | 0 / 0 / 0 / 1 (quiet phase) | — | 0 of 5 | `ctrl-diff-gate-r0.json` |
| **a2 control** prod, reloads 1 | **666 / 665 / 666 / 8** | — | **5 of 5** | `ctrl-diff-gate-r1.json` |
| **a2 control** prod, reloads 1, 60 s | 675 / 675 / 675 / 8 | **4991 / 4990 / 4991 / 60** | **5 of 5** | `ctrl-diff-gate-r1-60.json`; proxy log of the run: 5664 POSTs / 5665 WS opens = CDP total 5664 / 5665 (`ctrl-diff-r1-60-proxy-excerpt.txt`) |
| a2 control, old step-1 state, reloads 1 / 2 / 3 | 668/668, 0/0, 666/666 | — | 5 / 0 / 5 | `ctrl-oldrot-gate-r*.json` |
| a2 control **dev**, reloads 0 / 1 / 2 | 0/0, **658/657**, 0/0 | — | 0 / 5 / 0 | `devctrl-diff-gate-r*.json` |
| **a3** prod, KEYA vs KEYB, reloads 0 / 1 / 2 / 3 | 0 / 0 / 0 / 1 each | — | 0 of 5 each | `new-diff-gate-r*.json`; whole runs 4/3, 6/5, 8/7, 10/9 POSTs/sockets for 2-5 page loads (~2 + ~2 per load: one reconnect), proxy log total 28 / 24 = CDP sum |
| a3, reloads 1 and 3, 60 s | 0 / 0 / 0 / 1 | **0 / 0 / 0 / 1** | 0 | `new-diff-gate-r{1,3}-60.json` |
| a3, two tabs in one context, reloads 0 / 1 | tab1 0/0; tab2 2/1 (its own load's single reconnect) | tab1 0/0; tab2 2/1 | 0 of 3 per tab; tokens differ; no traffic after the clicks | `new-diff-twotabs-r*.json` |
| a3, tab idle 135 s, then 5 clicks | 0 / 0 | 0 / 0 (and 0 / 0 at 135 s) | 0 | `new-diff-idle135.json` |
| a3, reload storm (5 reloads in 5 s, `wait_until=commit`), x2 | 0 / 0 | 0 / 0 | 0 | `new-diff-storm{1,2}.json`; 14 POSTs / 13 sockets for 7 loads |
| a3, old step-1 state, reloads 1/2/3 (60 s) + storm | 0 / 0 each | 0 / 0 each | 0 | `new-oldrot-*.json` |
| a3, QA_TTL=30 QA_REFRESH=10, two tabs, 75 s, reloads 0 / 1 | tab2 2/1 | tab1 7-9 POSTs, 0 sockets; tab2 8-12 POSTs, 1 socket (one renewal per 10 s, its first POST often 401, retried) | 0 | `new-diff-ttl-twotabs-r*.json` |
| a3 **dev**, reloads 0 / 1 / 2 | 0 / 0 each | — | 0 each | `dev-diff-gate-r*.json` |
- Every a3 run: a reload resets count and token (documented for mismatched keys; strict RR always lands the reload on the wrong phase), nothing else.
- Console, a3 prod: `[error] Session request failed: 401.` once per page-load sequence (the first exchange reached the other replica) plus Chromium's
  `Failed to load resource: ... 401 (Unauthorized)`; no hint. With 10-s renewals it repeats per renewal (up to 8 per tab in ~90 s). a3 dev:
  `[error] The backend of this connection did not accept the session cookie, so this page keeps the session of its connection. Backends may be using
  different REFLEX_SECRET_KEY values.` once per page load after the first. a2 prod: `Session request failed: 401. The browser has no session cookie until the
  exchange succeeds; it is retried in the background. Check that requests to /_reflex/session reach the backend, for example through your reverse proxy.`
  once, then silence while looping; a2 dev: nothing at all during the loop. Server (a3 and a2): `Warning: Unrecognized session signing key. Backend instances may
  be using different REFLEX_SECRET_KEY values.` once per replica process.
- Could not break it: two tabs sharing the cookie, 135-s idle, reload storm, old one-step state, dev mode and 10-s renewals all stay at <= 2 POSTs + 1 reconnect per
  page load plus one POST per renewal.

### 2. 3-step rotation (sessions.md at v0.12.0a3) as rolling restarts behind the RR proxy — CONFIRMED for the rotation; NARROWED by FINDING-024
```
cd $V && QA_TTL=30 QA_REFRESH=10 $V/drivers/vroll.sh new rot3v KEYA "1=KEYA,KEYB" "2=KEYA,KEYB" R "1=KEYB,KEYA" "2=KEYB,KEYA" S35 R "1=KEYB" "2=KEYB" R
# same with labels rot3v2, rot3v3, rot3v4; runs 3 and 4 with `setsid redis-cli -p 9019 monitor > $V/logs/monitor-<lbl>.log &` around them
# same key, no rotation: vroll.sh new rollsame3 KEYA "1=KEYA" "2=KEYA" x3 R ; GAP=5 vroll.sh new rollsame4 KEYA ("1=KEYA" "2=KEYA") x6 R
```
Proxy `rr_proxy3.py --failover` (as nginx's default `proxy_next_upstream error`). Step 3 runs 41 s after step 2 finished: >= `session_token_ttl` (30 s), so
every cookie signed before step 2 was either renewed with the new key or expired, which is what the documented `session_token_max_age` wait guarantees;
max_age stays at 7 days so the state can survive (a real max_age wait ends every pre-step-2 session by design).
| run | clicks / lost | main tab checkpoints 1/2/3 | idle context | live resets | POSTs / main sockets | console / server |
|---|---|---|---|---|---|---|
| rot3v (`rot3v.txt`) | 97 / 0 | kept x3 | **reset** (found at checkpoint 1) | idle | 20 x 200 / 9 | clean / nothing |
| rot3v2 (`rot3v2.txt`, `roll-rot3v2-session-dump.json`) | 95 / 0 | kept x3 | **reset live** at t=38.2 s, right after rep2's step-2 restart | idle | 19 x 200 / 9 | clean / nothing |
| rot3v3 (`rot3v3.txt`, `monitor-rot3v3-socket-records.txt`) | 96 / 0 | kept x3 | kept x3 | **main 7 -> 0** at t=11.3 s, right after rep1's FIRST restart (the dying process ran `KEYA` only) | 17 x 200 / 10 | clean / nothing |
| rot3v4 (`rot3v4.txt`, `monitor-rot3v4-socket-records.txt`) | 96 / 0 | kept x3 | kept x3 | **main 86 -> 0** at t=93.4 s, right after rep2's step-3 restart | 18 x 200 / 10 | clean / nothing |
- No loop, no 401, no non-2xx, no lost click, no `Unrecognized session signing key` and **no granian panic** in any rotation run.
- Every live reset is the FINDING-024 mechanism, not the rotation: Redis MONITOR shows the SIGTERMed replica `DEL` one of its two
  `token_manager_socket_record_*` keys and not the other; ~15 ms later that tab reconnects to the other replica, whose `EXISTS` finds the stale record, and
  `RedisTokenManager.link_token_to_sid` mints a new token (duplicate-tab path) -> fresh state. The orphan record stays in Redis (TTL 3448 s seen) and nothing is
  logged anywhere. In rot3v2 the decoded cookies keep the same session id (`426ee1ec...`) before and after the reset, so no key or session was rejected.
  rot3v3's leak happened when a process running the original single key stopped, i.e. exactly what a same-key restart does.
- Same key, no rotation: rollsame/rollsame2/rollsame3 (14 restarts) no reset, `DEL` always ~18 ms before the reconnect's `EXISTS`; rollsame4 (12 restarts) one
  restart reset both tabs, and that rep2 logged `thread 'tokio-rt-worker' ... panicked ... Cannot drop pointer into Python heap` (`rollsame4-rep2-granian-panic.log`)
  = FINDING-024(b). `disconnect_token` / `on_disconnect` are byte-identical in 0.11.0 (pre-existing).
- New about FINDING-024: it also strikes on a clean graceful SIGTERM with no panic (4 of 50 restarts here, `rot3v3-rep1-clean-shutdown.log`). Likely cause, by
  reading: `on_disconnect` runs `disconnect_token` as a fire-and-forget task that drops the local mapping before awaiting the Redis `DEL`, so the lifespan's
  `disconnect_all` no longer sees that token, and the loop can stop before the `DEL` runs. The 4/24 vs 0/26 (non-panic) split between rotation and same-key runs
  is not significant on these samples.

### 3. Uploads 403 with mismatched keys (LOW) — CONFIRMED, docs judged misleading; one new detail
```
echo "hello upload" > $V/out/up.txt; $V/drivers/vpair.sh up new new-diff-up "$KEYA" "$KEYB" rr_proxy.py
cd $V/drivers && env $P $SB/envs/driver/bin/python v_uploads.py http://localhost:4000/ $V/out/up.txt 6 --reloads K     # K = 0..3; negative control: "$KEYA" "$KEYA"
```
- Fresh tab: `[403, 200, 403, 200, 403, 200]`; after 1, 2 or 3 reloads: 6 of 6 `403` (`new-diff-uploads-r*.json`). Same key: 6 x 200 with and without a reload
  (`new-same-uploads-r*.json`). 403 body: `The session does not authorize this client token.` Console: `Upload error: HTTP error! status: 403`.
- **New:** the page itself renders `Your session has expired. Reload the page and try again.` after the 403. The session has not expired, and the advice it
  gives (reload) turns 50 % failures into 100 %.
- Docs: "Uploads return 403" says the session expired or there is no cookie, reload, else see the first item (the cookie exchange does not reach the backend). Neither
  points at the keys; the `Unrecognized session signing key` item says only that "reloads lose their state". So yes, it misleads for this case; one clause in the
  `Unrecognized session signing key` item ("... and uploads return 403") fixes it. Severity stays LOW: the docs forbid the setup, the operator gets one
  `Unrecognized session signing key` line per replica, and the 3-step rotation never enters this state.

### 4. nginx `max_fails=1` anomaly — CONFIRMED (nginx behavior, worth one docs sentence, LOW)
```
mkdir -p $V/nginx/{tmp,logs} && (cd $V/nginx && openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 -subj /CN=qa -addext "subjectAltName=IP:127.0.0.31,DNS:localhost")
UPOPTS= $V/drivers/vngx.sh start $V/fe-new/.web/build/client          # plain "server 127.0.0.1:900x;" = max_fails=1 fail_timeout=10s
cd $V && PROXY=none DEPLOY_URL=none URL=https://127.0.0.31/ IGN=--ignore-cert QA_TTL=30 QA_REFRESH=10 $V/drivers/vroll.sh new ngx-default KEYA "1=KEYA" "2=KEYA" R "1=KEYA" "2=KEYA" R
$V/drivers/vngx.sh stop; $V/drivers/vngx.sh start ...  # default UPOPTS=max_fails=0, same vroll as ngx-mf0
```
| upstream | 502s (access log) | `no live upstreams` | connect() refused | main / idle socket opens | clicks lost, state |
|---|---|---|---|---|---|
| defaults (`ngx-default.txt`, `ngx-default-error.log`) | **20** (17 websocket, 3 session POST), 22:22:11-22:22:20 | 20 | 3 | 19 / 10 | 0, kept x2 |
| `max_fails=0` (`ngx-mf0.txt`) | 0 | 0 | 6 | 6 / 7 | 0, kept x2 |
- Error log: 9002 `temporarily disabled` at 22:22:02 (its restart), 9003 at 22:22:11 (6 s later) -> both peers out -> 502s. They last ~9 s, past 9002's
  window: the trial request nginx sends after `fail_timeout` is a websocket, and a peer's fail count is only cleared when that request finishes (at socket close),
  so the peer stays excluded for another window. Consistent with the explorer's explanation; stock nginx passive health checking, not Reflex. Reflex rides it
  out (state kept, no lost click) with extra reconnects and `Session request failed: 502.` in the console. A self-hosting note ("for rolling restarts behind
  nginx use `max_fails=0` on the upstream servers, space restarts by more than `fail_timeout`, or use active health checks") would help.

### Verdicts
- FINDING-020 FIXED: **CONFIRMED** (a2 loops 666-675 POSTs/sockets in 8 s and 4991 in 60 s with 5/5 clicks lost, prod and dev; a3 0 in every window and every attack).
- 3-step rotation: **CONFIRMED** (no loop, no lost click, no rotation-caused state loss in 4 runs), **NARROWED** by FINDING-024: each run had one live tab reset from a
  leaked Redis socket record at a replica's SIGTERM, also on clean shutdowns without a panic (pre-existing code; widen FINDING-024's description).
- Uploads 403 LOW: **CONFIRMED** (+ the page tells the user the session expired and to reload, which makes it worse).
- nginx `max_fails=1`: **CONFIRMED**, nginx behavior, docs note.

### Cleanup
Replicas, proxies, dev frontends, nginx (127.0.0.31), Redis 9019 and the MONITOR clients stopped by process group / pid / `nginx -s quit` / `redis-cli shutdown`;
ports 4000, 4001, 9002, 9003, 9019 and 127.0.0.31:443 free; every `.web/` under `$V` deleted.
