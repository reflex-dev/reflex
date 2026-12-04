# Campaign state — 0.12.0a1 pass on the reflex 0.12.0 train (2026-12-04)

Agents read this first, then `AGENT_BRIEF.md` (same directory). Short and factual on purpose.

## What is under test
- **reflex 0.12.0a1 + reflex-base 0.12.0a1 + reflex-components-core 0.12.0a1 + reflex-components-radix 0.12.0a1**,
  released from `r/pre-2026.12.04-47424220534` @ `2de99ec92` (tag `v0.12.0a1`). Also re-released as alphas:
  plotly 0.11.0a1 (breaking: Plotly.js 4), code 0.11.1a1, dataeditor 0.10.2a1, gridjs 0.10.1a1, lucide 1.1.3a1,
  markdown 0.10.1a1, moment 0.10.2a1, react-player 0.10.1a1, recharts 0.10.1a1, sonner 0.10.1a1.
- Discovery script: **21/21 packages published** (wheel + sdist).
- Preflight (orchestrator): every changed Python source file in the installed `new` venv is byte-identical to the tag
  (124 files); the 28 files of `packages/reflex-frontend/src` are byte-identical to the wheel's
  `reflex_base/.templates/web`. `.pyi` audit PASS (122 stubs, wheel == sdist). `py.typed` present in all 14 packages.
  Building `reflex-components-core` **from its sdist** loses `core/upload.pyi` (35 vs 36 stubs). Blank app smoke clean in dev and prod.
- Published `reflex` requires `reflex-base==0.12.0a1`, `reflex-components-core>=0.12.0a1`, but **`reflex-components-radix>=0.11.0`,
  `sonner>=0.10.0`, `plotly>=0.10.0`, `dataeditor>=0.10.1`**. A stock `pip install reflex==0.12.0a1` (no `--pre`) and a
  `pip install -U reflex==0.12.0a1` from 0.11.0 both resolve **radix 0.11.0, sonner 0.10.0, plotly 0.10.0, dataeditor 0.10.1**
  (venvs `$SB/envs/pip-stock`, `$SB/envs/pip-upgrade`). Whether that graph works is the upgrade cluster's question.
- **reflex-enterprise 0.9.14** from PyPI (requires `reflex[db]>=0.9.6`, `httpx2>=2.12.0`); run its apps with `CI=true`.
  Its checkout at tag `v0.9.14` is `/home/user/reflex-enterprise` (read-only; demos under `demos/`).
- Previous stable (baseline): **reflex 0.11.0** (`$SB/envs/prev`, all siblings at 0.11.0-era finals).

## What changed since 0.11.0 (`git log --oneline v0.11.0..v0.12.0a1`: 178 commits; read every CHANGELOG.md top entry at the tag)

### Breaking changes (the 7 in the root changelog, plus the package-level ones)
| PR | Change | Risk (what to hunt) |
|---|---|---|
| #7313 | Background tasks get the state itself, not `StateProxy`; writes outside `async with self` raise `ImmutableStateError`; `StateProxy`/`ReadOnlyStateProxy`/`ImmutableMutableProxy` removed; `rx.get_state` returns the state | Mutations through nested containers/objects outside `async with`; `get_state` of other states in bg tasks; re-entrant `async with`; bg task + SharedState; error message quality for `from reflex.istate.proxy import StateProxy`; prod+Redis |
| #7381 | Two mixins declaring the same var raise `MixinVarNameConflictError` | ComponentState + mixins; existing apps hit at import; message quality |
| #7540 | Form `on_submit` uses only `name`; `id` no longer adds a field; slider `range[]` becomes a list in dict handlers; `rx.form.FormData` | Legacy id-only forms silently lose fields; compile warning still names the control; radix form.field/control (#7724, #7859) |
| #7761 | A single-handler trigger returns a result stream; throttle/debounce/temporal return streams | Components that use the trigger's return value (e.g. `loadOptions`, `onChange` returning a promise, react-select, AG Grid callbacks); unhandled rejections when a handler raises; memory/stream leaks on rapid events |
| #7905 | A computed var reading another computed var with `initial_value` compiles from that initial value | Existing apps with `initial_value=None` now fail to compile; error message quality |
| #7970 | `httpx2` replaces `httpx`; OS certificate store for HTTPS | Fresh install lacks `httpx`; apps importing it; corporate proxy / custom CA (this sandbox has a proxy CA in `/root/.ccr/ca-bundle.crt`): `reflex init` templates, bun install, `reflex deploy` |
| #8089 | Client token only in the Socket.IO CONNECT auth payload, not `?token=` | Custom socket.io clients; proxies; token never in URLs/logs |
| #7364 (base) | Session ownership enforced by default; `SessionAuthorizationError`; uploads 403 for an unowned token; `REFLEX_SESSION_TOKEN_MODE=warn/off`; `SessionToken.SYSTEM` | `app.modify_state` from API routes / webhooks / bg threads; restart without `REFLEX_SECRET_KEY` resets state; multi-worker prod with/without shared key; reverse proxy without `/_reflex/session` |
| #7364 (core) | Uploads carry the session cookie; unowned → 403 | Cross-origin frontend/backend (dev ports differ!), `api_url` set to another host, cookies SameSite |

