# downstream_a2 — reflex 0.12.0a2 downstream re-verification (2026-12-08)

RESULT: FINDING-001, FINDING-003 and the rxe MCP read-only failure are FIXED by rxe 0.9.15 on reflex 0.12.0a2 (controls on a1 + rxe 0.9.14
still reproduce). Gaps filled: tokens across the upgrade behave as the guide says; shipped demos, vauth OIDC, xy 0.0.10 and
reflex-workflow/otel all work on a2. No new issue; anomalies listed per section.

Cluster key `downstream_a2`. Ports FE 3600-3639, BE 8600-8639 (Redis on 8629 and mock IdP on 8638 per the fixture, account stub 8637, Postgres 8635).
`SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`, `SB2=$SB/a2`, `W=$SB2/apps/downstream_a2`,
`DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/downstream_a2`, `A1=/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/enterprise`.
Every reflex command runs with `CI=true REFLEX_TELEMETRY_ENABLED=false` (srv_start.sh sets telemetry off).
Clients use `NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1` (never in the server env).

## Venvs
- shared (read-only): `$SB2/envs/new-ent` (reflex 0.12.0a2 + rxe[mcp] 0.9.15, authlib 1.10.0b1), `$SB2/envs/prev-ent` (0.11.0 + rxe 0.9.15),
  `$SB/envs/enterprise-demo-new` (control: a1 + rxe 0.9.14 + demo deps), `$SB/envs/enterprise-demo-prev` (0.11.0 + rxe 0.9.14 + demo deps), `$SB2/envs/driver`.
- own: `$SB2/envs/downstream_a2-entdemo-new` / `-entdemo-prev` = `uv pip freeze` of `$SB2/envs/new-ent` / `prev-ent` + `faker==36.2.2 pandas aiosqlite greenlet`:
  ```
  cd $SB && for v in new prev; do uv --no-config pip freeze --python $SB2/envs/$v-ent/bin/python > $W/freeze-$v-ent.txt; uv --no-config venv $SB2/envs/downstream_a2-entdemo-$v --python 3.12; uv --no-config pip install --python $SB2/envs/downstream_a2-entdemo-$v/bin/python --only-binary :all: -r $W/freeze-$v-ent.txt faker==36.2.2 pandas aiosqlite greenlet; done
  ```
  Result: entdemo-new = reflex 0.12.0a2 + rxe 0.9.15; entdemo-prev = reflex 0.11.0 + rxe 0.9.15.

