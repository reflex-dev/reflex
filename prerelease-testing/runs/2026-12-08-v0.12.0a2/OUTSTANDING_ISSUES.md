# Outstanding issues to file after 0.12.0 (draft, nothing filed yet)

Everything below survived adversarial verification (or is an a1 finding re-confirmed on 0.12.0a2), and is not covered by a
fix in flight. Duplicates were searched with `gh api search/issues` on 2026-12-08 (`triage/dedupe-search.md`): only #6345
and #7263 overlap, noted inline. Each entry gives the proposed title, repository, severity, and where a stranger finds the
repro. Repro paths are relative to this run directory (and the a1 run directory for a1 findings); the project-files mirror
is `qa-0.12.0a2/` and `qa-0.12.0a1/`.

Fix-before-release items (FINDING-020, FINDING-021) and the maintainer decisions are in `RELEASE_PLAN.md`, not here. If a
decision there goes to "after the release", its entry moves here.

## reflex-dev/reflex

### Sessions and deployment
| # | proposed title | sev | origin | repro | notes |
|---|---|---|---|---|---|
| 1 | Tabs get a new client token and lose state when a Redis-backed worker dies, panics at shutdown, or the tab reloads during a long event chain | medium | FINDING-024 (pre-existing) | `runtime_gaps_a2/NOTES.md` t_kill.py; `bugfix_sweep_a2/NOTES.md` section 7 | **Comment on open #6345** with the three deterministic repros and the verifiers' root cause (`token_manager.py:353-364` never checks the record's instance is alive) instead of a new issue. |
| 2 | Workers started by uvicorn/granian `--workers` each compile into the shared `.web` and `reflex.lock` | medium | FINDING-025 (pre-existing) | `deploy_gaps_a2/NOTES.md` "ISSUES / C" | Document the deploy command (export first, `REFLEX_SKIP_COMPILE`) or guard `App.__call__`. |
| 3 | FINDING-008's fail-closed session check is bypassed on free-threaded Python: executor threads keep SYSTEM or another request's session | medium | FINDING-023 | `sessions_a2/NOTES.md` VERIFICATION, FIXED CLAIM FINDING-008 | Unless decided as fix-before-release (RELEASE_PLAN decision 3). Security-relevant; consider a private advisory-style issue. |
| 4 | Dev: with api_url on the LAN address and the page opened at localhost, sessions fail silently | low | FINDING-026 | `sessions_a2/NOTES.md` ISSUE 2 | Ask: a console hint when the session cookie is blocked as cross-site. |
| 5 | An app in a cross-site iframe over plain HTTP loses its session; the upload 403 says to reload | low | FINDING-027 | `webkit/SAFARI_RESULTS.md` | Better upload 403 message; guide line G-6. |
| 6 | A forged `http://` Origin logs the plain-HTTP warning on an HTTPS deployment and uses it up | low | FINDING-028 | `sessions_a2/NOTES.md` VERIFICATION ISSUE 2 | Honor trusted `X-Forwarded-Proto` in `session_middleware.py:218`; may land with the FINDING-021 fix. |
| 7 | Without a shared key, granian/uvicorn workers reject each other's sessions and the hints blame the proxy or name `reflex run` | low | FINDING-029 | `deploy_gaps_a2/NOTES.md` section 1 | |
| 8 | Two copies of one app on one host with different keys reset each other's state | low | a1 FINDING-005 | a1 `sessions/NOTES.md` S-3; `sessions_a2/` | a1 decision 3 still open: keep the design and add a hint, or mix the origin into the cookie name. |
| 9 | Blocked localStorage (or third-party cookies blocked in an iframe) shows "Application Error", and behind it the session bootstrap never connects | low | a1 FINDING-007 (pre-existing, scope widened) | a1 `streams/NOTES.md` ISSUE 1; `deploy_gaps_a2/evidence/iframe-*` | Guard `state.js:1557/1657/1944` and ThemeProvider. a1 plan called it trivially small. |
| 10 | A `REFLEX_SECRET_KEY` shorter than 32 bytes stops `reflex run` with a raw traceback | low | a1 FINDING-009 | a1 `sessions/NOTES.md` | a1 plan called it trivially small. |
| 30 | A 0.12 page connected to a 0.11 backend (mixed rollout, or open tabs after a rollback) shows no error while every event is dropped; the session 404 message blames the proxy | low | FINDING-038, FINDING-040 | `upgrade_paths_a2/NOTES.md` sections 1-2, I-2, I-3 | The guide line (G-16) is the pre-release part. After: show the connection banner when hydrate gets no answer, and name a version mismatch in the 404 hint. |
| 31 | The backend logs nothing when it refuses a session exchange (untrusted Origin), so every "state lost, uploads 403" setup is invisible in server logs | low | FINDING-039, FINDING-021, FINDING-026 | `upgrade_paths_a2/NOTES.md` I-1; `orchestrator/NOTES.md` | One warning per origin per worker, like the plain-HTTP warning. Also mention sessions in the `cors_allowed_origins` docstring (`config.py:182`). |