### New features
| PR | Change | Risk |
|---|---|---|
| #7361/#7362/#7363 | Signed browser sessions: HttpOnly cookie, `POST /_reflex/session`, renewal, `session_token_max_age` (7 d), `REFLEX_SECRET_KEY` (≥32 bytes, comma-separated rotation) | Hydration ordering (#7363 establishes the session while hydration begins); multi-tab; incognito; cookies blocked; renew while idle; key rotation; prod single-port vs dev split ports; Redis multi-worker |
| #7761 | Non-event `yield`/`return` values stream to the dispatching JS (`addEvents(...)` returns a result stream; `for await`, `await` last value, rejects on raise) | Values of every JSON type, large values, generators that mix events and values (must raise TypeError), bg handlers, chained events, cancellation/supersede, disconnect mid-stream |
| #7955 | `await rx.call_script/call_function/run_script` in a bg handler; `BrowserScriptError`, `TimeoutError` (`browser_call_timeout`, `timeout=`), `BrowserDisconnectedError` (`browser_call_grace_period`), `EventHandlerTypeError` inside `async with self` | Tab reload/close mid-call, two tabs same token, script that returns a Promise, a script that never returns, huge result, Redis/prod |
| #8090 | `rx.plugins.UploadPlugin` serves `/_upload`; implicit when the app uses uploads; custom `rx.upload_files` without `rx.upload` must add it; `disable_plugins` → `ConfigError` from `rx.upload`/`rx.get_upload_url`; stop serving after an app stops using uploads (next compile); `Plugin.post_frontend_compile` | Backend-only start (`--backend-only`, prebuilt frontend), export + separate backend, hot reload adding/removing upload, multi-page where only one page uploads |
| #7033 | `state_explicit_event_handlers` config | Methods called from components without `@rx.event`; mixins; ComponentState |
| #7315 | `Var.dispatch_value` speculative update | Event chains, backend overwrite ordering |
| #7583 (perf) | Components re-render only when a field they read changes | Stale UI: computed vars, `rx.foreach` over nested data, `rx.memo`, client_state, vars read via `.to_string()`, substates |
| #7870 (perf) | Scripts run without direct `eval`; only `utils/state.js` exports + `addEvents, socket, navigate, params, token` + globals are in scope | Existing `rx.call_script` code using names that are no longer in scope (regression for user scripts) |
| #7144 | rxconfig.py not re-executed; `REFLEX_*` set by app module (`load_dotenv()`) no longer reaches config | Apps relying on that |
| #8079 | `@rx.dynamic` deprecated | Warning text |

Everything else in the four changelogs is in scope as "adjacent" — note anything odd you see.

