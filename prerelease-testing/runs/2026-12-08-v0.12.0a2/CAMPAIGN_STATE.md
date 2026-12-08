# Campaign state — 0.12.0a2 re-verification pass on the reflex 0.12.0 train (2026-12-08)

Agents read this first, then `AGENT_BRIEF.md` (same directory). The previous pass (0.12.0a1, 2026-12-04) is in
`../2026-12-04-v0.12.0a1/`: its `FINDINGS.md` numbers the findings this pass re-verifies, and each cluster directory
there (`sessions/`, `streams/`, `bgstate/`, `forms_upload/`, `enterprise/`, `upgrade/`, `guide/`) holds the original
apps, drivers and `NOTES.md` with exact rerun commands, plus a `## VERIFICATION (independent)` section.

## What is under test
- **reflex 0.12.0a2 + reflex-base 0.12.0a2** (tag `v0.12.0a2`, branch `r/pre-2026.12.04-47424220534` @ `a9a866ce0`).
  Every other train package is unchanged since a1 (components-core/radix 0.12.0a1, plotly 0.11.0a1, the rest patch
  a1s). Discovery: **21/21 published** (`preflight/discovery.txt`).
- Downstream on PyPI since a1: **reflex-enterprise 0.9.15** (rxe #318 AG Grid fixes, #319 OIDC ML-DSA, #320 bearer-session
  writes take the event context's lock, #321/#322 test fixes), **xy 0.0.10** (xy#560: accepts session-bound client
  tokens), reflex-workflow 0.2.0, reflex-otel 0.2.1, reflex-build-sdk 0.1.6, reflex-hosting-cli 0.2.6.
