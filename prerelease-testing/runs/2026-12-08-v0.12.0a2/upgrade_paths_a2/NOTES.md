# upgrade_paths_a2 — upgrade paths and embedding shapes on reflex 0.12.0a2 (controls 0.12.0a1, 0.11.0)

Agent notes, written incrementally.
- `SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`, `SB2=$SB/a2`, work dir `W=$SB2/apps/upgrade_paths_a2`,
  `DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/upgrade_paths_a2` (this dir).
- Ports: FE/proxy 3740-3759, backends 8740-8758, Redis 8759 (`redis-server --port 8759 --save '' --appendonly no`).
- Venvs: shared read-only `$SB2/envs/new` (a2), `$SB2/envs/prev` (0.11.0), `$SB2/envs/ctrl-0.12.0a1`, driver `$SB2/envs/driver`;
  own `$SB2/envs/upgrade_paths_a2-rb` (`uv --no-config venv --seed --python 3.12`, then `python -m pip install 'reflex==0.12.0a2' 'pydantic<2.15'`):
  the "user's venv" that is rolled back with plain pip.
- App `src/rbapp/` = deploy_gaps_a2 `dgapp` (app_name `sessapp`) + state `UP`: `tok` (client token), `long_tick` bg task (240 x 0.5 s,
  `async with self`, 0.11-compatible), `items: list[str]`, `data: dict[str,int]`, buttons `#add`, `#long`.
- Drivers in `drivers/`: copies of deploy_gaps_a2 drivers (`qa.py`, `rr_proxy.py`, `start_bg.sh`, ...) plus `rb_srv.sh` (start/stop/pip) and
  `rb_drive.py` (3 tabs kept open across version switches; per phase: stale-tab observation, inc, reload, inc+add+upload, new bg task; Redis dump).