## Findings to re-verify (from `REGISTRY.md`; positive control FIRST where one exists)
Last recorded pass on this branch is 0.10.1a2; there was no pass for 0.11.0, so REGISTRY statuses are as of 0.10.1.
Re-verify only the items the 0.12 changes touch:
| id | what | cluster |
|---|---|---|
| HYD-01, HYD-02 | Fresh profile: nothing written to local/session storage on first load (NOTE: 0.12 now sets an HttpOnly session cookie and "routing-token and freshness keys scoped to each backend URL" by design — report exactly what is written, and whether it matches the sessions guide) | sessions |
| ENT-16, DOC-14 | No `client_token`/`session_id` in URLs, REST/MCP responses, websocket frames, prerendered HTML or DOM (now also: not in the socket URL, #8089) | sessions, enterprise |
| EVT-04 | Prod + Redis + default workers: backend-initiated deltas all delivered | bgstate |
| STATE-05, STATE-11…19 | Metaclass/class-attribute guard behavior | bgstate |
| STATE-20, STATE-21 | 0.11 → 0.12 saved sessions survive (or reset by design under session enforcement?) | upgrade |
| CMP-01, EVT-02 | Hostile upload filenames stay in the upload dir; `client_error` with no payload ignored | forms_upload |
| PKG-09/08/05 | Fresh `reflex[db]` installs resolve the whole train | upgrade |
| ENT-01/02, CLI-03 | rxe deprecated shims still work with a warning | enterprise |

Known and filed (do NOT re-report unless changed): every `filed-open`/`open` row in `REGISTRY.md` (EVT-08…17, HYD-03…16, STATE-20…37, ENT-*).

## Clusters and ports
| cluster | covers | explore ports (FE / BE) | verifier ports |
|---|---|---|---|
| orchestrator | preflight, smoke | 3050-3059 / 8050-8059 | — |
| `sessions` | #7361-#7364, #8089, #8061, HYD-01/02, ENT-16 | 3140-3159 / 8140-8159 | 3900-3919 / 8900-8919 |
| `streams` | #7761 (breaking + feature), #7955, #7870 | 3180-3199 / 8180-8199 | 3920-3939 / 8920-8939 |
| `bgstate` | #7313, #7381, #7713, #7964, #7907, #7033, #7315, #7583, EVT-04, STATE-* | 3300-3339 / 8300-8339 | 3940-3959 / 8940-8959 |
| `forms_upload` | #7540, #7724, #7859, #8090, #7364 (uploads), CMP-01 | 3220-3239 / 8220-8239 | 3960-3979 / 8960-8979 |
| `enterprise` | rxe 0.9.14 on 0.12.0a1 vs 0.11.0 | 3600-3639 / 8600-8639 | 3980-3999 / 8980-8999 |
| `upgrade` | reflex-examples 0.11.0 → 0.12.0a1 in place; pip-resolved graph (radix 0.11 etc.); #7905, #7970, #7144 | 3460-3519 / 8460-8519 | 4000-4019 / 9000-9019 |

Redis: start your own on the LAST backend port of your range.

## Environment
- `SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`
- Venvs (READ-ONLY): `new` (reflex[db]==0.12.0a1), `prev` (0.11.0), `driver` (playwright/httpx/websockets),
  `new-ent` / `prev-ent` (+ reflex-enterprise[mcp]==0.9.14, oidc-provider-mock), `pip-stock` / `pip-upgrade` (pip-resolved graphs, see above).
- 4 CPU, 15 GB RAM, ~60 GB disk. Chromium `/opt/pw-browsers/chromium`. Python 3.11–3.14 via `uv venv --python`.
- Helpers: `$SB/bin/srv_start.sh <venv> <appdir> <log> <wait-url> -- <reflex args>` (starts in its own process group,
  prints `PGID=`, waits for HTTP 200) and `$SB/bin/srv_stop.sh <pgid>`.
- Docs at the tag: `git -C /home/user/reflex show v0.12.0a1:docs/api-routes/sessions.md` (also `docs/api-reference/plugins.md`,
  `docs/advanced_onboarding/configuration.md`, `docs/events/yield-events.md`-like pages: `git -C /home/user/reflex ls-tree -r --name-only v0.12.0a1 docs | grep -i <topic>`).
- Artifacts: `/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/<cluster>/` (worktree of branch
  `testing/prerelease`; the orchestrator commits — agents never run git there).

## Guide fix thread
Pending guide items go to "Fix the 0.12 upgrade guide from QA review" (cmsg_01BK1hJKK3n3odGseogpgHu23xCGpA96wT11dWAyrpv7Z3).