- Preflight (orchestrator, done): reflex 0.12.0a2 requires `reflex-base==0.12.0a2` and floors every
  `reflex-components-*` at its train a1 (#8130). Stock `pip install reflex==0.12.0a2` and `pip install -U` from 0.11.0
  both resolve the whole a1/a2 train (`preflight/pip-graphs.txt`). The 8 changed source files are byte-identical to
  the tag. `.pyi` audit PASS. Blank app clean in dev and prod.

## What changed since a1 (`git log --oneline v0.12.0a1..v0.12.0a2`)
| PR | Change | Files | Risk |
|---|---|---|---|
| #8132 (+#8147) | Plain-HTTP sessions: the backend also sends a page served over plain HTTP a session cookie without `Secure` (`SameSite=Lax`, no `__Host-`), and reads it only for a page served over plain HTTP whose `Secure` cookie is missing. One warning per worker the first time a non-loopback host uses it. Safari on `http://localhost` (#8147). | `reflex/session_middleware.py` | Cookie fixation / downgrade: a plain cookie planted over HTTP read on an HTTPS request; spoofed `X-Forwarded-Proto` / `Origin`; `trusted_proxy_hops`; TLS-terminating proxy; prod + Redis multi-worker; dev on LAN IP; uploads |
| #8141 | Root event-processor context has no session; code outside any request or event (plain thread, executor, `call_soon_threadsafe` from a thread) raises `SessionAuthorizationError` for a client token; lifespan tasks stay `SYSTEM`; error says how to pass a session | `reflex/app.py`, `reflex_base/event/context.py`, `event_processor.py` | Lifespan tasks, background tasks, `rx.App` startup hooks, API routes, webhooks, plugins (rxe) that relied on the implicit SYSTEM |
| #8156 | `app.modify_state` in a process that does not run the server (worker script) checks the session | `reflex/app.py` | Worker scripts, reflex-workflow, cron jobs that touch state |
| #8030 | Compile defers full GC, skips GC at exit of compile/export | `reflex/reflex.py`, compiler | Memory growth on big apps, export correctness |
| #8115, #8117, #8160 | Logging: reflex logger level passes the lowest handler level; `--json` lines carry extras only for reflex's own loggers; otel flush flushes log handlers | `reflex_base/utils/log.py`, `otel.py` | Log noise or loss at the terminal, `--loglevel` semantics, reflex-otel 0.2.1 integration |
| #8130 | Sibling floors at the train | `pyproject.toml` | Resolution only (verified in preflight) |

## Findings to re-verify (from `../2026-12-04-v0.12.0a1/FINDINGS.md`)
Run the positive control FIRST where one exists (the a1 venv in which it reproduced), then the original repro on a2.
| finding | what | expected on a2 | positive control | cluster |
|---|---|---|---|---|
| 001 | rxe ModelWrapper/SSRM 403 in dev | fixed (rxe 0.9.15) | `$SB/envs/enterprise-demo-new` (a1 + rxe 0.9.14) | downstream_a2 |
| 002 | plain-HTTP prod + dev-by-LAN cookie dropped, uploads 403 | fixed (#8132) | `$SB2/envs/ctrl-0.12.0a1` | sessions_a2 |
| 003 | rxe Add dialog drops bool columns | fixed (rxe 0.9.15) | `$SB/envs/enterprise-demo-new` | downstream_a2 |
| 004 | `load_dotenv()` REFLEX_* ignored (#7144) | unchanged (intended) | — | findings_a2 |
| 005 | two copies of one app, different keys, reset each other | unchanged? | ctrl a1 | sessions_a2 |
| 006 | call_script scope lost 76 names (#7870) | unchanged (docs) | — | findings_a2 |
| 007 | blocked localStorage: Application Error; 0.12 bootstrap never connects | unchanged? | ctrl a1 | sessions_a2 |
| 008 | context-less `modify_state` runs as SYSTEM | fixed (#8141, #8156) | ctrl a1 | sessions_a2 |
| 009 | short `REFLEX_SECRET_KEY` raw traceback | unchanged? | ctrl a1 | sessions_a2 |
| 010 | mixin warning via deprecated `console.warn` | unchanged? | — | findings_a2 |
| 011 | `ImmutableStateError` hint for `rx.get_state` result under Redis | unchanged? | — | findings_a2 |
| 012 | `BaseVarShadowsInheritedVarError` says 0.11.0 | unchanged? | — | findings_a2 |
| 013 | event payload > 1 MB dropped silently | unchanged (pre-existing) | — | findings_a2 |
| 014 | `/_upload` 500 on a `files` part without filename | unchanged (pre-existing) | — | findings_a2 |
| 015 | `rx.upload` only in an app wrap: backend-only start no `/_upload` | unchanged (pre-existing) | — | findings_a2 |
| 016 | sibling floors; `rx.toast.dismiss` injection under pip -U; false "has no `name`" warning in `rx.form.field` (radix skew, `/mnt/project-files/qa-0.12.0a1/form_field_warning/`) | fixed (#8130) | `$SB/envs/pip-upgrade` (a1 graph) | findings_a2 |
| 017 | #7958 fix never reaches an old `alembic/env.py` | unchanged? | — | findings_a2 |
| 018 | #7905 raw traceback / `initial_value=[]` IndexError | unchanged | — | findings_a2 |
| 019 | core sdist rebuild loses `core/upload.pyi` | core not re-released: unchanged | — | findings_a2 |
| rxe MCP | rxe main unit tests on reflex 0.12.0a1: MCP upload tools "State is read-only" (bare `state_manager.modify_state`) | fixed (rxe #320) | `$SB/envs/new-ent` (a1 + rxe 0.9.14) | downstream_a2 |

## Clusters and ports
| cluster | covers | explore ports (FE / BE) | verifier ports |
|---|---|---|---|
| orchestrator | preflight, smoke, guide re-check | 3050-3059 / 8050-8059 | — |
| `sessions_a2` | findings 002, 005, 007, 008, 009; #8132/#8141/#8156 adversarially | 3140-3159 / 8140-8159 | 3900-3919 / 8900-8919 |
| `downstream_a2` | findings 001, 003, rxe MCP; rxe 0.9.15 MCP/OAuth, tokens across upgrade, shipped demos; xy 0.0.10; reflex-workflow/otel | 3600-3639 / 8600-8639 | 3980-3999 / 8980-8999 |
| `findings_a2` | findings 004, 006, 010-019; #8030, #8115/#8117/#8160 | 3220-3239 / 8220-8239 | 3960-3979 / 8960-8979 |
| `runtime_gaps_a2` | a1 coverage gaps in streams / bg state / upgrade (see brief) | 3300-3339 / 8300-8339 | 3940-3959 / 8940-8959 |
| `deploy_gaps_a2` | a1 coverage gaps in deployment shapes for sessions (see brief) | 3460-3519 / 8460-8519 | 4000-4019 / 9000-9019 |

Redis: start your own on the LAST backend port of your range.

## Environment
- `SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa` (a1 pass), and
  `SB2=$SB/a2` (this pass).
- a2 venvs (READ-ONLY), built by `bootstrap_envs.sh`: `$SB2/envs/new` (`reflex[db]==0.12.0a2`), `$SB2/envs/prev`
  (0.11.0), `$SB2/envs/ctrl-0.12.0a1` (a1 with the a1 train siblings; positive control), `$SB2/envs/driver`,
  `$SB2/envs/new-ent` (a2 + `reflex-enterprise[mcp]==0.9.15` + oidc-provider-mock), `$SB2/envs/prev-ent` (0.11.0 + rxe 0.9.15),
  `$SB2/envs/pip-stock`, `$SB2/envs/pip-upgrade` (pip-resolved a2 graphs).
- a1 venvs still present (READ-ONLY): `$SB/envs/new` (a1), `$SB/envs/new-ent` / `prev-ent` (rxe 0.9.14 on a1 / 0.11.0),
  `$SB/envs/enterprise-demo-new` / `enterprise-demo-prev` (rxe 0.9.14 + demo deps), `$SB/envs/pip-upgrade` (a1 pip -U graph:
  radix 0.11.0, sonner 0.10.0), `$SB/envs/dotenv-new` / `dotenv-prev`, `$SB/envs/sessions-sio` (python-socketio client).
- 4 CPU, 15 GB RAM. Chromium `/opt/pw-browsers/chromium` only (no Firefox or WebKit: Safari/WebKit is being validated
  in a separate thread on a Mac, so leave it out). Python 3.11–3.14 via `uv venv --python`.
- Helpers: `$SB/bin/srv_start.sh <venv> <appdir> <log> <wait-url> -- <reflex args>` (own process group, prints
  `PGID=`, waits for HTTP 200) and `$SB/bin/srv_stop.sh <pgid>`.
- Release source and docs: `git -C /home/user/reflex show v0.12.0a2:<path>` (e.g. `docs/api-routes/sessions.md`,
  `reflex/session_middleware.py`). rxe source at its tag: `/home/user/reflex-enterprise` (read-only;
  `git -C /home/user/reflex-enterprise show v0.9.15:<path>` after `git fetch --tags`).
- Artifacts: `/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/<cluster>/` (agents never run git there).