## 1. FINDING-001 (ModelWrapper/SSRM 403) and FINDING-003 (Add dialog drops bools) — control first
App: a1's `entgrid` copied to `$W/eg-ctrl`, `$W/eg-a2` (fresh `entgrid.db`); copy in `$DEST/entgrid/`. Drivers copied from `$A1/drivers` to
`$W/drivers` (copies in `$DEST/drivers/`; they write `$W/out/` and `$W/shots/`). New: `drivers/drive_add2.py <url> <label> <db> tick|untick`
(drive_add with the tick optional, to check an unticked bool stays False), `tools/static_serve.py <dir> <port>` (static server for an export).
```
NP="NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"; D=$SB2/envs/driver/bin/python
# dev (control: VENV=$SB/envs/enterprise-demo-new APP=$W/eg-ctrl; a2: VENV=$SB2/envs/downstream_a2-entdemo-new APP=$W/eg-a2)
cd $SB && CI=true $SB/bin/srv_start.sh $VENV $APP $W/logs/eg-<x>-dev.log http://localhost:3600/ -- run --frontend-port 3600 --backend-port 8600 --loglevel debug
env $NP $D -I $W/drivers/drive_entgrid.py http://localhost:3600 <label>
env $NP $D -I $W/drivers/drive_add2.py http://localhost:3600 <label> $APP/entgrid.db tick     # and untick
env $NP $D -I $W/drivers/drive_edit.py http://localhost:3600 <label> $APP/entgrid.db
env $NP $D -I $W/drivers/probe_credentials.py http://localhost:3600 <label> $W/out/probe-credentials-<label>.json
# prod single port: account stub first (PyPI rxe refuses prod for a logged-out user)
cd $SB && QA_ACCOUNT_PORT=8637 QA_FIXTURE_TOKEN=qa-fixture-token QA_ACCOUNT_AUDIT=$W/logs/account-stub.jsonl setsid $D -I /home/user/reflex-testing/prerelease-testing/fixtures/enterprise/account_stub.py &
REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8637 REFLEX_API_URL=http://localhost:3601 CI=true $SB/bin/srv_start.sh $VENV $APP $W/logs/eg-a2-prod.log http://localhost:3601/ -- run --env prod --frontend-port 3601 --backend-port 3601
# exported frontend on another origin (3602) than the backend (8602)
cd $APP && REFLEX_TELEMETRY_ENABLED=false REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8637 REFLEX_API_URL=http://localhost:8602 CI=true $VENV/bin/reflex export --frontend-only --no-zip
cd $SB && setsid $D -I $W/tools/static_serve.py $APP/.web/build/client 3602 &
REFLEX_DEPLOY_URL=http://localhost:3602 REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8637 REFLEX_API_URL=http://localhost:8602 CI=true $SB/bin/srv_start.sh $VENV $APP $W/logs/eg-<x>-backendonly.log http://localhost:8602/ping -- run --env prod --backend-only --backend-port 8602
```
| run | /model, /ssrm | add (ticked bool) | add (unticked) | inline edit (drive_edit) |
|---|---|---|---|---|
| CONTROL a1 + rxe 0.9.14 dev 3600/8600 | **0 rows**, 403 `{"detail":"The session does not authorize this client token."}` | **owes_me=0** [FAIL] | — | — |
| CONTROL a1 + rxe 0.9.14, export on 3602 + backend-only 8602 | **0 rows, 403** (the case a1 only inferred: CONFIRMED) | — | — | — |
| a2 + rxe 0.9.15 dev 3600/8600 | 20 / 20 rows, all data requests 200 | owes_me=1 PASS | owes_me=0 PASS | age 77 persisted PASS |
| a2 + rxe 0.9.15 prod single port 3601 | 20 / 20 | 1 PASS | 0 PASS | PASS (fresh db) |
| a2 + rxe 0.9.15 export 3602 + backend-only 8602 | 20 / 20 | 1 PASS | 0 PASS | PASS (age reset to 20 first) |
- probe_credentials on a2 dev: replaying the grid request with `credentials:'same-origin'` still 403 (reflex enforcement unchanged), `include` 200;
  rxe 0.9.15 `utils.fetch` now defaults to `credentials: 'include'` (rxe #318). Compile warning "form control with id 'owes_me' has no name"
  present in the control log (2x), gone on a2 (rxe now `rx.checkbox(name=field)` + "on"/absent -> bool in `on_add`).
- Browser cookies on a2 dev: `__Host-reflex_session_<h>` (SameSite=None, HttpOnly) AND `reflex_session_<h>` (SameSite=Lax, HttpOnly) — the
  #8132 plain-HTTP companion cookie is set even on http://localhost (sessions_a2 owns #8132; noted only).
- Export anomaly (by design, noted): the first export run without `REFLEX_DEPLOY_URL` on the backend got every websocket 403; the backend
  logged a clear one-time warning naming `REFLEX_DEPLOY_URL` / `cors_allowed_origins` ("Rejected an event websocket from origin
  'http://localhost:3602': in prod mode the backend accepts only its own origin ..."). With `REFLEX_DEPLOY_URL=http://localhost:3602` all pass.
  The browser only shows "WebSocket ... Unexpected response code: 403" (no UI hint).
- Pre-existing noise (control too): rxe `plugins/api_tokens.py:119` uses deprecated `console.debug` -> DeprecationWarning at startup;
  `ArrayVar.foreach` deprecation; `reflex.Model` deprecation; "Database is not initialized" (sqlite seeded by the app itself).
=> FINDING-001 fixed (dev, prod, cross-origin export); FINDING-003 fixed (dev, prod, export; unticked stays False).

## 2. rxe MCP (#320) end to end — anonymous + OAuth, memory / disk / Redis, plus the REST Event Handler API
App: fixture `entauth` (AuthPlugin + MCPPlugin(app_scopes, pending_updates=queue)) with `rxe.EventHandlerAPIPlugin()` added to its
rxconfig (copy in `$DEST/fx/auth/entauth/`). Infra: fixture `infra.sh` = Redis 8629 + oidc-provider-mock 8638 run from `prev-ent`
(authlib 1.9.11; new-ent has authlib 1.10.0b1 which breaks the mock, a1 note). Client venv (own): `$SB2/envs/downstream_a2-mcpdrv`
= `mcp==1.30.0 playwright==1.65.3 httpx` (no reflex). Scripts: fixture `auth/scripts/check_mcp_anon.py` (unchanged) and new
`$DEST/fx/auth/scripts/mcp_oauth_a2.py` (OAuth DCR + PKCE + browser login alice + consent Approve, then MCP list_tools / whoami
(protected write that reads identity) / var read / bump / scoped_write / private resource / upload tool + out-of-band POST,
then REST `POST /_reflex/event/<state>/bump|whoami` and `POST /_reflex/retrieve_state` with the OAuth bearer).
Wrapper `$DEST/tools/mcp_mgr_run.sh <SBROOT> <venv> memory|disk|redis <label>` (KEEP=1 leaves the app up).
```
F=/home/user/reflex-testing/prerelease-testing/fixtures/enterprise
SB=$SB2 WORK=$W/fx IDP_VENV=prev-ent bash -c ". $F/lib.sh; fx_sync auth; fx_app auth entauth entauth"   # then add rxe.EventHandlerAPIPlugin() to $W/fx/auth/entauth/rxconfig.py
SB=$SB2 WORK=$W/fx IDP_VENV=prev-ent bash $F/auth/bin/infra.sh start
bash $W/tools/mcp_mgr_run.sh $SB new-ent memory ctrl-a1-memory      # CONTROL: a1 + rxe 0.9.14 ($SB/envs/new-ent)
bash $W/tools/mcp_mgr_run.sh $SB2 new-ent memory a2-memory          # a2 + rxe 0.9.15; also disk, redis
KEEP=1 bash $W/tools/mcp_mgr_run.sh $SB2 new-ent memory a2-oauth-memory
cd $SB && ENT_DRV=downstream_a2-mcpdrv NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB2/envs/downstream_a2-mcpdrv/bin/python -I $W/fx/auth/scripts/mcp_oauth_a2.py http://localhost:8620 memory flow
```
Outputs: `$W/fx/auth/logs/mcp-anon-<label>.json`, `mcp-oauth-a2-<label>-flow.json` (copies in `$DEST/out/`).

| run | token grant | tools | read var | write (bump/whoami) | **upload tool (queue_event handle_upload)** | upload POST | REST retrieve_state |
|---|---|---|---|---|---|---|---|
| CONTROL a1+0.9.14 memory, anonymous | 200 | search_events, queue_event, get_pending_updates | ok | ok | **is_error: "State is read-only outside of the event that holds its lock. Use `async with self` to modify state."** | not reached | — |
| CONTROL a1+0.9.14 memory, OAuth (alice) | — | same | ok | whoami who-alice | **same read-only error** | not reached | 200 |
| a2+0.9.15 memory, anonymous | 200 | same | count 4, doubled 8 (computed) | ok; bg task polls done; 40 parallel bumps on 2 sessions -> 40, 0 errors | `upload_required` + ticket URL | 200, uploaded `["a.txt:5","b.bin:1234"]`; ticket w/o header 401, replay 401 | — |
| a2 disk, anonymous | 200 | same | ok | ok | upload_required | 200 | — |
| a2 Redis, anonymous | 200 | same | ok | ok | upload_required | 200 | — |
| a2 memory, OAuth (scope `items:write profile:read`) | DCR 201, exchange 200 | same | who-alice | whoami, bump, scoped_write ok; private resource ok | upload_required | 200 `["oauth.txt:8"]` | event bump 200, whoami 200, retrieve_state 200 (count 13, who-alice) |
| a2 Redis, OAuth | same | same | who-alice | ok | upload_required | 200 | 200 |
- Anonymous session against protected handlers/resources: clear "requires an authenticated session ... Re-run the OAuth authorization flow" errors;
  root state redacts `client_token`/`session_id`.
- Noise (control too): fastmcp logs a full rich traceback at ERROR for the anonymous read of the protected `private_summary` resource
  (2 tracebacks per run, identical on a1+0.9.14). Benign but noisy.
- Small inconsistency: on memory/disk the upload POST's returned delta also carries the root state's router fields (`rx_router_*` with
  path `/_reflex/mcp`); on Redis it carries only `uploaded`. Harmless.
- Browser console during the OAuth login: one `net::ERR_TUNNEL_CONNECTION_FAILED` for `http://localhost:8638/oauth2/authorize` (environment proxy; the login completes).
- retrieve_state preflight (`revalidate_session_userinfo`): on a2 no "could not re-validate" warning, 200 with the signed-in state. I could not
  force the preflight to raise end to end (stopping the IdP does not: the provider's cached userinfo is used, 200). Attempt to make the upstream
  login expire with the mock IdP at `MOCK_OIDC_MAX_AGE=15` (`$DEST/tools/stale_claims.sh`): the consent page bounced back to "Sign in"
  right after the IdP login (screenshot `$DEST/shots/a2-m15-consent.png`), so the stale-claim path was not reached. Likely rxe's expiry
  leeway on a 15 s token; not investigated further (timebox). The 503 path is covered only by rxe's unit test.
=> rxe MCP (#320): FIXED on a2 + rxe 0.9.15 (upload tool on memory, disk, Redis; anonymous and OAuth); control still fails.

## 3. Gap 1 — live API tokens / MCP grants across the upgrade (0.11.0 + rxe 0.9.14 -> 0.12.0a2 + rxe 0.9.15, same app dir, same Redis)
Same `entauth` copy, Redis 8629 (flushed once before), IdP 8638, dev 3620/8620, `REFLEX_SECRET_KEY=qa-abab...` (64 hex) on both runs.
Script `$DEST/fx/auth/scripts/upgrade_tokens.py <be> issue|probe` (+ `mcp_oauth_a2.py ... upg flow` for the OAuth grant).
```
redis-cli -p 8629 flushall; export REFLEX_SECRET_KEY=qa-$(python3 -c "print('ab'*32)")
KEEP=1 bash $W/tools/mcp_mgr_run.sh $SB prev-ent redis upg-old-0110          # 0.11.0 + rxe 0.9.14
DR="env ENT_DRV=downstream_a2-mcpdrv NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB2/envs/downstream_a2-mcpdrv/bin/python -I"
cd $SB && $DR $W/fx/auth/scripts/upgrade_tokens.py http://localhost:8620 issue && $DR $W/fx/auth/scripts/mcp_oauth_a2.py http://localhost:8620 upg flow
$SB/bin/srv_stop.sh $(cat $W/fx/auth/run/app.pgid)                         # Redis keeps 27 keys
KEEP=1 bash $W/tools/mcp_mgr_run.sh $SB2 new-ent redis upg-new-a2            # 0.12.0a2 + rxe 0.9.15, same dir + Redis
cd $SB && $DR $W/fx/auth/scripts/upgrade_tokens.py http://localhost:8620 probe && $DR $W/fx/auth/scripts/mcp_oauth_a2.py http://localhost:8620 upg2 flow
```
| on 0.11.0 + 0.9.14 (issue) | after the swap to a2 + 0.9.15 (probe) |
|---|---|
| anon REST token: bump 200, retrieve_state 200 count 5 | same token: retrieve_state **401** `WWW-Authenticate: Bearer error="invalid_token"`, body `{"error":"Unauthorized: Provide an app-issued token as \`Authorization: Bearer <token>\`. Obtain an anonymous session token from \`POST /_reflex/auth/token\`, or an authenticated one through the app's OAuth flow (when available)."}`; event bump same 401 |
| anon MCP token: bump -> count 7 | MCP initialize **401** `Bearer error="invalid_token", error_description="Authentication required", resource_metadata="http://localhost:8620/.well-known/oauth-protected-resource/_reflex/mcp"`; the mcp SDK client raises (ExceptionGroup) |
| OAuth grant (alice): exchange 200, whoami who-alice, retrieve 200 | access token: REST 401 (same body), MCP 401 (same); refresh_token grant **400** `{"error":"invalid_grant","error_description":"the session behind this grant has expired; re-run the authorization flow"}` |
| — | new anon grant 200 -> bump 200, retrieve 200 count 2 (fresh session); new MCP token bump ok; OAuth flow re-run: exchange 200, who-alice, retrieve 200, upload tool ok |
Server log after the swap: no traceback, no 500, no ERROR. => the guide's claim holds exactly (old credentials stop working once with clear
401/invalid_grant, new ones work, nothing keeps working, nothing worse). PASS.

## 4. Gap 4 — xy 0.0.10 on reflex 0.12.0a2 (`@rxy.data` + `@rxy.figure`), positive control xy 0.0.8, baseline 0.11.0
App `$DEST/xyapp` (follows `/home/user/xy/docs/integrations/reflex.md`): `rxy.XYPlugin()`; `Dashboard.cloud` (`@rxy.data`, TypedDict schema)
in `rxy.scatter_chart(... on_point_hover=...)`, `Dashboard.line` (`@rxy.figure`) in `rxy.chart(figure=...)`, button `more` changes
points + slope, a second page for navigation. Driver `$DEST/drivers/drive_xy.py <url> <label>` (canvas present in both charts, element
screenshots hash-compared before/after the event, hover payload reaches state, navigate away/back, reload).
Venvs (own): `downstream_a2-xy-new` (`reflex==0.12.0a2 'xy[reflex]==0.0.10' 'pydantic<2.15' 'redis<8.2.1b1'`, --prerelease=allow),
`downstream_a2-xy-prev` (`reflex==0.11.0 'xy[reflex]==0.0.10'`), `downstream_a2-xy008-new` (a2 + `xy[reflex]==0.0.8`).
```
cd $SB && $SB/bin/srv_start.sh $SB2/envs/downstream_a2-xy-new $W/xyapp $W/logs/xy-a2-dev.log http://localhost:3610/ -- run --frontend-port 3610 --backend-port 8610 --loglevel debug
cd $W && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB2/envs/driver/bin/python -I $W/drivers/drive_xy.py http://localhost:3610 a2-dev
# prod: REFLEX_API_URL=http://localhost:3611 ... -- run --env prod --frontend-port 3611 --backend-port 3611 ; rm -rf $W/xyapp/.web between venvs
```
| run | result |
|---|---|
| CONTROL xy 0.0.8 on a2 dev | **8/8 FAIL**: no canvases, `more` never updates (clicks 0); server log `ValueError: cannot build a valid xyd1 token from ...` (and `xyv1`) inside `hydrate_and_load` -> `State.dict()`; browser console silent |
| xy 0.0.10 on a2 dev | 8/8 PASS (scatter + figure render, both re-render after the event, hover row `{"x":-1.29..,"y":-0.86..,"color_value":1.56..}` reaches state, nav away/back, reload keeps clicks=1). Server log clean |
| xy 0.0.10 on a2 prod (3611) | 8/8 PASS |
| xy 0.0.10 on 0.11.0 dev | 8/8 PASS |
Only console noise: Chromium SwiftShader "GPU stall due to ReadPixels" warnings (headless WebGL; benign).
Anomaly (xy packaging, not reflex): `xy[reflex]` declares `reflex>=0.9.6` with no cap, so `pip install -U reflex` on an xy 0.0.8 app resolves
fine and then every state chart silently disappears (server-side ValueError only). xy 0.0.10 is the fix; nothing in metadata steers users to it.

## 5. Gap 5 — reflex-workflow 0.2.0 + reflex-otel 0.2.1 with reflex 0.12.0a2
- Metadata (PyPI JSON): reflex-workflow 0.2.0 requires only `sqlalchemy[asyncio]>=2.0.20,<3` (+ tzdata on win32) — no reflex dep, no floor;
  reflex-otel 0.2.1 requires `reflex-base>=0.10.0` (no cap) + opentelemetry-api/instrumentation(-asgi). Nothing excludes 0.12.0a2 or 0.12.0 final.
- Resolution: uv (`$SB2/envs/downstream_a2-wfotel-uv`: `uv --no-config pip install --prerelease=allow --only-binary :all: 'reflex==0.12.0a2'
  'reflex-workflow==0.2.0' 'reflex-otel==0.2.1' 'pydantic<2.15' 'redis<8.2.1b1' opentelemetry-sdk`) rc 0; pip (`python3 -m venv
  $SB2/envs/downstream_a2-wfotel-pip; pip install --pre --only-binary :all: 'reflex==0.12.0a2' 'reflex-workflow==0.2.0' 'reflex-otel==0.2.1'
  opentelemetry-sdk`) rc 0. Both: reflex 0.12.0a2, reflex-base 0.12.0a2, otel api/sdk 1.46.1, SQLAlchemy 2.1.10.
- Minimal workflow `$DEST/wfotel/wf_otel_min.py` (Postgres 16 from /usr/lib/postgresql/16/bin on 127.0.0.1:8635, data dir
  /tmp/qa-downstream-a2-pg because the postgres user cannot traverse the scratchpad; asyncpg added to the uv venv):
  `WF_DB=postgresql+asyncpg://postgres@127.0.0.1:8635/wf OTEL_SERVICE_NAME=qa-wf OTEL_TRACES_EXPORTER=console OTEL_LOGS_EXPORTER=console $SB2/envs/downstream_a2-wfotel-uv/bin/python -I $W/wfotel/wf_otel_min.py`
  -> `started: True`, row `('approved:42', None, 0, None)` (submit -> wake_in 1 s -> approve), console spans `expense_qa.submit` and
  `expense_qa.approve` with `reflex.workflow.outcome: ok`. PASS.
- Log bridge: NOT in published reflex-otel 0.2.1. The bridge ("Reflex's own log records ... reach an OpenTelemetry logs pipeline ... when
  `OTEL_LOGS_EXPORTER` names an exporter") is an unreleased fragment `packages/reflex-otel/news/+reflex-logger-otlp-bridge.feature.md` at
  v0.12.0a2; with 0.2.1 + `OTEL_LOGS_EXPORTER=console` no log record is exported (0 `"body"` records; the `reflex` logger INFO from the step
  is not bridged). reflex-base 0.12.0a2's `otel.flush()` (#8160) flushes `reflex` logger handlers; it ran without error. So #8160's
  user-visible half ships only with the next reflex-otel release; nothing to verify on 0.2.1.

## 6. Gap 2 — shipped rxe demos at tag v0.9.15, dev on a2 (fixture drivers)
Demos taken from the tag, not the working tree: `git -C /home/user/reflex-enterprise archive v0.9.15 demos | tar -x -C $W/rxe-v0.9.15`, then
`SB=$SB2 WORK=$W/fx bash $F/grid/bin/fetch_demos.sh $W/rxe-v0.9.15` (adds the fixture QA overlays), then
`bash $DEST/tools/demos_run.sh $SB2 downstream_a2-entdemo-new a2` (dev 3609/8609 per demo, AG Grid via `ag_demo.sh` dev 3607/8607).
Full output `$DEST/logs/demos-a2.txt`; per-demo driver output `$DEST/out/demos/`. (`oidc` demo pins `reflex==0.8.14.post1`; not run.)
| demo | a2 + rxe 0.9.15 dev | notes |
|---|---|---|
| dnd | 27/0, console 0, server tracebacks 0 | |
| flow | 22/0, clean | |
| mantine | 23/0, clean | |
| map | 4/0 routes; 54 console errors = 54 failed requests, all `https://{a,b,c}.tile.openstreetmap.org` `net::ERR_TUNNEL_CONNECTION_FAILED` | sandbox proxy blocks OSM tiles (environment) |
| highcharts | 13/0, 5 console warnings | all `Highcharts warning: Consider including the "accessibility.js" module ...` (third-party, benign) |
| tickets | 18/0, 3 server tracebacks | `TypeError: TicketState.create_ticket() missing 1 required positional argument` and `AttributeError: 'int' object has no attribute 'strip'` from `api_tickets.py`'s bad-argument probes = known ENT-15 (rxe#268) |
| ag_grid | smoke 20/20, coldefs 7/7, features 46/47 (clipboard, headless driver assumption), model 24/29 | **identical on 0.11.0 + rxe 0.9.15** (`demos_run.sh $SB2 downstream_a2-entdemo-prev prev ag_grid`, `$DEST/logs/demos-prev-aggrid.txt`) and equal to the fixture's recorded baseline: the 5 model fails are ENT-32 (filter "Loading rows" blank rows; add dialog on the datetime `met` column -> `TypeError: SQLite DateTime type only accepts Python datetime`, the 2 server tracebacks) |
=> no demo regression on a2.

## 7. Gap 3 — OIDC fixture `vauth` (login/logout/cookie sync) on a2 + rxe 0.9.15, dev + Redis 8629, IdP from prev-ent
```
SB=$SB2 WORK=$W/fx IDP_VENV=prev-ent bash -c ". $F/lib.sh; fx_app auth vauth vauth_a2"
SB=$SB2 WORK=$W/fx bash $F/auth/bin/start_app.sh new-ent vauth_a2 dev $W/logs/vauth-a2-dev.log; bash $F/auth/bin/wait_ready.sh http://localhost:3620/ http://localhost:8620 420
cd $W && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB2/envs/driver/bin/python -I $W/drivers/login_probe.py http://localhost:3620 a2-dev
cd $W/fx/auth/drivers && SB=$SB2 NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB2/envs/driver/bin/python vdrv.py xtab|away http://localhost:3620 a2-dev-redis 2
```
- VENV_GUARD: reflex 0.12.0a2, reflex-base 0.12.0a2, reflex-enterprise 0.9.15.
- login_probe (`$DEST/out/login-a2-dev.json`): login ok -> /vault, who `alice`, protected add -> 1, reload keeps alice, logout -> IdP end_session,
  `POST :8620/_reflex/cookies/sync` 200 each time; cookies after logout: only `__Host-reflex_session_<h>` (SameSite=None) and the #8132
  `reflex_session_<h>` (SameSite=Lax) — no `_oidc_*` left. Same as the a1 record (a1 had only the `__Host-` one; the plain companion is #8132).
- vdrv xtab: "tab1 logged out 2/2; accepted-after-logout 0/2"; away: "tab1 logged out after Back 2/2" (boot events hydrate_and_load,
  reconcile_tokens_after_sync). Server log: 0 tracebacks. => ENT-30 still fixed; #319 changes nothing visible for an RS256 IdP (the mock does
  not advertise ML-DSA-65, so the ML-DSA path itself is not exercised).
- Env noise: the mock IdP page loads pico.css from cdn.jsdelivr.net -> ERR_TUNNEL_CONNECTION_FAILED (+ one 404); login unaffected.
- Context for section 2: the registry's ENT-36 (1800 s userinfo cache keeps an expired upstream login authorizing) explains why stopping the IdP
  did not change retrieve_state / whoami results.

## Process hygiene
All servers stopped by process group (entgrid dev/prod/backend-only, static servers, entauth x9, xyapp x5, demos via fixture stop.sh, vauth),
account stub (pgid 3908), Redis 8629 + IdP 8638 (`infra.sh stop`), Postgres 8635 (killed by the fixture stop_app.sh port sweep; data dir
/tmp/qa-downstream-a2-pg removed). Ports 3600-3639/8600-8639 verified free. Every `.web` under `$W` deleted.

## VERIFICATION (independent)

Verifier for the downstream_a2 FIXED claims (FINDING-001, FINDING-003). Own dir `VD=$SB2/apps/verify_downstream_a2` (fresh copies of
`$DEST/entgrid` as `eg-ctrl`, `eg-a2`, `eg-prev`; drivers copied from `$DEST/drivers`), ports 3980-3985 / Redis 8999 / account stub 8997.
`NP="NO_PROXY=localhost,127.0.0.1,192.0.2.2 no_proxy=localhost,127.0.0.1,192.0.2.2"`, `D=$SB2/envs/driver/bin/python`.
`eg-a2` additionally has `class Flag(rx.Model, table=True): label: str; active: bool = True; maybe: bool | None = None` on route `/flags`
(copy: `verify/app/entgrid_with_flags.py`). New drivers in `verify/drivers/`: `probe_raw.py <fe> <route> <out>` (replays the grid's data
request with a raw httpx client: no cookie / own cookies / another session's cookies / plain cookie only / `__Host-` only / plain + page
`Origin`), `drive_add3.py <fe> <route> <db> <table> <text_field> <extra_json> <tick_fields> <bool_fields>` (add dialog, tick named bool
fields, every unticked bool must store 0), `req_headers.py <fe> <out>` (full request headers of the grid's data fetch). Evidence: `verify/`.

Commands (all from `cd $SB`; server env never has NO_PROXY):
```
# positive control a1 + rxe 0.9.14, dev
CI=true $SB/bin/srv_start.sh $SB/envs/enterprise-demo-new $VD/eg-ctrl $VD/logs/eg-ctrl-dev.log http://localhost:3980/ -- run --frontend-port 3980 --backend-port 8980 --loglevel debug
env $NP $D -I $VD/drivers/drive_entgrid.py http://localhost:3980 v-ctrl-a1-dev
env $NP $D -I $VD/drivers/drive_add2.py http://localhost:3980 v-ctrl $VD/eg-ctrl/entgrid.db tick
# a2 + rxe 0.9.15, dev, three host names
CI=true $SB/bin/srv_start.sh $SB2/envs/downstream_a2-entdemo-new $VD/eg-a2 $VD/logs/eg-a2-dev.log http://localhost:3981/ -- run --frontend-port 3981 --backend-port 8981 --loglevel debug
for h in localhost 127.0.0.1 192.0.2.2; do env $NP $D -I $VD/drivers/drive_entgrid.py http://$h:3981 v-a2-dev-$h; done
env $NP $D -I $VD/drivers/probe_raw.py http://localhost:3981 /model $VD/out/probe-raw-a2-dev-localhost.json
env $NP $D -I $VD/drivers/drive_add2.py http://localhost:3981 v-a2-dev $VD/eg-a2/entgrid.db tick     # and untick
env $NP $D -I $VD/drivers/drive_add3.py http://localhost:3981 /ssrm $VD/eg-a2/entgrid.db friend name '{"age": 33}' owes_me owes_me
env $NP $D -I $VD/drivers/drive_add3.py http://localhost:3981 /flags $VD/eg-a2/entgrid.db flag label '{}' active,maybe active,maybe   # also '' and maybe
# prod single port, Redis, 4 workers (Redis 8999, account stub 8997)
redis-server --port 8999 --save '' --appendonly no &
QA_ACCOUNT_PORT=8997 QA_FIXTURE_TOKEN=qa-fixture-token QA_ACCOUNT_AUDIT=$VD/logs/account-stub.jsonl setsid $D -I /home/user/reflex-testing/prerelease-testing/fixtures/enterprise/account_stub.py &
REFLEX_REDIS_URL=redis://localhost:8999 GRANIAN_WORKERS=4 REFLEX_SECRET_KEY=qa-<64 hex> REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8997 REFLEX_API_URL=http://localhost:3982 CI=true $SB/bin/srv_start.sh $SB2/envs/downstream_a2-entdemo-new $VD/eg-a2 $VD/logs/eg-a2-prod-redis.log http://localhost:3982/ -- run --env prod --frontend-port 3982 --backend-port 3982 --loglevel debug
for h in localhost 192.0.2.2; do env $NP $D -I $VD/drivers/drive_entgrid.py http://$h:3982 v-a2-prod-redis-$h; done
env $NP $D -I $VD/drivers/probe_raw.py http://192.0.2.2:3982 /model $VD/out/probe-raw-a2-prod-redis-lan.json
env $NP $D -I $VD/drivers/req_headers.py http://192.0.2.2:3982 $VD/out/req-headers-a2-prod-redis-lan.json
(drive_add2 tick/untick, drive_add3 /ssrm, /flags, and /model from http://192.0.2.2:3982)
# same shape on disk, 1 worker (3983); baseline 0.11.0 + rxe 0.9.15 (downstream_a2-entdemo-prev, eg-prev, 3984); control a1 + rxe 0.9.14 (eg-ctrl, 3985):
GRANIAN_WORKERS=1 REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8997 REFLEX_API_URL=http://localhost:<P> CI=true $SB/bin/srv_start.sh <venv> <app> <log> http://localhost:<P>/ -- run --env prod --frontend-port <P> --backend-port <P>
env $NP $D -I $VD/drivers/drive_entgrid.py http://192.0.2.2:<P> <label>
```

| run | /model, /ssrm rows | data route | add dialog bools |
|---|---|---|---|
| CONTROL a1 + rxe 0.9.14 dev, localhost 3980/8980 | **0 / 0** | 403 x3 "The session does not authorize this client token." | **owes_me=0 after tick [FAIL]**; compile warning "form control with id 'owes_me' has no `name`" x2 |
| a2 + rxe 0.9.15 dev, `localhost` | 20 / 20 | 200 x3 | tick 1, untick 0, /ssrm tick 1, /flags (both ticked) 1,1, (none) 0,0, (maybe only) 0,1: all PASS; no "has no name" warning, 0 tracebacks |
| a2 dev, `127.0.0.1` | 20 / 20 | 200 | — |
| a2 dev, LAN `192.0.2.2` (only the #8132 plain Lax cookie is kept) | 20 / 20 | 200 (cross-origin fetch carries `Origin`) | — |
| a2 dev raw client (`probe_raw`, localhost) | — | no cookie 403; own cookies 200; **another session's cookies 403**; `__Host-` only 200; plain cookie only, no Origin 403 | — |
| a2 prod single port + Redis, 4 workers, `localhost` 3982 | 20 / 20 | 200 | tick 1, untick 0, /ssrm 1, /flags maybe-only 0,1, add from LAN host 1: all PASS |
| **a2 prod single port + Redis, LAN `192.0.2.2:3982`** | **0 / 0** | **403 x2** | add dialog works (websocket uses the plain cookie) |
| **a2 prod single port, disk, 1 worker, LAN `192.0.2.2:3983`** | **0 / 0** | **403** | — (localhost on the same server: 20 / 20) |
| baseline 0.11.0 + rxe 0.9.15 prod, LAN `192.0.2.2:3984` | 20 / 20 | 200 (no session cookies at all) | tick 1 PASS |
| control a1 + rxe 0.9.14 prod, LAN `192.0.2.2:3985` | 0 / 0 | 403 | tick 0 FAIL (no cookie stored at all: FINDING-002) |

Mechanism of the LAN-prod 403 (`verify/out/req-headers-a2-prod-redis-lan.json`, `probe-raw-a2-prod-redis-lan.json`): the browser's
same-origin `GET /abstract-wrapper-data` carries the plain `reflex_session_<h>` cookie but **no `Origin` header** (Chromium sends Origin only
on cross-origin or non-GET requests; no Sec-Fetch-* either on a non-trustworthy http origin). `reflex/session_middleware.py:218`
(`http_page = origin.startswith("http://")`) then ignores the plain cookie, the request has no session, and rxe's data route
(`reflex_enterprise/components/ag_grid/wrapper.py:157`, `app.modify_state(rx.BaseStateToken(ident=<header token>))`) gets 403.
The identical raw request with `Origin: http://192.0.2.2:3982` added returns 200 with rows. This is the reflex behaviour documented in
`docs/api-routes/sessions.md` ("reads the plain cookie ... only on requests with an `http://` `Origin` header, such as the event WebSocket,
uploads, and cross-origin or non-`GET` fetches"), so reflex works as documented; but the rxe grid's same-origin GET falls exactly in the
excluded case. Inferred, not run (no WebKit here): Safari on `http://localhost` with prod single port keeps only the plain cookie too, so
the grid should be empty there as well.

Verdicts:
- **FINDING-001: fix-incomplete (narrow).** The a1 failure (backend on another origin) is fixed: control still 0 rows / 403; a2 + rxe 0.9.15
  shows 20 rows in dev from `localhost`, `127.0.0.1` and the LAN IP, in prod single port on Redis with 4 workers and on disk, and in the
  reporter's cross-origin export evidence (data 200 vs control 403). Session enforcement is unchanged (raw client: no cookie or another
  session's cookie is still 403), so the fix is client-side only, as claimed. Still failing with the same symptom: **prod (single port,
  same origin) opened over plain HTTP from a non-loopback host** — `/model` and `/ssrm` show 0 rows, every data request 403, while the rest
  of the app (websocket events, add dialog) works there on a2 via #8132. Regression vs 0.11.0: yes (0.11.0 + rxe 0.9.15: 20 rows); vs a1:
  no (a1 fails there too, harder, because of FINDING-002). Severity: low-medium (deployment shape the guide tells users to avoid, but the one
  #8132 was made to support; the grid fails silently). Fix options: rxe sends the data request so that it carries `Origin` (non-GET), or
  reflex accepts the plain cookie for a same-origin plain-HTTP request without `Origin` (e.g. from the request's own scheme/`Referer` when
  no trusted `X-Forwarded-Proto: https`). Not the rxe #318 change itself.
- **FINDING-003: fix-holds.** Control still stores 0 for a ticked `owes_me` (and logs the "has no `name`" warning). a2 + rxe 0.9.15:
  ticked 1 / unticked 0 on `/model` and `/ssrm` (ModelWrapperSSRM shares the dialog), in dev and prod + Redis (4 workers), from localhost and
  the LAN host; a `bool = True` column left unticked stores 0 (not the default True), an `Optional[bool]` stores 1 when ticked and 0 (not
  None) when unticked — consistent with the fix's "on"/absent mapping (`wrapper.py:387-393` at v0.9.15). No compile warning, no tracebacks.
  Export mode not re-run by me (reporter's evidence only).

Cleanup: every server stopped by process group (PGIDs 18826, 19599, 22985, 24797, 25354, 25862), Redis 8999 and the account stub killed,
ports 3980-3999 / 8980-8999 verified free, `.web` of all three copies deleted.
