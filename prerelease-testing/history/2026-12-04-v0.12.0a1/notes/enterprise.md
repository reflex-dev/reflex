# enterprise cluster — rxe 0.9.14 (PyPI) on reflex 0.12.0a1 vs 0.11.0 (2026-12-04)

Venvs (read-only, shared): `$SB/envs/new-ent` (reflex 0.12.0a1 + reflex-enterprise[mcp] 0.9.14 + oidc-provider-mock 0.4.8),
`$SB/envs/prev-ent` (reflex 0.11.0 + same rxe). Own venvs: `$SB/envs/enterprise-demo-new|prev` = freeze of new-ent/prev-ent
+ faker 36.2.2, pandas, aiosqlite, greenlet (AG Grid demo deps). `SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`.
Working dir `$SB/apps/enterprise/`; artifacts here. Every app run with `CI=true REFLEX_TELEMETRY_ENABLED=false`.

## 1. Static audit of installed rxe (new-ent site-packages/reflex_enterprise)
Command: `grep -rnE 'StateProxy|ImmutableMutableProxy|istate\.proxy|import httpx|\?token=|_resolve_delta|BaseStateToken|SessionToken|modify_state|get_state\(' $R`
- No StateProxy / ImmutableMutableProxy / istate.proxy / httpx / `?token=` / rx.dynamic use in rxe 0.9.14.
- `reflex.state._resolve_delta` still exists in 0.12 and enforcement.py wraps it (install_delta_prune) — import OK.
- BaseStateToken imported from `reflex.istate.manager.token` (still present in 0.12) and `rx.BaseStateToken`.
- `_compat.system_session_kwargs()` / `api_sessions.bind_api_session` give `SessionToken.SYSTEM` / the API session to
  EventHandlerAPIPlugin + MCP (event_handler_api.py, mcp_auth/provider.py use `bind_api_session`).
- **Two `app.modify_state` call sites do NOT pass a session and rely on the request's browser session cookie:**
  - `components/ag_grid/wrapper.py:156` (ModelWrapper/SSRM/infinite `GET <__data_route__>`, client token from
    `X-Reflex-Client-Token`); its JS fetch (`utils.fetch`) uses default `credentials` (same-origin) -> in dev the
    backend is cross-origin, so the HttpOnly session cookie is NOT sent. Hypothesis: 403 in dev on 0.12. (tested below)
  - `auth/cookie.py:510` (`POST /_reflex/cookies/sync`) — its fetch uses `credentials: "include"`, so the cookie rides along.
- 0.12 enforcement point: `EventContext.__post_init__ -> reflex_base.session.authorize(session_token, token)`;
  `App.modify_state` forks the request's EventContext (session from `SessionMiddleware`, i.e. the HttpOnly cookie).

## 2. Deprecated shims (ENT-01, ENT-02, CLI-03)
`$SB/apps/enterprise/probes/shims.py` (run from `probes/shimapp`: `<venv>/bin/python -I ../shims.py <venv>`):
Result (new-ent and prev-ent identical): `dynamic.bundled_libraries` (list, 5), `reflex.page.DECORATED_PAGES`,
`get_config(reload=True)` all still work and each prints its 0.9.9 deprecation notice (via console, not `warnings`).
Importing reflex_enterprise (+auth, mcp, event_handler_api) emits no warning on 0.12. `from reflex.istate.proxy import StateProxy`
-> `ImportError: cannot import name 'StateProxy' from 'reflex_base.state.proxy'` (bgstate cluster owns the message quality).
=> ENT-01, ENT-02, CLI-03: still fixed.

## 3. Own app `entgrid` (ModelWrapper infinite + SSRM, State column_defs, EventHandlerAPIPlugin, bg task)
Source: `entgrid/` (rxconfig: `rxe.Config`, sqlite `entgrid.db` seeded with 60 Friend rows at import, `ENTGRID_SINGLE=1`
turns on `use_single_port` like the shipped ag_grid demo). Drivers: `drivers/drive_entgrid.py <url> <label>`,
`drivers/drive_add.py <url> <label> <entgrid.db>`.
Run (dev): `cd $SB && CI=true $SB/bin/srv_start.sh $SB/envs/enterprise-demo-<new|prev> $SB/apps/enterprise/entgrid <log> http://localhost:3604/ -- run --frontend-port 3604 --backend-port 8604 --loglevel debug`
then `NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python -I drivers/drive_entgrid.py http://localhost:3604 dev-<new|prev>`.

