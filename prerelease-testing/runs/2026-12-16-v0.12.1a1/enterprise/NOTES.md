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