## Status log
- 05:03 setup; read campaign state, brief, runtime_gaps_a2 + deploy_gaps_a2 NOTES, a1 upgrade NOTES.
- 05:04-05:12 rollback cycle (a2, then a1 control). 05:13-05:22 mixed-version backends. 05:24-05:37 EmbedPlugin matrix. 05:38-05:44 per-pod frontends, example apps in prod. 05:45-05:52 follow-ups (3PC blocking, a1 mixed control). Section 2b sits after section 3 because it was run later.
- Rollback with plain pip in the a2 venv (`pip install --dry-run reflex==0.11.0`, `out/rb-rollback-dryrun.txt`): pip downgrades ONLY
  reflex, reflex-base and reflex-components-core (core 0.12.0a1 requires reflex-base>=0.12.0a1) and installs httpx 0.29.0;
  radix 0.12.0a1, sonner 0.10.1a1, plotly 0.11.0a1 and the other train siblings STAY (0.11.0's floors are `>=`). So a user who
  reverts with pip runs reflex 0.11.0 on the 0.12 component train.

## 1. Rollback in place, prod + Redis: a2 -> 0.11.0 (pip, same venv, keep .web + reflex.lock) -> 0.11.0 cold (rm -rf .web) -> a2 again
Commands (one server set at a time; `rb_srv.sh` = prod single port 3740, `REFLEX_API_URL=http://localhost:3740`, Redis 8759,
`REFLEX_SECRET_KEY=qa-1111...`(64), GRANIAN_WORKERS=2):
```
W=$SB2/apps/upgrade_paths_a2; RS=$W/drivers/rb_srv.sh; V=$SB2/envs/upgrade_paths_a2-rb
cd $W && setsid redis-server --port 8759 --save '' --appendonly no &
cp -r $DEST/src/rbapp $W/rb && cp -r $DEST/drivers/* $W/drivers/
$RS start $V $W/rb $W/logs/rb-1-a2-base.log
cd $W/drivers && NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python rb_drive.py http://localhost:3740/ $W/out/rb-run1.json 8759 $W/shots/rb1 \
 "rollback-warm::$RS stop; $RS pip -q reflex==0.11.0; $RS start $V $W/rb $W/logs/rb-2-prev-warm.log" \
 "rollback-cold::$RS stop; rm -rf $W/rb/.web; $RS start $V $W/rb $W/logs/rb-3-prev-cold.log" \
 "forward::$RS stop; $RS pip -q reflex==0.12.0a2; $RS start $V $W/rb $W/logs/rb-4-a2-forward.log"
$RS stop
$SB2/envs/driver/bin/python $W/drivers/rb_summary.py $W/out/rb-run1.json      # per-step table
# a1 positive control (switch venvs instead of pip): fresh copy rb-a1, `$RS start $SB2/envs/ctrl-0.12.0a1 $W/rb-a1 <log>`, then drivers/rb_a1ctrl.sh
```
Evidence: `evidence/rb-run1.json` (a2), `evidence/rb-run-a1ctrl.json` (a1 control), `evidence/rb-2-prev-warm-dropped-events.txt`,
`evidence/rb-a2tab-on-0.11-stale-A1.png`.

Per step (tabs A1, A2 in one context, B1 in another; B1 runs the 120 s `long_tick` bg task at each switch):
| step | server log | stale open tabs (no reload) | after reload | Redis |
|---|---|---|---|---|
| a2 base | clean | A1 count 3 / items i1,i2 / note; A2 2; B1 1, lt 8 | - | 9 state keys + 3 `token_manager_socket_record_*` under a2 tokens (`<32hex>.<32hex>`), TTL 1 h |
| -> 0.11.0 warm (pip rollback: reflex/base/core -> 0.11.0, radix 0.12.0a1 / sonner 0.10.1a1 / plotly 0.11.0a1 stay) | compiles and runs on the mixed graph; per stale tab: `No token provided in connection`, `Frontend version 0.12.0a2 ... does not match the backend version 0.11.0`, then `Received event from session ... with no associated token. This may indicate a bug. Event data: {... hydrate_and_load ...}` and the same for every click (`... s.inc`) | **socket connects (no banner, no console error), page keeps showing the pre-rollback values, and every click is dropped server-side**: inc in all 3 tabs -> counts stay 3/2/1 | fresh state (count 0), new UUID tokens in sessionStorage `token`; the a2 key `reflex:ws://localhost:3740/_event:token` stays next to it; events, upload (`up.txt:1234`), bg task all work | a2 socket records were DELeted at the a2 graceful shutdown; a2 state keys stay (unread) until their 1 h TTL; 0.11 writes UUID keys alongside. No unpickle error (0.11 never reads an a2 key: different token format) |
| -> 0.11.0 cold (`rm -rf .web`) | clean | reconnect, state kept (Redis), clicks work; the running bg task died with the old server (lt stays 8, not resumed) | kept | unchanged |
| -> a2 forward (pip) | `Frontend version 0.11.0 ... does not match` x3, no traceback | as a1 verified: 0.11 tabs get a new a2 token (written into the OLD `token` key) and fresh state, clicks work | **pre-rollback state comes back**: A1 count 3 / items i1,i2 (what it had on a2 BEFORE the rollback), A2 2 (it had 1 on 0.11), B1 1 / lt 8 / ltruns 1. The token shown is the pre-rollback a2 token: the a2 JS reads the a2 sessionStorage key left from before the rollback, the browser still holds the a2 session cookie (same key, not expired), and Redis still holds those keys (TTL 1 h) | 18 a2 state keys + 9 UUID keys |
- Same results on the **a1 control** (`rb-run-a1ctrl.json`: stale a1 tabs on 0.11 drop every click; forward restores A1 3 / i1,i2, A2 2, B1 lt 8).
  So both behaviours are since a1; 0.11.0 has no session-bound token, so the class is new-feature.
- reflex.lock: unchanged by the pip rollback; the 0.11 run rewrote `reflex.lock/package.json` + `bun.lock` (0.11 deps), the a2
  forward run rewrote them back, no lockfile error, no bun failure in either direction.
- No pickle/unpickle errors, no tracebacks, no error loops in any of the four server logs. Browser console: only
  `ERR_CONNECTION_REFUSED` during each 6-11 s outage and `Disconnect websocket on page navigation`.
- Root cause of the dead stale tab: 0.12 sends the client token only in the Socket.IO CONNECT auth payload (#8089, changelog
  "The backend reads the client token only from the Socket.IO CONNECT auth payload"); 0.11.0 reads it from the `?token=` query, so
  it registers the socket without a token and drops every event of it with a warning. No `/_reflex/session` POST is made by the
  stale tab (it already has its credential), so nothing tells the page.

## 2. Rolling upgrade: one 0.11.0 and one 0.12.0a2 backend on one Redis behind rr_proxy (strict round robin)
Backends are separate app copies (`mx/be-prev`, `mx/be-a2`), `reflex run --env prod --backend-only` on 8741 (0.11.0) / 8742 (a2),
GRANIAN_WORKERS=1, shared Redis 8759, shared key, `REFLEX_DEPLOY_URL=http://localhost:3741`. The proxy serves ONE static export.
```
W=$SB2/apps/upgrade_paths_a2; mkdir -p $W/mx; for d in fe-a2 fe-prev be-a2 be-prev; do cp -r $DEST/src/rbapp $W/mx/$d; done
(cd $W/mx/fe-a2 && REFLEX_API_URL=http://localhost:3741 $SB2/envs/new/bin/reflex export --frontend-only --no-zip)
(cd $W/mx/fe-prev && REFLEX_API_URL=http://localhost:3741 $SB2/envs/prev/bin/reflex export --frontend-only --no-zip)
redis-cli -p 8759 flushall; $W/drivers/mx_srv.sh start          # prints PIDMAP <pid>=v0.11,...,<pid>=a2
APPDIR=$W $W/drivers/start_bg.sh $W/logs/mx-proxy-a2fe.log http://127.0.0.1:3741/ -- $SB2/envs/deploy_gaps_a2-uv/bin/python -I \
  $W/drivers/rr_proxy.py --port 3741 --host 127.0.0.1 --static $W/mx/fe-a2/.web/build/client --up http://127.0.0.1:8741 --up http://127.0.0.1:8742
cd $W/drivers && NO_PROXY=localhost,127.0.0.1 $SB2/envs/driver/bin/python mx_drive.py http://localhost:3741/ $W/out/mx-a2fe.json 6 --pidmap "<PIDMAP>"
# reverse (old frontend still served / rolling back): same backends, proxy --static $W/mx/fe-prev/.web/build/client, out mx-prevfe.json
$W/drivers/mx_srv.sh stop
```
`mx_drive.py`: 3 tabs in own contexts, 6 rounds of reload + inc (+ upload in odd rounds; round 1 starts `long_tick` in T0). The
`be` column is the worker that ran the tab's last `inc` (`S.pid`).
### a2 frontend export (forward rolling upgrade, frontend switched first) — `evidence/mx-a2fe.json`, `evidence/mx-proxy-a2fe.log`
- A page load whose socket lands on the 0.11.0 backend is DEAD: the page shows initial values and an empty token, every event
  (hydrate, inc, long_tick) is dropped (0.11 log: `No token provided in connection` + `Received event ... with no associated token.
  This may indicate a bug.` per event, 21 in 6 rounds), no banner, no console error for it. 10 of 18 tab loads were dead.
- A page load whose socket lands on a2 works and gets the tab's earlier a2 state back (T1: 1 -> dead -> 1 -> 2 -> 3).
- `POST /_reflex/session` reaching 0.11 -> 404 + console `Session request failed: 404 ... Check that requests to /_reflex/session reach
  the backend, for example through your reverse proxy.`, retried in the background; the retry on a2 succeeds.
- Uploads: `POST /_upload` reaching the 0.11 backend returns 200 for an a2 client token: 0.11 loads the a2-written Redis state,
  runs the handler and writes it back; a2 later reads that state fine (T0 r3 upload on 0.11 -> r4 on a2 shows count 2 + the upload).
  0.11 performs no session check, so while a 0.11 replica is in rotation 0.12's session binding is not enforced for it.
  One upload from a dead tab (no token yet) reached a2 -> 400, `Upload error: HTTP error! status: 400` in the console only.
- No traceback, no unpickle error, no worker crash, no reconnect loop, no token shared between tabs, no foreign value.
### 0.11.0 frontend export (old frontend still served, or the reverse/rollback order) — `evidence/mx-prevfe.json`
- Every page load whose socket lands on a2 gets a NEW token and fresh state (0.11 JS never makes the session exchange, so it has
  no cookie); loads that land on 0.11 keep whatever token the tab holds, including an a2-issued one, and read the a2-written state
  (T1: a2 1 -> 0.11 2 -> 0.11 3 -> a2 fresh 1). a2 logs `Frontend version 0.11.0 ... does not match` per connect.
- Uploads reaching a2 -> 403 (no session cookie), console `Upload error: HTTP error! status: 403`, no UI change, no server log line;
  uploads reaching 0.11 -> 200.
- No traceback, crash, loop or cross-tab leak.
### Verdict
Safe in the data sense (fresh state at worst, no corruption, no crash, no loop, no leak; cross-version (un)pickling of this app's
state worked both ways). Not safe in the UX sense with the a2 frontend: about half the page loads are silently dead until a reload
reaches an a2 backend. Unlike 0.10's upgrade guide ("Sharing a state store between 0.9 and 0.10 instances"), the a2 tree has no
0.12 upgrade guide and no sentence about mixed 0.11/0.12 instances.

## 3. EmbedPlugin: app mounted into a host page served from another origin
Source: `reflex_base/plugins/embed.py` (byte-identical in 0.11.0 and a2), `rx.plugins.EmbedPlugin(mount_target=..., embed_origin=...)`.
The host page needs an element matching `mount_target` and `<script type="module" src="<app origin>/app/entry.client.js">`
(prod: a one-line shim re-exporting the hashed Vite entry; dev: Vite serves the source). The app runs in the host page's own
document (no iframe), on a memory router. Its only documentation in a2 is sessions.md line 133-134: "`cors_allowed_origins=["*"]`
does not count. List the host origins of an EmbedPlugin explicitly."
App `src/embapp/` = rbapp + `rxconfig.py` reading `QA_CORS` (`*`, an origin list, or unset -> default) into `cors_allowed_origins`
and `plugins=[rx.plugins.EmbedPlugin(mount_target="#reflex-root")]`. Host pages from `drivers/mk_host.sh <dir> <app origin>`.
Driver `emb_drive.py`: mount, inc x3, reload the HOST page twice, upload, navigate /other and back inside the widget.
```
W=$SB2/apps/upgrade_paths_a2; cp -r $DEST/src/embapp $W/emb-a2; cp -r $DEST/src/embapp $W/emb-prev; mkdir -p $W/shots/emb
# plain HTTP, prod single port 3744 (REFLEX_API_URL=http://localhost:3744, rewritten by the page to 127.0.0.1), host page http://127.0.0.1:3745
$W/drivers/mk_host.sh $W/host-prod http://localhost:3744; (cd $W && setsid $SB2/envs/driver/bin/python -m http.server 3745 --bind 127.0.0.1 -d $W/host-prod &)
QA_CORS="*"                     $W/drivers/emb_case.sh new  $W/emb-a2   prod a2-prod-star     http://127.0.0.1:3745/
QA_CORS="http://127.0.0.1:3745" $W/drivers/emb_case.sh new  $W/emb-a2   prod a2-prod-explicit http://127.0.0.1:3745/
                                $W/drivers/emb_case.sh new  $W/emb-a2   prod a2-prod-unset    http://127.0.0.1:3745/
(same three with `prev $W/emb-prev ... prev-prod-*`; a1: `ctrl-0.12.0a1 $W/emb-a1 prod a1-prod-star`)
# dev (vite 3746 / backend 8746), host page http://127.0.0.1:3747 from `mk_host.sh $W/host-dev http://localhost:3746`
QA_CORS=... $W/drivers/emb_case.sh new $W/emb-a2 dev a2-dev-{unset,star,explicit} http://127.0.0.1:3747/
# HTTPS, cross-site: host page https://localhost:3749 (rr_proxy --tls --static host-https), app https://127.0.0.1:3748 (rr_proxy --tls -> 3744)
openssl req -x509 -newkey rsa:2048 -nodes -keyout $W/certs/key.pem -out $W/certs/cert.pem -days 2 -subj /CN=localhost -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"
$W/drivers/mk_host.sh $W/host-https https://127.0.0.1:3748
setsid $SB2/envs/deploy_gaps_a2-uv/bin/python -I $W/drivers/rr_proxy.py --port 3749 --host 127.0.0.1 --tls $W/certs/cert.pem $W/certs/key.pem --static $W/host-https --up http://127.0.0.1:9 &
setsid $SB2/envs/deploy_gaps_a2-uv/bin/python -I $W/drivers/rr_proxy.py --port 3748 --host 127.0.0.1 --tls $W/certs/cert.pem $W/certs/key.pem --up http://127.0.0.1:3744 &
API_URL=https://127.0.0.1:3748 QA_CORS="*" $W/drivers/emb_case.sh new $W/emb-a2 prod a2-prod-https-star https://localhost:3749/ --ignore-cert
API_URL=https://127.0.0.1:3748 QA_CORS="https://localhost:3749" $W/drivers/emb_case.sh new $W/emb-a2 prod a2-prod-https-explicit https://localhost:3749/ --ignore-cert
API_URL=https://127.0.0.1:3748 QA_CORS="*" $W/drivers/emb_case.sh prev $W/emb-prev prod prev-prod-https-star https://localhost:3749/ --ignore-cert
```
Results (`evidence/emb-<label>.json`; count after inc x3 / after host reload 1 / 2; upload; session POSTs):
| shape | cors_allowed_origins | 0.11.0 | 0.12.0a1 | 0.12.0a2 |
|---|---|---|---|---|
| prod, HTTP, host 127.0.0.1:3745 -> app 127.0.0.1:3744 (same-site, cross-origin) | `["*"]` | 3/3/3, token kept (sessionStorage), upload 200 | 3/0/0, upload 403, session 403 x2 | **3/0/0: new token on every host reload; upload 403**; session 403 x2; console `Session request failed: 403. The backend does not trust the origin http://127.0.0.1:3745; add it to deploy_url or cors_allowed_origins to persist the browser session.` + `Upload error: HTTP error! status: 403`; server log: nothing |
| same | host origin listed | 3/3/3, upload 200 | - | 3/3/3, token kept, upload 200, session 200 x1, cookies `__Host-` (partitioned) + plain Lax |
| same | unset (default) | not mounted: the module script is blocked by CORS (`No 'Access-Control-Allow-Origin' header`) | - | identical to 0.11.0 (prod default narrows CORS to deploy_url / own origin since 0.11) |
| prod, HTTPS via TLS proxy, host https://localhost:3749 -> app https://127.0.0.1:3748 (cross-site) | `["*"]` | 3/3/3, upload 200 | - | **3/0/0, upload 403**, session 403 x2, same console lines, no cookie |
| same | host origin listed | - | - | 3/3/3, upload 200, session 200, `__Host-` cookie partitioned by https://localhost |
| dev, HTTP, host 127.0.0.1:3747 -> vite localhost:3746 / backend 127.0.0.1:8746 | unset, `["*"]`, listed | - | - | all 3/3/3, upload 200, session 200 (dev trusts loopback origins) |
- In every mounted case the widget's memory router navigates /other and back without touching the host URL, and the host page's
  own markup stays. Console noise common to all: host-page favicon 404, React Router `No HydrateFallback` warning (known benign).
- Dev with the host page on the LAN address (http://192.0.2.2:3747 -> app http://localhost:3746): Chromium's Private Network
  Access blocks the module script (`The request client is not a secure context and the resource is in more-private address
  space loopback`): an environment/browser limit, not pursued (a real LAN embed would point the script at the LAN address, where
  Vite's default CORS then decides).
- **Upgrade-guide gap (issue)**: a 0.11 app embedded with `cors_allowed_origins=["*"]` (the 0.11 docstring's "allows any origin";
  needed in 0.11 prod because the default blocks the embed script) mounts and handles events on 0.12, but loses its state on every
  host-page reload and every `rx.upload` fails with 403. Only the host page's browser console says so; the server logs nothing.
  The a2 tree has no 0.12 upgrade guide; the only hint is the sessions.md line above, which does not say what breaks.
  Sentence the upgrade guide should carry:
  > If you embed your app with `EmbedPlugin`, list every host page origin in `cors_allowed_origins`, for example
  > `cors_allowed_origins=["https://www.example.com"]`. Reflex 0.12 does not issue browser sessions to an origin that only
  > `"*"` matches, so with `cors_allowed_origins=["*"]` the embedded app starts over on every host page reload and every
  > `rx.upload` fails with 403.

### 2b. Each pod serves its own frontend (single-port prod 0.11.0 on 8743 + a2 on 8744, proxy round-robins EVERY path) — `evidence/mx-all.json`
```
for spec in "prev 8743 be-prev" "new 8744 be-a2"; do set -- $spec; REFLEX_REDIS_URL=redis://localhost:8759 REFLEX_SECRET_KEY=<key> GRANIAN_WORKERS=1 \
  REFLEX_API_URL=http://localhost:3742 $SB/bin/srv_start.sh $SB2/envs/$1 $W/mx/$3 $W/logs/mxall-$1.log http://localhost:$2/ping -- \
  run --env prod --frontend-port $2 --backend-port $2; done
APPDIR=$W $W/drivers/start_bg.sh $W/logs/mxall-proxy.log http://127.0.0.1:3742/ping -- $SB2/envs/deploy_gaps_a2-uv/bin/python -I \
  $W/drivers/rr_proxy.py --port 3742 --host 127.0.0.1 --up http://127.0.0.1:8743 --up http://127.0.0.1:8744
cd $W/drivers && $SB2/envs/driver/bin/python mx_drive.py http://localhost:3742/ $W/out/mx-all.json 6 --pidmap <pids>
```
- No tab ever hydrated: 124 of 279 `/assets/*` requests hit the pod of the other version (different hashed names) -> 404, the
  page stays blank, no websocket is opened. Generic to any hashed-asset SPA when two builds sit behind one per-request balancer
  (same-version pods build identical names); not Reflex-specific. Context for the upgrade guide: during a mixed rollout serve
  the frontend from one place, or route sticky per pod.

## 4. Prod runs of the upgraded reflex-examples apps on a2 (nba, upload, lorem-stream) with the a1 upgrade drivers
App dirs copied (tar, without .web/.states) from the a1 staged work dir `$SB/apps/upgrade/up/apps/{nba,upload,lorem-stream}` (already
upgraded from 0.11.0 to a1 there, QA patches applied, `reflex.lock` kept), drivers from `$SB/apps/upgrade/up/scripts` (the a1-patched
`drive_upload.py` / `drive_lorem.py`). Own venv `$SB2/envs/upgrade_paths_a2-ex` (`uv --no-config venv --seed --python 3.12`, then
`python -m pip install 'reflex==0.12.0a2' 'pydantic<2.15' pandas==3.0.1 plotly==6.6.0 statsmodels==0.14.6 scipy==1.17.1 'lorem_text>=2.1'`).
```
mkdir -p $W/ex; for a in nba upload lorem-stream; do (cd $SB/apps/upgrade/up/apps && tar --exclude=.web --exclude=.states --exclude=__pycache__ -cf - $a) | (cd $W/ex && tar -xf -); done
(cd $SB/apps/upgrade/up && tar --exclude=__pycache__ -cf - scripts) | (cd $W/ex && tar -xf -)
$W/drivers/ex_prod.sh nba; $W/drivers/ex_prod.sh upload; $W/drivers/ex_prod.sh lorem-stream    # prod single port 3750, --loglevel debug
```
| app | a2 prod | a1 record (dev/prod) |
|---|---|---|
| nba (QA_NBA_EXTRAS=1) | 13 pass / 1 fail / 0 anomaly; the fail is the gridjs summary check against the synthetic 120-row CSV (data artifact, fails identically on every version); 0 unexpected console, 0 bad requests; #7226 plot titles pass | 13/1/0 |
| upload (QA_UPLOAD_EXTRAS=1; app config says `env=rx.Env.DEV`, `--env prod` wins: "Creating Production Build" logged) | 21/0/0; the 1 bad request is the driver's deliberately aborted `/_upload` | 21/0/0 |
| lorem-stream | 18/0/0 (bg streams, pause/resume/kill, reload mid-stream, 2nd tab, duplicated tab) | 18/0/0 |
Server logs: SitemapPlugin "enabled by default" notice, lorem-stream `Page index is being redefined with the same component` (app adds
the page twice) and one `Attempting to send delta to disconnected client <full token>` at shutdown while a stream ran. No traceback.
Evidence: `evidence/ex/<app>-prod-a2-checks.txt`. PASS.

## ISSUES (repro from this directory alone)
Prelude: `SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; W=$SB2/apps/upgrade_paths_a2;
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/upgrade_paths_a2; mkdir -p $W/run $W/logs $W/out $W/shots/emb $W/drivers && cp $DEST/drivers/* $W/drivers/`
(`rr_proxy.py` runs in `$SB2/envs/deploy_gaps_a2-uv`, recipe in deploy_gaps_a2/NOTES.md "ISSUES" prelude.)

### I-1. EmbedPlugin app with `cors_allowed_origins=["*"]` (valid 0.11 config) loses its state on every host-page reload and every upload returns 403 on 0.12 (MEDIUM, regression yes, since a1)
Section 3 commands, `a2-prod-star` vs `prev-prod-star` (and `a2-prod-https-star` vs `prev-prod-https-star`).
Expected (0.11.0): 3/3/3 across two host reloads, upload `up.txt:777`. Actual (a2, a1): 3/0/0 with a new client token on every host
reload, `POST /_reflex/session` 403 (`{"detail": "Session exchange requires a trusted Origin."}`), `POST /_upload` 403 (`The session
does not authorize this client token.`), console `Session request failed: 403. The backend does not trust the origin <host>; add it to
deploy_url or cors_allowed_origins to persist the browser session.` and `Upload error: HTTP error! status: 403`. The server logs
nothing. Listing the host origin fixes both. Proposed upgrade-guide sentence in section 3.

### I-2. A 0.12 page whose socket reaches a 0.11.0 backend (mixed rolling deploy, or tabs left open across a rollback) looks connected but silently drops every event (MEDIUM for rolling deploys, LOW for rollbacks; since a1; new-feature)
Section 2 (a2 export, mixed backends: 10 of 18 loads dead) and section 1 step "-> 0.11.0 warm" (all 3 stale tabs drop clicks;
a1 control identical). 0.11 logs `No token provided in connection` + `Received event from session ... with no associated token. This may
indicate a bug.` per event; the page shows no banner and no console error. Cause: #8089 moved the client token into the Socket.IO
CONNECT auth payload, which 0.11.0 does not read. Sentence the 0.12 upgrade guide should carry:
> Upgrade every backend of an app together and do not serve the 0.12 frontend while 0.11 backends still take traffic: a 0.12 page
> sends its client token where 0.11 does not look for it, so a page whose connection reaches a 0.11 backend shows its initial values
> and ignores every click without an error. After rolling back to 0.11, ask users to reload open tabs.

### I-3. Re-upgrading after a rollback restores each tab's pre-rollback 0.12 state, discarding what was done on 0.11 (LOW, since a1, new-feature)
Section 1 "-> a2 forward" (`evidence/rb-run1.json`, a1 control `evidence/rb-run-a1ctrl.json`): after the reload, A1 shows count 3 /
items i1,i2 and B1 lt 8 from BEFORE the rollback; A2 shows 2 although it had 1 on 0.11. The 0.12 sessionStorage key
(`reflex:<ws url>:token`) survives the 0.11 period next to 0.11's `token`, the session cookie is still valid, and Redis still holds
the 0.12 keys (`redis_token_expiration` 1 h). Users see data that is minutes to an hour old reappear with no indication.

## 5. Follow-ups run after the main sections
- **Mixed-version a1 control** (`evidence/mx-a1fe-ctrl.json`): same shape as section 2 with `$SB2/envs/ctrl-0.12.0a1` (dir `mx/be-a1`,
  own a1 export `mx/fe-a1` built with `REFLEX_API_URL=http://localhost:3741`) next to 0.11.0: 10 of 18 loads dead, 21 dropped-event
  warnings in the 0.11 log, session 404 then 200: identical to a2 -> I-2 is since a1.
- **EmbedPlugin, cross-site HTTPS, host origin listed, third-party cookies restricted** (`emb_drive.py ... --block-3pc` = persistent
  profile with `profile.block_third_party_cookies=true, cookie_controls_mode=1`; `--3pc-phaseout` = `--test-third-party-cookie-phaseout`):
  both 3/3/3, upload 200, session 200; the `__Host-` cookie is partitioned by https://localhost and Chromium keeps it in both modes.
  The embed keeps its client token in the HOST page's sessionStorage (first-party), so it does not hit the iframe failure
  deploy_gaps_a2 recorded for blocked storage. PASS (`evidence/emb-a2-prod-https-explicit--block-3pc.json`, `...--3pc-phaseout.json`).
```
API_URL=https://127.0.0.1:3748 QA_CORS="https://localhost:3749" $W/drivers/emb_case.sh new $W/emb-a2 prod a2-prod-https-explicit--block-3pc https://localhost:3749/ --ignore-cert --block-3pc
```

## Benign / adjacent observations
- pip rollback (`pip install reflex==0.11.0` into the a2 venv) leaves the 0.12 component train in place (radix 0.12.0a1, sonner
  0.10.1a1, plotly 0.11.0a1, ...); reflex 0.11.0 compiled and ran this app on it with no warning. Switching venvs (a1 control) behaves
  the same for state and tabs.
- Graceful shutdown DELetes the stopping version's `token_manager_socket_record_*` keys in both directions; state keys of the other
  version stay unread until `redis_token_expiration` (1 h). Nothing breaks.
- A bg task running at a version switch dies with the server and is not resumed (same as any restart).
- Cross-version Redis state: 0.11.0 read and rewrote state that a2 had saved (uploads routed to the 0.11 replica), and a2 read it
  back; no unpickle error in either direction for this app's state (ints, str, list[str], dict[str,int], SharedState, substates).
- 0.11's `Received event ... with no associated token. This may indicate a bug.` is the only server-side trace of I-2; it blames a bug.
- `start_bg.sh` waits with plain `curl` (no `-k`): with a TLS listener it waits 120 s and prints TIMEOUT although the proxy is up.

## Cleanup
All servers, proxies, http.servers and Redis 8759 stopped by process group; ports 3740-3750 / 8740-8759 free; every `.web` under
`$W` deleted (`rb`, `rb-a1`, `mx/*`, `emb-*`, `ex/*`). Own venvs kept: `$SB2/envs/upgrade_paths_a2-rb` (now reflex 0.12.0a2 again),
`$SB2/envs/upgrade_paths_a2-ex`.

## Not covered
- Firefox / WebKit (only Chromium here): Safari's handling of the partitioned `__Host-` cookie and of the plain-HTTP cookie in a
  cross-site embed, and Firefox's Total Cookie Protection for the embed shapes, are not tested.
- Dev mode for the rollback and mixed shapes; EmbedPlugin with a non-loopback dev host page (blocked by Chromium Private Network
  Access before Reflex is involved); `REFLEX_EMBED_ORIGIN` / `dev_preview` variants; 0.11.0 dev embed baseline (a2 dev passed in all
  three configs, so no baseline was needed).
- Rolling rollback with a key change between versions, and a rollback with Redis flushed (the 0.10 guide's advice) were not run.

## VERIFICATION (independent)
Verifier: own work dir `V=$SB2/apps/verify_upgrade_paths_a2` (fresh copies of `src/embapp`, `src/rbapp`, `drivers/`), own ports
(app 4040 / host page 4041 / rollback 4042 / mixed proxy 4044, backends 9041 (0.11.0) + 9042 (a2), Redis 9049). The drivers were
copied and only re-pointed (`sed -e 's#apps/upgrade_paths_a2#apps/verify_upgrade_paths_a2#' -e 's/3744/4040/;s/3746/4043/;s/8746/9040/;s/3740/4042/;s/8759/9049/'`,
mx_srv.sh also `8741->9041, 8742->9042, 3741->4044`). Venvs: shared `$SB2/envs/new` (a2), `prev` (0.11.0), `ctrl-0.12.0a1`, each
checked with `import reflex; reflex.__file__` from `$SB` (not the checkout). Rollback done by switching venvs on one app dir (as the
reporter's a1 control), not by pip. Evidence: `verify/` (JSON outputs, summaries, 0.11 log excerpt, emb_upfirst.py, 1 screenshot).
All processes stopped by process group, ports 4040-4049 / 9040-9049 free, every `.web` under `$V` deleted.

### ISSUE 0 (I-1, EmbedPlugin + `cors_allowed_origins=["*"]`): RECLASSIFIED: intended, documented behavior; upgrade-notes gap, LOW
```
V/drivers/mk_host.sh V/host-prod http://localhost:4040; setsid envs/driver/bin/python -m http.server 4041 --bind 127.0.0.1 -d V/host-prod &
QA_CORS='*'                         V/drivers/emb_case.sh new           V/emb-a2   prod a2-prod-star          http://127.0.0.1:4041/
QA_CORS='*'                         V/drivers/emb_case.sh prev          V/emb-prev prod prev-prod-star        http://127.0.0.1:4041/
QA_CORS='*'                         V/drivers/emb_case.sh ctrl-0.12.0a1 V/emb-a1   prod a1-prod-star          http://127.0.0.1:4041/
QA_CORS='*,http://127.0.0.1:4041'   V/drivers/emb_case.sh new           V/emb-a2   prod a2-prod-star-plus-host http://127.0.0.1:4041/
QA_CORS='http://127.0.0.1:4041'     V/drivers/emb_case.sh new           V/emb-a2   prod a2-prod-explicit      http://127.0.0.1:4041/
# upload BEFORE any host reload (server left running by the previous emb_case): 
(cd V/drivers && NO_PROXY=localhost,127.0.0.1 envs/driver/bin/python emb_upfirst.py http://127.0.0.1:4041/ V/out/emb-a2-upfirst-star.json)
```
- Reproduced exactly: a2 `*` 3/0/0, new token per host reload, session POST 403 x2, upload 403, console `Session request failed: 403.
  The backend does not trust the origin http://127.0.0.1:4041; add it to deploy_url or cors_allowed_origins ...`, nothing in the
  server log at info (no log call on that path). 0.11.0: 3/3/3, token kept, upload 200. a1: identical to a2 (since a1).
- Broader than written: the upload fails from the FIRST page load, without any reload (`emb-a2-upfirst-star.json`,
  `emb-a1-upfirst-star.json`: inc works, upload 403, no cookie at all). Events within one page lifetime work.
- Fix holds: host origin listed (`explicit`) and `"*"` plus the host origin (`star-plus-host`) both give 3/3/3, upload 200, session
  200, `__Host-` partitioned + plain Lax cookies. So users can keep `"*"` and add the host.
- Not a defect: the wildcard exclusion is a deliberate session-fixation guard, `reflex/session_middleware.py:51-69` (docstring line 54:
  "A wildcard CORS policy cannot authorize credential exchange"; `_origin("*")` returns "" at line 42) -> `session_endpoint` 403 at
  lines 373-377. It is documented in the a2 tree: `docs/api-routes/sessions.md:130-134` ("`cors_allowed_origins=["*"]` does not
  count. List the host origins of an EmbedPlugin explicitly.") and its Troubleshooting entries ("The browser console says the backend
  does not trust the origin. Add that origin ..."; "Uploads return 403 ... no session cookie"), and the 0.12.0a1 changelog's browser
  sessions entry points to that guide "for configuration and migration". The browser console names the exact fix.
- What remains real (docs/diagnostics, LOW): the guide's own `## Upgrading` checklist (sessions.md:54-81) does not list it, the
  changelog has it under Features rather than Breaking Changes, the `cors_allowed_origins` docstring
  (`reflex_base/config.py:182`) says nothing about sessions, there is no 0.12 upgrade guide yet, and the backend logs nothing for the
  403s (an operator who only reads server logs sees no cause). The reporter's proposed sentence fits the Upgrading checklist.

### ISSUE 1 (I-2, 0.12 page on a 0.11.0 backend): CONFIRMED (MEDIUM, new-feature: cross-version break from #8089, since a1)
```
redis-server --port 9049 --save '' --appendonly no &; RS=V/drivers/rb_srv.sh
$RS start $SB2/envs/new V/rb V/logs/rb-1-a2-base.log
(cd V/drivers && rb_drive.py http://localhost:4042/ V/out/rb-verify.json 9049 V/shots/rb \
  "rollback-warm::$RS stop; $RS start $SB2/envs/prev V/rb V/logs/rb-2-prev-warm.log" \
  "forward::$RS stop; $RS start $SB2/envs/new V/rb V/logs/rb-3-a2-forward.log"); $RS stop
# mixed: a2 export for http://localhost:4044, 0.11.0 on 9041 + a2 on 9042 (backend-only, Redis 9049), rr_proxy 4044
(cd V/mx/fe-a2 && REFLEX_API_URL=http://localhost:4044 envs/new/bin/reflex export --frontend-only --no-zip)
TAG=mxv V/drivers/mx_srv.sh start; APPDIR=V V/drivers/start_bg.sh V/logs/mx-proxy-a2fe.log http://127.0.0.1:4044/ -- \
  envs/deploy_gaps_a2-uv/bin/python -I V/drivers/rr_proxy.py --port 4044 --host 127.0.0.1 --static V/mx/fe-a2/.web/build/client \
  --up http://127.0.0.1:9041 --up http://127.0.0.1:9042
(cd V/drivers && mx_drive.py http://localhost:4044/ V/out/mx-verify-a2fe.json 4 --pidmap <PIDMAP printed by mx_srv.sh>); V/drivers/mx_srv.sh stop
```
- Rollback: the 3 stale a2 tabs on 0.11.0 keep 3/2/1 for 30 s, every click is dropped (`stale_after_inc` unchanged), no banner, no
  console error, no `/_reflex/session` POST; 0.11 log per tab `No token provided in connection`, `Frontend version 0.12.0a2 ...
  does not match`, then `Received event ... with no associated token. This may indicate a bug.` (6 lines; `verify/prev-backend-dropped-events.txt`).
  A reload fixes it (0.11 UUID token, fresh state, events/upload/bg task work). `verify/rb-verify-summary.txt`.
- Mixed rolling deploy: 6 of 12 tab loads dead (empty token, count stuck at 0), 13 dropped-event warnings in the 0.11 log, no traceback.
  Narrowing of "without an error": a FRESH load whose `/_reflex/session` POST lands on 0.11 does log `Session request failed: 404 ...
  Check that requests to /_reflex/session reach the backend, for example through your reverse proxy` (misleading: it blames the
  proxy). Stale tabs after a rollback log nothing. The driver's "shared token ['', '', '']" / "foreign value?" flags are artifacts of
  the empty token of dead loads, not leaks.
- Root cause: `packages/reflex-frontend/src/utils/state.js:316-330` (socket URL carries no token) and `:1501-1510` (`bootAuth` sends
  `token: getToken()` only in the CONNECT auth payload); 0.11.0 `reflex/app.py:2648-2657` reads the token only from `?token=` and
  `:2801-2805` drops every event of a socket without one. 0.11.0 reads the auth payload (boot event, state-schema hash at 2618-2640)
  but the schema hash matches for an unchanged app, so its STATE_MISMATCH reload never fires. Not refutable as an environment quirk;
  the 0.10 upgrade guide's precedent ("Sharing a state store between 0.9 and 0.10 instances": upgrade every instance together, clear
  the store when rolling back) shows Reflex documents this class; 0.12 has no such sentence. Severity medium for rolling deploys (the
  default k8s strategy), low for rollbacks (a reload fixes it).

### ISSUE 2 (I-3, re-upgrade restores pre-rollback state): CONFIRMED, NARROWED (LOW, new-feature, since a1)
- Same run as ISSUE 1 (`forward` phase): after the reload A1 3 / i1,i2 / a1-note, A2 2 / i1, B1 1 / lt 8 / ltruns 1 with the
  pre-rollback a2 tokens; the 0.11-period state (A1 count 1 + upload) is abandoned.
- Additional loss the claim does not state: after the re-upgrade, the still-open 0.11-JS tabs get a new a2 token (written into the
  legacy `token` key) and their clicks work (count 1 each); on reload that work is discarded too, because the a2 client prefers its
  namespaced key. In a plain 0.11 -> 0.12 upgrade (no earlier 0.12 key in the tab) the legacy-key fallback keeps it, so this only
  happens after a 0.12 -> 0.11 -> 0.12 cycle.
- Narrowed: with the store cleared at rollback (the 0.10 guide's advice; `redis-cli flushall` in the rollback phase,
  `verify/rb-verify-flush-summary.txt`) the forward reload shows FRESH state (0 / empty) under the old a2 token, no resurrection.
  So stale data reappears only when the shared store is kept across the rollback and the re-upgrade comes within
  `redis_token_expiration` (1 h default) and the browser tab was never closed (sessionStorage).
- Root cause: `packages/reflex-frontend/src/utils/state.js:192-202` (`getToken` reads `reflex:<ws url>:token` before the legacy
  `token` key at line 241; 0.11 JS writes only the legacy key, so the pre-rollback 0.12 key wins), plus the still-valid session
  cookie and the 0.12 state keys left in Redis.

No FIXED claims were assigned to this cluster.
