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