| check (dev, 3604/8604) | 0.12.0a1 (new) | 0.11.0 (prev) |
|---|---|---|
| bump over websocket, bg task 5 ticks (`async with self`) | pass | pass |
| State column_defs grid on `/`, `/coldefs` direct + reload | pass | pass |
| `/model` ModelWrapper rows | **FAIL: empty rows; every `GET http://localhost:8604/abstract-wrapper-data?...` -> 403 `{"detail":"The session does not authorize this client token."}`, request carries no cookie** | pass (20 rows) |
| `/ssrm` ModelWrapperSSRM rows | **FAIL: same 403, grid stuck on loading** | pass |
| add dialog: tick `owes_me` checkbox, submit -> DB row | **FAIL: row stored with owes_me=0** (compile log: `Warning: The form control with id 'owes_me' has no name, so its value is not included in the form data`) | pass (owes_me=1) |
| browser cookies after load | `__Host-reflex_session_<hash>` HttpOnly, SameSite=None, domain localhost | none |

Cause (403): rxe `components/ag_grid/wrapper.py:156` `app.modify_state(token)` with the token from `X-Reflex-Client-Token`
and no `session_token`; 0.12 authorizes against the request's session cookie, and rxe's `utils.fetch` uses the default
`credentials` (same-origin) so a cross-origin dev backend never receives it.
Cause (bool lost): rxe `wrapper.py:463` `_add_dialog_field` builds `rx.checkbox(id=field)` (no `name=`); since #7540 a form
submits by name only, so on 0.12 the bool is silently missing and the model default (False) is stored.
Anomaly (both versions): `use_single_port=True` in dev logs `Unable to find the base Starlette app. Proxying will not be enabled.`
(rxe proxy.py:135, also via deprecated `console.error` = ENT-08) and the backend port answers 404 on `/`; the app still runs on
the frontend port. Same on 0.11.0 -> pre-existing.
Known: ENT-32 (add dialog fails on a datetime column) reproduced on 0.12 with a `met: datetime` column -> removed the column.

### entgrid prod (single port 3605, account stub 127.0.0.1:8639), 0.12.0a1
Start: account stub `QA_FIXTURE_TOKEN=qa-fixture-token setsid $SB/envs/driver/bin/python -I <fixtures>/enterprise/account_stub.py &`, then
`REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8639 REFLEX_API_URL=http://localhost:3605 CI=true $SB/bin/srv_start.sh $SB/envs/enterprise-demo-new $SB/apps/enterprise/entgrid <log> http://localhost:3605/ -- run --env prod --frontend-port 3605 --backend-port 3605`
- drive_entgrid: all 7 checks pass — `/model` + `/ssrm` load rows (same origin, so the session cookie rides along);
  **ENT-29 re-verified fixed**: prerendered `/coldefs` State column_defs `Make, Price` on direct load and reload.
- drive_add: **FAIL, owes_me stored 0** (same as dev) -> the #7540 form change hits rxe in prod too.
- REST (`drivers/api_probe.py http://localhost:3605 prod-new`, `drivers/api_roundtrip.py http://localhost:3605`):
  token grant 200 (`{"access_token", "token_type", "expires_in", "session": "anonymous"}`), no/invalid bearer -> 401,
  bump/set_note 200, bg `ticker` streams 6 ndjson deltas (bg_ticks 1..5 + note), `retrieve_state` shows counter 2,
  note `bg done 5`, bg_ticks 5. Session enforcement does not get in the way (rxe binds an ApiSession per bearer).
  **ENT-16 re-verified fixed**: `rx_router_session.client_token` / `session_id` are `""` in every REST body; no Set-Cookie.
  Known, unchanged: ENT-15 (bad arg -> HTTP 200 with a traceback in the log; malformed JSON -> 500).
  ENT-11 changed: `/_reflex/events/openapi.yaml` now 200 (PyYAML present in the venv).

