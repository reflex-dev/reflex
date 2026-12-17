# enterprise cluster — reflex-enterprise 0.10.0 (PyPI) on reflex 0.12.1a1 vs 0.12.0 (2026-12-16, macOS host)

`SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa`,
work dir `$SB/apps/enterprise` (`W`), artifacts here (`DEST`). Ports: prod single port 3460, dev 3461/8461, account stub 8467,
mock IdP 8468, Redis 8469 (reserved 3460-3479 / 8460-8479). Every reflex command: `CI=true REFLEX_TELEMETRY_ENABLED=false`,
node 22 first on PATH.

Venvs: `new-ent` = reflex 0.12.1a1 / reflex-base 0.12.1a1 / core 0.12.1a1 / radix 0.12.1a1 / sonner 0.10.2a1 +
reflex-enterprise[mcp] 0.10.0 + oidc-provider-mock 0.4.8 (**authlib 1.10.0b3**, pre-release pulled by `--prerelease=allow`);
`prev-ent` = reflex 0.12.0 (+0.12.0-era siblings) + same rxe (authlib 1.9.12). Own: `enterprise-demo-new|prev` = exact
freeze of new-ent / prev-ent + faker 36.2.2, pandas, aiosqlite, greenlet (AG Grid demo deps).

Enterprise demos are not in the wheel: downloaded read-only with `gh api repos/reflex-dev/reflex-enterprise/tarball/v0.10.0`
into `$SB/downloads/rxe-v0.10.0/`; its `reflex_enterprise/` is byte-identical to the installed wheel (`diff -rq`, only the
wheel's CHANGELOG.md extra). Demos copied to `$W/demos/` before running.

## 1. Static audit of the published rxe 0.10.0 wheel (new-ent site-packages)

`probes/import_audit.py` (AST walk of every rxe module; resolves every `from reflex*/reflex_base*/reflex_components* import X`
and every attribute read off such a module/class alias). Run: `cd $W/probes && CI=true $SB/envs/<venv>/bin/python -I import_audit.py <venv>`.
Result: **new-ent resolved=1833 missing=0; prev-ent resolved=1833 missing=0**.

Name-by-name grep (`grep -rn --include='*.py' -E '<pat>' reflex_enterprise/`):
| changed in train | rxe 0.10.0 usage | verdict |
|---|---|---|
| `path_ops.ln` removed (#7704) | none | not affected |
| `_download` / `rx.download` URL parsing (#8187) | none; rxe builds its own backend URLs via `utils.get_backend_url()` (JS `getBackendURL`-like Var used by `auth/cookie.py` cookie sync and `ag_grid/datasource.py`) — not via `rx.download`/`rx.redirect` | not affected statically; runtime checked (AG Grid SSRM, cookie sync) |
| `rx.redirect` (#8187 backend resolves BackendUrlVar) | `auth/enforcement.py`, `page_guard.py`, `routes.py`, `oidc/state.py`, `mcp_auth/consent_state.py` redirect to page paths / IdP URLs (strings) | runtime checked (OIDC) |
| RadixThemesTriggerComponent / DialogClose / AlertDialogAction (#8233) | none (rxe's ModelWrapper "Add" dialog uses `rx.dialog` — checked at runtime) | see runtime |
| Toaster / `_render` (#8279) | `rx.toast` calls only (auth/audit, enforcement, page_guard, oidc/state) | runtime checked |
| RadixThemesColorModeProvider (#8175) | none; `rx.color_mode_cond` in AG Grid theme + highcharts container class, `color_mode` prop on flow | runtime checked (AG Grid dark/light) |
| token manager (#6126) | `reflex_base.session.SessionTokenManager` (api_sessions) — not `reflex.utils.token_manager` | not affected |
| SharedState internals (#8224) | none; `api_sessions.py:304` calls `EventContext.modify_state(token, with_links=False)` — signature on 0.12.1a1 `(token, *, with_links=True, shared=False, **context)` (new kw `shared`, `with_links` kept) | compatible |
| StateManagerRedis lock internals (#8252 #8138 #8105) | none; rxe uses `app.modify_state` / `app.state_manager.modify_state` / `EventContext.modify_state`, `_compat.HAS_STATE_LOCKS = hasattr(EventContext, "modify_state")` (True on both) | compatible |
| pointer events (#8271) | dnd/flow/map/mantine declare their own event specs; none subclass core pointer specs | runtime checked (dnd/flow/map) |
| EventCallback / arg binding (#8078) | `vars.py`, `auth/replay.py`, `decorators.py`, `event_handler_api.py`, ag_grid wrapper build `EventSpec`s | runtime checked |
| `router.session` fields (#8187 `backend_url`) | `event_handler_api.router_data_for_token()` builds REST/MCP router_data with CLIENT_TOKEN/HEADERS/CLIENT_IP/QUERY/PATH/ORIGIN — **no BACKEND_URL** (so REST/MCP sessions see `backend_url=""`); `_redact_session_value` blanks only `client_token`/`session_id` (backend_url passes through — validated by core `format.reported_backend_url`: no userinfo/query/fragment) | runtime parity check §5 |
| Plugin base `get_head_components` (#8296) | rxe plugins (AuthPlugin, MCPPlugin, EventHandlerAPIPlugin, …) define no `get_head_components`; base now has it (prev-ent base lacks it) | compatible |
| `enable_state` compile check (#7630) | none | not affected |
| duplicate route rejection (#7882) | AuthPlugin / MCP register pages (`plugins/auth.py:489`, `plugins/mcp.py:1187` "Surface a meaningful name in duplicate-route errors") | runtime checked (OIDC demo, entauth) |
| client IP / X-Forwarded-For | rxe's own `rate_limit.client_ip_from_scope(scope, trusted_proxy_hops)` (REST + MCP + token endpoint) — parallel copy of core `_trusted_forwarded_value`; core diff 0.12.0→0.12.1a1 did not change XFF handling | not re-tested (unchanged on both sides) |
| upload handling (`_upload.py` now records `reflex-backend-url` header) | rxe MCP upload tools call the core upload endpoint; `persist_router_data()` replaces router_data wholesale (no BACKEND_URL) | runtime: MCP upload not covered (see NOT_COVERED) |

Notable: `reflex_enterprise/vars.py:42` falls back to `dynamic.bundled_libraries` only when `RegistrationContext.bundled_libraries`
is missing (never on 0.12.x) — no deprecation warning at runtime.

## 2. entgrid (ENT-42, ENT-29 dev half) — `fixtures/release_smoke/downstream/entgrid` + `drivers/drive_entgrid.py`

Runner (ports in my range, account stub for prod): `bin/run.sh start <venv> <appdir> <label> dev|prod [VAR=val]` / `bin/run.sh stop`
(copied here as `bin/run.sh`; dev 3461/8461, prod single port 3460).
Run: `$W/bin/run.sh start enterprise-demo-new $W/runs/entgrid_new entgrid-dev-new dev; cd $W/drivers && NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python -I drive_entgrid.py http://localhost:3461 dev-new`
- dev new: **7/7** (ws bump, bg ticker 5 ticks, state grid headers `Make, Price`, `/model` 20 rows, `/ssrm` 20 rows,
  `/coldefs` direct + reload headers). Every `GET :8461/abstract-wrapper-data?...` 200 with rows; 0 page errors; console only
  the AG Grid trial banner + HydrateFallback. Server log: 0 tracebacks; deprecations = 0.12.0 set (implicit Radix Themes,
  `rx.Model`, `ArrayVar.foreach`) plus `console.debug ... reflex_enterprise/plugins/api_tokens.py:119` (rxe calls the
  deprecated `console.debug`; the same on prev — ENT-08 family, known). Cookies: `__Host-reflex_session_*` + `reflex_session_*` HttpOnly.

## 5. Parity: same handler over websocket / rxe REST / MCP (ENT-16, DOC-14, #8187 backend_url)

App `src/parity` (rxe.App + `MCPPlugin(pending_updates="queue")` + `EventHandlerAPIPlugin`); `ParityState.probe(tag)` records
`router.session` (token/sid lengths, client_ip, backend_url), `router.url`, raw header keys. Driver `drivers/drive_parity.py
<page> <backend> <label>` (+ `drivers/mcp_part.py`, run with new-ent/prev-ent python for the `mcp` SDK). The REST call sends
`Cookie: probe_cookie=SHOULD_NOT_LEAK`, `reflex-backend-url: http://user:pw@evil.example/`, `X-Forwarded-For: 203.0.113.9`.
`FORGE_BACKEND_URL=<url>` rewrites the socket.io CONNECT packet's `backend_url` in the browser (WebSocket.send hook) = a raw client.
Run: `$W/bin/run.sh start new-ent $W/runs/parity_new parity-dev-new dev QA_EXPECT_VENV=new-ent; cd $W/drivers && NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python -I drive_parity.py http://localhost:3461 http://localhost:8461 dev-new`
(prev: `prev-ent`, `MCP_VENV=prev-ent`).

| what the handler saw (dev) | websocket | REST | MCP |
|---|---|---|---|
| new: client_token / session_id (server-side) | 65 / 20 chars | 65 / 0 | 65 / 0 |
| new: client_ip | 127.0.0.1 | 127.0.0.1 (XFF ignored, hops=0) | **0.0.0.0** |
| new: backend_url | `http://localhost:8461/` | `""` (forged `reflex-backend-url` header ignored) | `""` |
| new: router.url | `http://localhost:3461/` | `/_reflex/event/<state>/probe` (scheme "", origin "://") | `/_reflex/mcp` |
| new: `cookie` in router.headers.raw_headers | no | **yes (caller's Cookie header)** | no (no headers at all) |
| prev (0.12.0): same | same (backend_url absent) | same (cookie yes) | same (0.0.0.0) |

- **ENT-16 still fixed**: every REST body (probe ndjson, dl ndjson, retrieve_state) and every MCP result (queue_event delta,
  `reflex://state/vars/...seen`, root state) carries `"client_token": ""`, `"session_id": ""`; no bearer, no SHOULD_NOT_LEAK
  value in any body; new `backend_url` key appears in `rx_router_session` (`""` on REST/MCP).
- **DOC-14 still fixed** (websocket side): no session-cookie value and no `"cookie":` key in any of 14 websocket frames,
  the prerendered HTML (`curl /`) or the DOM; handler's raw headers have no cookie/authorization.
- #8187 on the websocket: `_download` of `rx.get_upload_url("f.txt")` arrives resolved by the backend:
  `{"name":"_download","payload":{"url":"http://localhost:8461/_upload/f.txt"}}` (prev: the unresolved JS expression
  `(getBackendURL(env.UPLOAD)+"/f.txt")`). Forged CONNECT `backend_url`: `http://user:pw@evil.example/` -> `""` (download
  falls back to `http://localhost:8461/_upload/f.txt`); `javascript:alert(1)//` -> `""`; `https://evil.example/x/` -> kept,
  and that client's own download points at `https://evil.example/x/_upload/f.txt` (documented: client-reported, only
  answers that client). Out/ `parity-dev-new*.json`, `parity-dev-prev.json`.
- Anomaly (pre-existing, rxe): REST handlers see the caller's `Cookie` request header in `self.router.headers.raw_headers`
  (`headers = dict(request.headers)`, only `authorization` popped, event_handler_api.py:1396), while core's websocket path
  removes it (#7360). A browser calling the REST API same-origin sends its HttpOnly cookies (reflex session, rxe OIDC token
  cookies) along -> handler code can read them. Not echoed in REST bodies (the `SHOULD_NOT_LEAK` value never appears in any
  response). Same on prev-ent -> not a regression. -> reflex-enterprise tracker.
- Anomaly (pre-existing, rxe): MCP sessions see `client_ip = "0.0.0.0"` and no headers (`router_data_for_token(token)`
  defaults), unlike REST; same on prev.

## 2b. entgrid prod (single port 3460, account stub) — new: **7/7** (ENT-42 prod rows, ENT-29 `/coldefs` direct+reload `Make, Price`), 0 tracebacks.

## 3. ENT-29 — `fixtures/enterprise/grid/src/entv` (prod, prerendered)
Run: copy `fx/grid/src/entv` + `src/probe.py` to `$W/runs/entv_new`, `$W/bin/run.sh start new-ent $W/runs/entv_new entv-prod-new prod VERIFY_VENV=new-ent VERIFY_BACKEND_PORT=3460`,
`cd $W/fx/grid && NO_PROXY=localhost,127.0.0.1 $SB/envs/driver/bin/python drivers/drive.py --app entv --url http://localhost:3460 --out out/entv_new_prod --server-venv new-ent`
(drive.py / qa_common.py patched for macOS: `ps` instead of `/proc`, bundled Chromium). Result = the 0.10.0 record exactly:
s1-s10/s13 `w_state` and `w_literal` 2h/6c (full load, reload, events, client nav, memo, on_load, second context, dynamic route),
**s11 detail grids `Count, Value` x2 (state-valued `detail_cell_renderer_params`)**, s12 3 badges; boot = 1 `hydrate_and_load`
in the socket.io CONNECT auth (auth keys now include `backend_url`), deltas root-only; 0 page errors, 0 tracebacks.
`out/entv_new_prod.txt`, `out/entv_SUMMARY.md`.

## 4. rxe 0.10.0 demos (copied from the v0.10.0 tarball + fixture QA overlays), `bin/demo.sh <venv> <demo> dev|prod <label>`
| demo | new prod | new dev | prev prod | notes |
|---|---|---|---|---|
| ag_grid (20-route smoke / state coldefs probe / features / ModelWrapper+SSRM model) | 20/20, 7/7, 46/47, 24/29 | not run (dev features driver is the slow "patient" one; ENT-42 dev covered by entgrid) | 20/20, 7/7, 46/47, 24/29 (identical fails) | features fail = clipboard driver assumption (known); model 5 fails = known (SSRM/infinite text filter blank rows, SSRM reload right after generate, add dialog `met` str -> SQLite DateTime `TypeError` = ENT-32: the form DOES submit, so not #8233). Console: only AG Grid warning #129 on `/model-auth` (both). Server warnings identical (diffed). 2 tracebacks = the DateTime TypeError (both) |
| dnd kanban | 27/27 | 27/27 | — | 0 console/page/http errors |
| flow | 20/22 | 22/22 | — | prod fails = driver expectation "6 demos" + ENT-31/N-026 reload revert (known) |
| mantine (+ /qa-mantine) | 23/23 (x2) | 23/23 | **22/23 (x2)** | prev fails `JsonInput on_change -> State` (typed value reverted to State value); passes on new both runs -> changed in new's favour. CMP-51 page error not observed on either |
| map (4 routes) | 4/4 | 4/4 | — | |
| highcharts (+ /qa) | 13/13 | 13/13 | — | |
| tickets (UI + REST API) | 18/18 + API | 18/18 + API | — | API = known record: token/catalog/openapi 200, no/bad token 401, missing/wrong-type arg -> HTTP 200 + traceback (ENT-15, 3 tracebacks), non-JSON 500, unknown handler 405 |

## 6. ENT-30 — OIDC cross-tab logout (`fixtures/enterprise/auth/src/vauth` + `drivers/vdrv.py`), dev + Redis 8469, mock IdP 8468
Infra: `redis-server --port 8469`, IdP `IDP_VENV=prev-ent MOCK_OIDC_PORT=8468 $SB/envs/prev-ent/bin/python -I fx/auth/scripts/mock_oidc.py`
(drivers patched 8638 -> 8468). App env: `AUTHLIB_INSECURE_TRANSPORT=1 OIDC_ISSUER_URI=http://localhost:8468 OIDC_CLIENT_ID=vauth-client OIDC_CLIENT_SECRET=vauth-client-secret REFLEX_REDIS_URL=redis://localhost:8469 QA_EXPECT_VENV=<venv>`.
- Infra (not a reflex/rxe defect, same as the 0.12.0a1 note): the mock IdP run from `new-ent` (authlib **1.10.0b3**) 500s on
  `POST /oauth2/authorize` (`AttributeError: 'FlaskOAuth2Request' object has no attribute 'redirect_uri'`); run it from prev-ent.
- Harness slip (mine, resolved): the first new run got one malformed env var (zsh does not word-split `$VAR`), so rxe logged
  `Building authorization request failed: OIDC client ID not configured`; with the env passed correctly it never recurs.
- new: `xtab` **2/2 logged out, 0 accepted-after-logout**; `away` **2/2** (boot events `hydrate_and_load`, `reconcile_tokens_after_sync`);
  `stale` P1 2/2, P2 2/2, P3 2/2, **P4 0/2**. prev: `xtab` 2/2, 0 accepted; `stale` identical (P4 0/2). 0 tracebacks.
  P4 (synthetic control: helper tab clears ALL cookies incl. the 0.12 HttpOnly session cookie and writes hash "" while tab1
  stays on /vault) leaves tab1 signed in (`who=alice`, protected `add` accepted) on BOTH 0.12.0 and 0.12.1a1 — differs from the
  0.10.0-era record (3/3) but is not a regression of this train; the real logout paths (xtab/away) pass.
- Core half (`fixtures/enterprise/auth/src/coregd`, core-only `State.get_delta` override): new dev/prod and prev dev/prod all
  print `GET_DELTA_SAW theme='bogus-boot'` + `'bogus-nav'` -> boot-time storage values still routed through get_delta.
- **ENT-30: still fixed.**

## 7. **E-NEW-1 (HIGH, regression): rxe AuthPlugin app + any dynamic route (or runtime `add_var`) crashes at startup on reflex 0.12.1a1**

Found by the #7882 duplicate-route probe (`src/routes`, `ROUTES_CASE=/[slug]`), minimized to `src/dynroute`.

Cause: reflex-enterprise 0.10.0 `auth/cookie.py:186-195` — `HTTPCookie.__set_name__` (used by the OIDC provider states that
AuthPlugin registers) replaces the owner's `_init_var_dependency_dicts` with
`classmethod(partial(_init_cookie_dependencies, original=original))`, where `_init_cookie_dependencies(cls, *, original)` takes
only `cls` (guarded by `if not hasattr(BaseState, "get_skip_vars")`, true on 0.12.x). reflex 0.12.1a1 (#8269, perf of dynamic
routes) changed `BaseState._init_var_dependency_dicts(cls)` -> `(cls, added_vars=None)` and `_update_substate_vars` now calls
`state._init_var_dependency_dicts(added_vars)` for every state in the tree. `_update_substate_vars` runs from
`setup_dynamic_args` (every `add_page` with a `[arg]` route) and `add_var`. Result:
`TypeError: _init_cookie_dependencies() takes 1 positional argument but 2 positional arguments (and 1 keyword-only argument) were given`
from `app.add_page(...)` while importing the app module -> `reflex run` (dev and prod) exits before serving; `reflex compile` fails.

| | reflex 0.12.1a1 + rxe 0.10.0 (new-ent) | reflex 0.12.0 + rxe 0.10.0 (prev-ent) |
|---|---|---|
| `src/dynroute` (AuthPlugin + `/post/[pid]`) `reflex compile --dry` | TypeError | Success |
| same, `reflex run` dev / `--env prod` | server exits (TypeError), connection refused | serves `/post/7` (direct + client nav), 0 tracebacks |
| same with `DYN_AUTH=0` (no AuthPlugin) | serves `post 7` | serves `post 7` |
| fixture `fx/auth/src/vauthd` (`/item/[item]`, the #7360 deep-link fixture) compile | TypeError | Success |
| `probes/addvar_probe.py` (AuthPlugin() then `S.add_var` / `rx.State.setup_dynamic_args`) | both TypeError | both OK |
| `src/routes` with static extra routes (`/Login`, `/LOGOUT`, `/forbidden`) | `/Login`,`/LOGOUT` rejected: `RouteValueError: Route \`Login\` conflicts with route \`login\`; routes are matched case-insensitively.` (#7882, intended); `/forbidden` duplicate error | `/Login`,`/LOGOUT` accepted (silently unreachable); `/forbidden` same duplicate error |

Repro (stranger-proof; needs only the two PyPI venvs):
```
SB=<scratch root>; D=<DEST>/src/dynroute            # rxconfig.py + dynroute/dynroute.py, 25 lines total
cp -R $D /tmp/dynroute && cd /tmp/dynroute
CI=true REFLEX_TELEMETRY_ENABLED=false $SB/envs/new-ent/bin/reflex compile --dry    # -> TypeError (traceback: dynroute-dev-new-traceback.txt)
rm -rf .web reflex.lock; CI=true REFLEX_TELEMETRY_ENABLED=false $SB/envs/prev-ent/bin/reflex compile --dry  # -> Success
# runtime: bin/run.sh start new-ent <copy> dynroute-dev-new dev  -> START FAILED; drivers/drive_dynroute.py on prev renders the page
```
Who is hit: every reflex-enterprise app that enables `AuthPlugin` (OIDC) and has at least one dynamic route page, or adds a
state var at runtime — i.e. typical authenticated apps with `/item/[id]` pages cannot start after `pip install -U reflex`
(rxe 0.10.0 pins no upper bound on reflex). It is a private-API break (`_init_var_dependency_dicts` signature) that the
downstream monkeypatch depends on; fix either side (rxe: forward `*args, **kwargs` through `_init_cookie_dependencies`; reflex:
keep calling the hook positionally-compatible, or provide `get_skip_vars`-style hook). Downstream issue -> belongs to
reflex-enterprise's tracker too, but it blocks the reflex release.
Note for reproducers: running `reflex compile` with one venv then the other in the same dir leaves a `reflex.lock` from the first;
Reflex then refuses (`The persisted lockfile is out of sync ... Delete .../reflex.lock`) — delete it between venvs.

## 8. MCP OAuth on Redis (`fixtures/enterprise/auth/src/entauth` + `scripts/check_mcp_oauth_redis.py`), dev 3461/8461, Redis 8469, mock IdP 8468
Driver venv `enterprise-drv-new` (new-ent freeze + playwright 1.66); the driver only talks HTTP, so the same driver serves both apps.
Flow: dynamic client registration (valid + invalid scope), partial consent (untick `items:write`), app-consent denial,
unregistered-scope request, IdP denial, code exchange, MCP tools/resources with the scoped token (whoami, scoped_write,
private resource, background event 4/30 steps, flow-state reveal, admin computed vars, 2x15 parallel queue_event hammer),
refresh rotation + replay, revocation, old access token after refresh.

| run | result |
|---|---|
| prev-ent, fresh copy, Redis flushed | complete; granted scope `profile:read`; every step as expected |
| new-ent, fresh copy (`runs/entauth_new2`), Redis flushed, run 1 + run 2 | complete, **identical to prev** after normalizing ids/pids/tokens (`out/auth/mcp-oauth-{new,prev}.json`) |
| new-ent, long-lived server (`runs/entauth_new`, after ENT-30 runs on same Redis) | 2 earlier attempts failed: (a) code exchange gave no `access_token` (KeyError), (b) after IdP login the `/agent-consent` page bounced back to `/login?redirect_to=/agent-consent…` (server log: `Auth callback succeeded; redirecting to '/agent-consent?…'`, 0 tracebacks). Not reproduced on a clean start (2/2 pass) — recorded as anomaly, most likely leftover Redis/session state from the earlier ENT-30 runs on the same Redis DB; not enough evidence to call it a bug. |

MCP `whoami` router data: url/page/route_id `/_reflex/mcp` only, no client_token/session_id/backend_url, same on both.
`unregistered_scope` browser step "stuck" on both = harness (callback route not intercepted on a fresh page), raw 302 carries
`error=invalid_scope` correctly. IdP denial lands on the app's `/callback` error page with an error ID on both.

## 9. Odds and ends
- rxe's own `oidc` demo (v0.10.0 tarball): new dev 1/1, new prod 1/1, 0 server tracebacks, 0 page errors (`out/demos/oidc_*`).
- `probes/override_audit.py` (`out/override-{new,prev}-ent.json`): of every rxe method overriding / monkeypatching a reflex
  base method, the only signature difference new vs prev is `BaseState._init_var_dependency_dicts(cls)` ->
  `(cls, added_vars=None)` (overridden by rxe's Generic/Snowflake/Databricks OIDC states via the `HTTPCookie.__set_name__`
  patch -> E-NEW-1); plus new `_rebindable_dep_names` attrs on base classes (additive, unused by rxe).
- #7882 (case-insensitive duplicate routes): see §7 table, `/Login` / `/LOGOUT` next to rxe's `/login` / `/logout` now raise
  `RouteValueError` (intended behaviour change; previously silently unreachable).

## NOT_COVERED
- vauth prod xtab (ENT-30 prod half) — dev only, plus coregd GET_DELTA check in dev+prod.
- ENT-42 / entgrid on prev (passed on new, nothing to baseline).
- AG Grid demo failures beyond the known list were not re-investigated individually (identical counts on prev).
- Snowflake / Databricks OIDC providers (no test IdP) — only the Generic provider was driven; the E-NEW-1 code path is shared.
- Multi-worker / multi-replica Redis behaviour; Windows/Linux hosts (macOS only this pass).
- MCP over prod single-port with OAuth (dev only; prod MCP without OAuth covered by parity §5).