### Events, uploads, state
| # | proposed title | sev | origin | repro | notes |
|---|---|---|---|---|---|
| 11 | An event payload over 1 MB (e.g. a form with a named file input) is dropped with no message on either side | low | a1 FINDING-013 (pre-existing) | a1 `forms_upload/NOTES.md` | Related closed #3081. a1 decision 7 (file input bytes vs `C:\fakepath`) still open. |
| 12 | `/_upload` returns 500 with a traceback for a `files` part without a filename | low | a1 FINDING-014 (pre-existing) | a1 `forms_upload/NOTES.md` | |
| 13 | `rx.upload` used only inside an app wrap: a fresh backend-only start does not serve `/_upload` | low | a1 FINDING-015 (pre-existing) | a1 `forms_upload/NOTES.md` | Workaround `plugins=[rx.plugins.UploadPlugin()]` is in the guide. |
| 14 | `ImmutableStateError` hint "Use `async with self`" is wrong for an `rx.get_state` result under Redis | low | a1 FINDING-011 | a1 `bgstate/NOTES.md` | Trivially small. |
| 15 | `SessionAuthorizationError` for an `rx.SharedState` token says "client token" | low | sessions_a2 anomaly | `sessions_a2/NOTES.md` | Wording; could fold into 14. |

### Vars, components, compile, CLI
| # | proposed title | sev | origin | repro | notes |
|---|---|---|---|---|---|
| 16 | `StringVar.title()` differs from Python for ǆ, ß and ligatures | low | FINDING-031 (pre-existing) | `guide_claims_a2/NOTES.md` | One line in `state.js` `pyTitle` (`toTitlecase`). |
| 17 | `rx.plotly` event handlers never attach when a map figure's tiles fail to load | low | FINDING-030 (pre-existing) | `guide_claims_a2/NOTES.md` VERIFICATION ISSUE 0 | plotly.js 4 `rejectOnError` + react-plotly ordering. |
| 18 | `rx.plotly` `on_relayout` gives a Python handler no data, though docs describe `map.*` keys | low | FINDING-032 | `guide_claims_a2/verify/py/vrelayout_spec.py` | Pass the event data, or fix the docs. |
| 19 | `rx.plotly(data=...)` should accept `Figure | None` without a deprecation warning | low | FINDING-033 (pre-existing) | `guide_claims_a2/verify/py/vnonefig.py` | |
| 20 | `reflex export --zip-dest-dir` into a second directory packs the first export's zips | low | FINDING-034 | `bugfix_sweep_a2/NOTES.md` #8042 | |
| 21 | Mixin type-mismatch warning goes through the deprecated `console.warn` | low | a1 FINDING-010 | a1 `bgstate/NOTES.md` | Trivially small. |
| 22 | `BaseVarShadowsInheritedVarError` deprecation says "0.11.0" | low | a1 FINDING-012 | a1 `guide/py/probe_static.py` | Trivially small; **comment on open #7263** (now moot: the error is deprecated), or close it with the fix. |
| 23 | #7905 compile failure is a raw traceback that names neither the var nor the fix; `initial_value=[]` can still fail | low | a1 FINDING-018 | a1 `upgrade/q/cvapp` | |
| 24 | The #7958 makemigrations fix never reaches apps whose `alembic/env.py` came from 0.11 | low | a1 FINDING-017 | a1 `upgrade/q/mig_upgrade.sh` | a1 decision 5 still open; guide note shipped. |
| 25 | Building `reflex-components-core` from its sdist during an alpha train loses `core/upload.pyi` | low | a1 FINDING-019 | a1 `preflight/sdist-build.txt` | Build-env resolution of an unpinned `reflex-base`. |
| 26 | `StringVar.split()` with no argument splits into characters, where Python splits on whitespace | low | guide_claims_a2 anomaly (pre-existing) | `guide_claims_a2/NOTES.md` 1f | Behavior or docs. |

### Docs
| # | proposed title | sev | origin | notes |
|---|---|---|---|---|
| 27 | Document `Sec-WebSocket-Protocol` for hand-written proxies; correct "drops the port" for TLS on a non-default port | low | FINDING-036 | `docs/hosting/self-hosting.md` |
| 28 | #8115 changelog/observability docs: handlers present at configure time lower the `reflex` logger, and NOTSET handlers then get its records | low | FINDING-035 | Before the final changelog is materialized, if cheap. |
| 29 | reflex-base changelog files #7870 (call_script scope) only under Performance; the root changelog has no line | low | a1 FINDING-006 | Before the final changelog is materialized. The guide already covers it. |

## reflex-dev/reflex-enterprise
| # | proposed title | sev | origin | repro | notes |
|---|---|---|---|---|---|
| E1 | AG Grid ModelWrapper/SSRM show no rows on a plain-HTTP prod page from a non-loopback host (same-origin GET gets no session on reflex 0.12) | medium | FINDING-022 | `sessions_a2/NOTES.md`; `downstream_a2/verify/out/entgrid-v-a2-prod-*` | Unless RELEASE_PLAN decision 2 moves it before the release. |
| E2 | fastmcp logs a full ERROR traceback for an anonymous read of a protected MCP resource | low | downstream_a2 anomaly | `downstream_a2/NOTES.md` | Same on 0.9.14. |
| E3 | `use_single_port=True` in dev logs "Unable to find the base Starlette app" through deprecated `console.error` | low | a1 enterprise note | a1 `enterprise/NOTES.md` | Carried from a1. |

## reflex-dev/xy
| # | proposed title | sev | origin | notes |
|---|---|---|---|---|
| X1 | `xy[reflex]` accepts reflex 0.12 with xy < 0.0.10, whose charts then fail silently | low | FINDING-037 | Release note or a `reflex<0.12` cap on old xy is impossible after the fact; a guide line (G-5) is the practical fix. |