## ISSUES (so far)
### E-1 [rxe, triggered by reflex #7364] AG Grid ModelWrapper / ModelWrapperSSRM show no rows in dev on 0.12 (data route 403)
Regression: yes (0.11.0 + same rxe 0.9.14 loads 20 rows). Severity high (every rxe infinite/SSRM ModelWrapper in `reflex run`
dev mode, and in any deployment where the backend is on another origin than the page; the shipped ag_grid demo's
`use_single_port=True` does not help in dev, its proxy is not installed on either version).
Repro: `cd $SB && CI=true $SB/bin/srv_start.sh $SB/envs/enterprise-demo-new <DEST>/entgrid-copy <log> http://localhost:3604/ -- run --frontend-port 3604 --backend-port 8604`,
then `NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python -I <DEST>/drivers/drive_entgrid.py http://localhost:3604 dev-new`
-> `[FAIL] /model rows rendered rows=0`, `[FAIL] /ssrm ...`, bad_responses `403 GET http://localhost:8604/abstract-wrapper-data?...`
body `{"detail":"The session does not authorize this client token."}`, request has no Cookie header. Same with `enterprise-demo-prev`: all pass.
Evidence: `out/entgrid-dev-new.json`, `out/entgrid-dev-prev.json`, `shots/entgrid-dev-new-model.png` (empty rows) vs `shots/entgrid-dev-prev-model.png`.
Workarounds a user has: `REFLEX_SESSION_TOKEN_MODE=warn|off`, or prod single port. Fix options: rxe fetch with
`credentials: "include"` (like its cookie sync) or `session_token=SessionToken.SYSTEM` after its own check.

### E-2 [rxe, triggered by reflex #7540] ModelWrapper "Add" dialog silently drops boolean columns on 0.12
Regression: yes (0.11.0 stores the ticked value). Severity medium (silent data loss on insert; only a compile-log warning
that names an rxe-internal control the user cannot change). rxe `components/ag_grid/wrapper.py:463` `rx.checkbox(id=field)`.
Repro: entgrid dev or prod as above, `$SB/envs/driver/bin/python -I <DEST>/drivers/drive_add.py http://localhost:3604 dev-new <app>/entgrid.db`
-> `checkbox aria-checked after click: true`, `DB row: ('QA-dev-new-…', 42, 0)` `[FAIL]`; on prev `(…, 42, 1)` `[PASS]`.
Compile log (0.12): `Warning: The form control with id 'owes_me' has no name, so its value is not included in the form data. Set name='owes_me' to submit it; ...`

## 4. OIDC (fixture `auth/src/vauth`, dev + Redis 8629, mock IdP 8638), new vs prev
Env: `export SB=$SB WORK=$SB/apps/enterprise/fx IDP_VENV=prev-ent; F=<repo>/prerelease-testing/fixtures/enterprise`
`bash $F/auth/bin/infra.sh start` (Redis + IdP), `bash -c ". $F/lib.sh; fx_app auth vauth vauth_new"`,
`bash $F/auth/bin/start_app.sh new-ent vauth_new dev <log>; bash $F/auth/bin/wait_ready.sh http://localhost:3620/ http://localhost:8620 420`,
then `cd $WORK/auth/drivers && NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python vdrv.py xtab|away http://localhost:3620 new-dev-redis 2`
and `$SB/envs/driver/bin/python -I <DEST>/drivers/login_probe.py http://localhost:3620 dev-new`.
- **Infra anomaly (not a reflex/rxe defect):** the shared `new-ent` venv resolved `authlib==1.10.0b1` (pre-release, from
  `--prerelease=allow`; `prev-ent` has 1.9.11). oidc-provider-mock 0.4.8 under authlib 1.10.0b1 answers
  `POST /oauth2/authorize` with 500 (`AttributeError: 'FlaskOAuth2Request' object has no attribute 'redirect_uri'`), so
  the first `seq_ent_auth.sh new-ent new 12` run hung in `vdrv stale` (killed after 11 min; 8 authorize GETs, 0 token
  exchanges). Running the IdP from `prev-ent` (`IDP_VENV=prev-ent`) fixes it. rxe itself does not import authlib.
  Future runs: set `IDP_VENV=prev-ent` or pin `authlib<1.10` in the ent venvs.
- login_probe (fresh context: /vault -> /login -> IdP -> /callback -> /vault): **new and prev identical** — login ok, `#who`
  alice, protected `add` click 1, reload keeps alice, logout -> IdP `end_session`; `POST :8620/_reflex/cookies/sync` 200
  each time (cross-origin dev with `credentials: include` carries the HttpOnly session cookie). Cookies after logout:
  new = only `__Host-reflex_session_<hash>` (HttpOnly), prev = none; all `_oidc_generic_*_partitioned` cleared on both.
  (The ~40 s before /login in the probe timings is the sync-Playwright `time.sleep` loop not pumping events: identical on prev.)
- **ENT-30 re-verified fixed on 0.12**: vdrv `xtab` "tab1 logged out 2/2; accepted-after-logout 0/2", all cookie syncs 200;
  `away` "tab1 logged out after Back 2/2" (boot events `hydrate_and_load`, `reconcile_tokens_after_sync`). Server log: 0 tracebacks.
