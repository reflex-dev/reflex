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
