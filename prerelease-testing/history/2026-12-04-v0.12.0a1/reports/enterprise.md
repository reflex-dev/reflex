# enterprise cluster report: rxe 0.9.14 (PyPI) on reflex 0.12.0a1 vs 0.11.0

CLUSTER: enterprise
SUMMARY: Published reflex-enterprise 0.9.14 mostly works on reflex 0.12.0a1. The REST event API (and the MCP bearer path it shares) authorizes through rxe's own ApiSession or SessionToken.SYSTEM. The REST bodies show no client_token or session_id (ENT-16). OIDC login, cookie sync, logout and cross-tab logout (ENT-30) behave as they do on 0.11.0. Prerendered AG Grid State column_defs (ENT-29) work in prod. The deprecated shims (ENT-01, ENT-02, CLI-03) still work and print their notices. There are two downstream regressions in rxe's AG Grid ModelWrapper, both triggered by 0.12 breaking changes. In dev, and whenever the backend is on another origin, the infinite and SSRM data route returns 403 because rxe's fetch does not send the new HttpOnly session cookie (#7364). The ModelWrapper Add dialog also silently drops boolean columns, because its checkbox has an id but no name (#7540).
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/enterprise/

## TESTS
- [pass] static grep of installed rxe: no StateProxy, ImmutableMutableProxy, istate.proxy, httpx, ?token= or rx.dynamic use. `reflex.state._resolve_delta` (monkeypatched by enforcement.py) and `reflex.istate.manager.token.BaseStateToken` still exist in 0.12. REST and MCP use `bind_api_session`/SYSTEM. Two `app.modify_state` sites rely on the browser cookie instead: ag_grid `wrapper.py:156` and `auth/cookie.py:510`.
- [pass] importing rxe (plus auth, mcp, event_handler_api) on 0.12 emits no warnings.
- [pass] entgrid dev and prod on 0.12: websocket event, background task (`async with self`, 5 ticks), State column_defs grid.
- [fail] entgrid dev on 0.12: `/model` and `/ssrm` ModelWrapper show no rows (data route 403). Prev passes; prod on new passes.
- [fail] ModelWrapper Add dialog bool column stored False on 0.12 (dev and prod); prev stores True.
- [pass] REST EventHandlerAPIPlugin in prod on new: token grant, 401 without or with a bad bearer, bump and set_note, background task streamed as ndjson (6 deltas), retrieve_state consistent.
- [anomaly] `use_single_port=True` in dev logs `Unable to find the base Starlette app. Proxying will not be enabled.` through a deprecated `console.error`; the backend port answers 404 on `/`. Same on 0.11.0 (pre-existing). The shipped ag_grid demo sets it.
- [pass] OIDC login probe against the mock IdP, new and prev identical: login, protected event, reload, logout (end_session), cookie sync 200 each time.
- [pass] vdrv xtab 2/2 logged out with 0 accepted after logout; vdrv away 2/2.
- [anomaly] the shared new-ent venv has authlib 1.10.0b1 (pre-release). The mock IdP returns 500 on POST /oauth2/authorize with it, and the first fixture auth run hung. Fixed by running the IdP from prev-ent. This is test infra; rxe does not use authlib.
- [anomaly] the session cookie stays after OIDC logout on 0.12 (`__Host-reflex_session_*`, HttpOnly, SameSite=None). Expected under 0.12's design; noted for the sessions cluster.

## REVERIFIED
- ENT-01: fixed. On 0.12, `dynamic.bundled_libraries` returns a list of 5 and prints the 0.9.9 deprecation notice.
- ENT-02: fixed. `reflex.page.DECORATED_PAGES` is importable and prints its deprecation notice.
- CLI-03: fixed. `get_config(reload=True)` returns the Config and prints its deprecation notice.
- ENT-16: fixed. `rx_router_session.client_token` and `session_id` are `""` in every REST body, and no Set-Cookie is sent. MCP was not exercised.
- ENT-29: fixed. In prod, prerendered `/coldefs` State column_defs show `Make, Price` on direct load and on reload.
- ENT-30: fixed. vdrv xtab: tab1 logged out 2/2, accepted after logout 0/2. vdrv away: 2/2.

## ISSUES
### 1. [rxe] AG Grid ModelWrapper / ModelWrapperSSRM render no rows in dev on reflex 0.12: data route returns 403 because the session cookie is not sent
- SEVERITY: high
- REGRESSION: yes
- REPRO: see "Repro recipe for E-1 / E-2" in `NOTES.md`.
  1. Build `$SB/envs/enterprise-demo-new` (freeze of new-ent plus faker, pandas, aiosqlite, greenlet).
  2. Copy `$DEST/entgrid` to scratch and run `CI=true $SB/bin/srv_start.sh $SB/envs/enterprise-demo-new <copy> <log> http://localhost:3604/ -- run --frontend-port 3604 --backend-port 8604`.
  3. Run `NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python -I $DEST/drivers/drive_entgrid.py http://localhost:3604 dev-new`.
  On 0.12 `/model` and `/ssrm` fail with 403. On enterprise-demo-prev both pass with 20 rows. Prod (single port, same origin) passes on 0.12.
- EVIDENCE: `out/entgrid-dev-new.json`: `403 GET http://localhost:8604/abstract-wrapper-data?...` with body `{"detail":"The session does not authorize this client token."}`, and the request has no cookie. `shots/entgrid-dev-new-model.png` shows empty rows; `shots/entgrid-dev-prev-model.png` shows filled rows.
  Cause: rxe `components/ag_grid/wrapper.py:156` calls `app.modify_state(BaseStateToken(X-Reflex-Client-Token))` with no session. rxe `utils.fetch` uses the default credentials, so the cross-origin dev backend never gets the `__Host-reflex_session` cookie. Workarounds: `credentials: 'include'` in the fetch, or `REFLEX_SESSION_TOKEN_MODE=warn`.

### 2. [rxe] ModelWrapper Add dialog silently drops boolean columns on reflex 0.12 (checkbox has id but no name)
- SEVERITY: medium
- REGRESSION: yes
- REPRO: run entgrid on 0.12 (dev 3604/8604 or prod 3605), then `NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python -I $DEST/drivers/drive_add.py http://localhost:3604 dev-new <copy>/entgrid.db`. The driver ticks `owes_me` and clicks Add. On 0.12 the DB row has owes_me=0 ([FAIL]); on enterprise-demo-prev it has owes_me=1 ([PASS]).
- EVIDENCE: `logs/entgrid-dev-new-form-warning.txt`: `Warning: The form control with id 'owes_me' has no name, so its value is not included in the form data.` The source is rxe `wrapper.py:463` `rx.checkbox(id=field)`. The user cannot fix it, because the control is inside rxe.

## NOT_COVERED
- MCP plugin (anonymous and OAuth) was not driven.
- vdrv stale with a working IdP, the entauth explorer suite, the token refresh/expiry matrix and prod OIDC with the account stub were not run.
- The shipped demos (dnd, flow, mantine, map, highcharts, tickets, ag_grid demo itself) were not run; their coverage came from the own entgrid app.
- ModelWrapper inline cell edit through the `queueEvents(...)` value_setter (#7870 scope) has a written driver (`drivers/drive_edit.py`) but was not run.
- REST was not re-run on prev (no failure to baseline).
- Cause: the IdP infra problem cost about 12 minutes.