- Not run (time): vdrv `stale` with a working IdP, entauth explorer suite, token refresh/expiry matrix, MCP plugin
  (anonymous + OAuth). REST event API (same bearer machinery MCP uses) was covered in section 3.

## Process hygiene
All servers stopped by process group (entgrid dev/prod, vauth new/prev, Redis 8629, IdP 8638, account stub 8639).
`.web` of `entgrid` and `fx/auth/vauth_*` deleted at the end.

## Repro recipe for E-1 / E-2 (stranger-proof)
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/enterprise
# venvs (own): freeze of new-ent / prev-ent + AG Grid demo deps
cd $SB && for v in new prev; do uv --no-config pip freeze --python $SB/envs/$v-ent/bin/python > $SB/freeze-$v.txt; uv --no-config venv $SB/envs/enterprise-demo-$v --python 3.12; uv --no-config pip install --python $SB/envs/enterprise-demo-$v/bin/python --only-binary :all: -r $SB/freeze-$v.txt faker==36.2.2 pandas aiosqlite greenlet; done
mkdir -p $SB/repro && cp -r $DEST/entgrid $SB/repro/ && rm -f $SB/repro/entgrid/entgrid.db
CI=true $SB/bin/srv_start.sh $SB/envs/enterprise-demo-new $SB/repro/entgrid $SB/repro/new.log http://localhost:3604/ -- run --frontend-port 3604 --backend-port 8604   # prints PGID
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python -I $DEST/drivers/drive_entgrid.py http://localhost:3604 dev-new   # E-1: [FAIL] /model, /ssrm; 403 bodies
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python -I $DEST/drivers/drive_add.py http://localhost:3604 dev-new $SB/repro/entgrid/entgrid.db   # E-2: owes_me 0
$SB/bin/srv_stop.sh <PGID>; rm -f $SB/repro/entgrid/entgrid.db   # then the same with enterprise-demo-prev -> all PASS
```
(the drivers write `out/` and `shots/` next to `$DEST/drivers/`.) `drivers/drive_edit.py` (inline cell edit through the
`queueEvents(...)` value_setter, #7870 scope) was written but not run (time).

## VERIFICATION (independent)
Verifier: separate agent, own copies of `entgrid` in `$SB/apps/verify_enterprise/entgrid-{new,prev}` (fresh `entgrid.db`, fresh `.web`),
ports 3980-3982 / 8980-8982, account stub on 8998. Venvs `enterprise-demo-new|prev` reused read-only after checking they are
`new-ent`/`prev-ent` + faker/pandas/numpy/dateutil/tzdata only (`uv pip freeze` diff). New evidence in `verify/`.

Commands (`W=$SB/apps/verify_enterprise`, `NP="NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"`):
```
cd $SB && CI=true $SB/bin/srv_start.sh $SB/envs/enterprise-demo-new $W/entgrid-new $W/logs/new-dev.log http://localhost:3980/ -- run --frontend-port 3980 --backend-port 8980 --loglevel debug
env $NP $SB/envs/driver/bin/python -I $W/drivers/drive_entgrid.py http://localhost:3980 vdev-new
env $NP $SB/envs/driver/bin/python -I $W/vdrivers/probe_credentials.py http://localhost:3980 vdev-new $W/out/probe-credentials-vdev-new.json
env $NP $SB/envs/driver/bin/python -I $W/drivers/drive_add.py http://localhost:3980 vdev-new $W/entgrid-new/entgrid.db
env $NP $SB/envs/driver/bin/python -I $W/vdrivers/probe_add_payload.py http://localhost:3980 vdev-new $W/out/probe-add-payload-vdev-new.json
# same four (minus probe_credentials) with enterprise-demo-prev / entgrid-prev / label vdev-prev
# prod: account stub QA_ACCOUNT_PORT=8998 QA_FIXTURE_TOKEN=qa-fixture-token QA_ACCOUNT_AUDIT=$W/logs/account-stub.jsonl setsid driver/bin/python -I <fixtures>/enterprise/account_stub.py &
REFLEX_API_URL=http://localhost:3981 REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8998 CI=true $SB/bin/srv_start.sh $SB/envs/enterprise-demo-new $W/entgrid-new $W/logs/new-prod.log http://localhost:3981/ -- run --env prod --frontend-port 3981 --backend-port 3981
# split-port prod attempt: ... -- run --env prod --frontend-port 3982 --backend-port 8982  -> "In prod mode, frontend and backend must run on the same port." (0.11.0 has the same check)
# workaround / scope: dev again with REFLEX_SESSION_TOKEN_MODE=warn (label vdev-new-warn) and with ENTGRID_SINGLE=1 (label vdev-new-single)
```

### E-1 (ISSUE 0) ModelWrapper/SSRM data route 403 in dev: CONFIRMED (rxe defect, regression on upgrade), scope = dev / cross-origin backend
| run | /model | /ssrm | data route |
|---|---|---|---|
| 0.12 dev 3980/8980 | 0 rows | 0 rows (loading) | 3x `403 {"detail":"The session does not authorize this client token."}`, no Cookie header, X-Reflex-Client-Token present |
| 0.11.0 dev (same rxe 0.9.14) | 20 rows | 20 rows | 200, no cookies exist on 0.11 |
| 0.12 prod single port 3981 | 20 rows | 20 rows | 200 (same origin, cookie sent) |
| 0.12 dev + `REFLEX_SESSION_TOKEN_MODE=warn` | 20 rows | 20 rows | 200; log `DeprecationWarning: State access without an authorized session ...` |
| 0.12 dev + `use_single_port=True` (shipped demo config) | 0 rows | 0 rows | 403 (still goes to :8980; `Unable to find the base Starlette app. Proxying will not be enabled.`) |
Root cause isolated (`verify/probe-credentials-vdev-new.json`): replaying the grid's own request from the page with the same
`X-Reflex-Client-Token` -> `credentials:'same-origin'` 403, `credentials:'include'` 200 with rows; a fresh context whose
`window.fetch` adds `credentials:'include'` to `abstract-wrapper-data` requests renders 20 rows on /model and /ssrm.
Not an env quirk: page and backend both on `localhost`; the cookie (`__Host-reflex_session_*`, SameSite=None) is in the jar,
the browser just does not send it on a cross-origin fetch without `credentials:'include'`. Reflex behaves as documented
(`docs/api-routes/overview.md`: "Routes accessing Reflex state inherit the requesting browser's session"; sessions guide:
"Never use SYSTEM for a client token that a request supplies"), and reflex's own fetches/XHRs were updated the same way
(`packages/reflex-frontend/src/utils/state.js:273` `credentials: "include"`, `utils/helpers/upload.js:201` `withCredentials`).
So the fix is in rxe: `reflex_enterprise/utils.py:183` `fetch(...)` must pass `credentials: "include"` (not SessionToken.SYSTEM).
Scope: `reflex run` prod is single-port on both versions, so the `reflex run` impact is dev only; an exported frontend served
from another origin than the backend should hit it too (inferred from the mechanism, not run). Severity: high kept (default dev
loop of every infinite/SSRM ModelWrapper shows an empty grid, no hint in the UI; escape hatch `warn` exists).
Docs gap (minor, reflex): neither the sessions guide nor api-routes overview says a browser `fetch` to a custom API route that
touches state must send `credentials: "include"` when the backend is another origin (always the case in `reflex run` dev).

### E-2 (ISSUE 1) Add dialog drops bool columns: CONFIRMED (rxe defect triggered by documented #7540), dev AND prod
- 0.12 dev: `checkbox aria-checked after click: true`, DB row `('QA-vdev-new-…', 42, 0)` [FAIL]. 0.12 prod single port: `(…, 42, 0)` [FAIL].
- 0.11.0 dev: `(…, 42, 1)` [PASS].
- Websocket payload (`verify/probe-add-payload-vdev-{new,prev}.json`): 0.12 `on_add` row_data `__reflex_form_data__`
  = `[["name",…],["age","42"]]` (no owes_me); 0.11 = `[["name",…],["age","42"],["owes_me",true]]`. Checkbox DOM: `id="owes_me"`,
  no `name`; radix's bubble `<input type=checkbox>` has `name=""`, `checked=true`.
- Compile warning on 0.12 (dev and prod log): `The form control with id 'owes_me' has no name ...`; none on 0.11.
Reflex side is the documented #7540 breaking change and the compile warning is accurate, so not a reflex bug; rxe 0.9.14
`components/ag_grid/wrapper.py:463` `rx.checkbox(id=field)` needs `name=field` AND a bool conversion ("on"/absent -> True/False),
since `on_add(row_data: dict[str, Any])` passes values straight into `self._model_class(**row_data)` (wrapper.py:390).
Severity medium kept (silent data loss on insert of a ticked bool; unticked is unaffected since the default is False).

Cleanup: all verifier servers (PGIDs 17121, 18086, 19153, 19697, 20232; split-port attempt 19112 exited) and the account stub
(pgid 19085) stopped; ports 3980-3982/8980-8982/8998 free; `.web` of both copies deleted.
