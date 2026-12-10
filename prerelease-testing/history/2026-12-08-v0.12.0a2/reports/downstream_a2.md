# downstream_a2: structured report

CLUSTER: downstream_a2

SUMMARY: rxe 0.9.15 fixes all three downstream failures a1 found on reflex 0.12. The controls (a1 + rxe 0.9.14) still reproduce each one; a2 + rxe 0.9.15 passes in dev, prod and an exported frontend on another origin. The three are FINDING-001 (ModelWrapper/SSRM 403), FINDING-003 (Add dialog drops bools) and the MCP upload "State is read-only" error (memory, disk and Redis; anonymous and OAuth). The gaps are filled. API tokens and MCP grants issued on 0.11.0 + rxe 0.9.14 stop working after the upgrade with a clean 401 or invalid_grant, and new ones work. The shipped rxe v0.9.15 demos, the vauth OIDC fixture, xy 0.0.10 (dev and prod; 0.0.8 control fails) and reflex-workflow 0.2.0 + reflex-otel 0.2.1 all work on a2. No new issue. reflex-otel 0.2.1 does not contain the log bridge yet.

ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/downstream_a2/ (NOTES.md has every command)

TESTS:
- [pass] FINDING-001 control (a1 + rxe 0.9.14, dev 3600/8600): /model, /ssrm 0 rows, data route 403 "The session does not authorize this client token." (reproduces)
- [pass] FINDING-001 control, exported frontend on 3602 + backend-only 8602 (case a1 only inferred): 0 rows, 403 (confirmed)
- [pass] entgrid a2 + rxe 0.9.15 dev: 7/7 (20 rows /model and /ssrm, bump, bg task, State column_defs)
- [pass] entgrid a2 prod single port 3601: 7/7
- [pass] entgrid a2 exported frontend 3602 + backend-only 8602 (REFLEX_DEPLOY_URL=http://localhost:3602): 7/7
- [pass] FINDING-003 a2 add dialog ticked bool -> owes_me 1 (dev, prod, export); unticked -> 0 (dev, prod, export); control a1 stores 0
- [pass] drive_edit (ModelWrapper inline edit via queueEvents value_setter, never run in a1): age 77 persisted in dev, prod, export
- [anomaly] exported frontend without REFLEX_DEPLOY_URL: every websocket 403 in the browser. The backend logs a clear one-time warning naming REFLEX_DEPLOY_URL / cors_allowed_origins; the browser console shows only "Unexpected response code: 403". By design.
- [pass] rxe MCP control (a1 + rxe 0.9.14 memory): queue_event on upload handler -> "State is read-only outside of the event that holds its lock" (anonymous and OAuth)
- [pass] rxe MCP a2 anonymous memory/disk/Redis: grant 200, list tools, read (count, computed doubled), write (bump, multi_yield, bg task), upload_required + POST 200, ticket replay 401, 40 parallel bumps 0 errors, isolation
- [pass] rxe MCP a2 OAuth memory/Redis (oidc-provider-mock): DCR 201, PKCE exchange 200, whoami who-alice, scoped_write, private resource, upload 200; REST event bump/whoami 200 and retrieve_state 200 with the OAuth bearer
- [anomaly] retrieve_state preflight 503 path not reachable end to end. Stopping the IdP changes nothing (cached userinfo, registry ENT-36). A 15 s IdP token lifetime makes the consent page bounce back to Sign in (shots/a2-m15-consent.png). Not investigated.
- [anomaly] fastmcp logs a full ERROR traceback for an anonymous read of a protected resource (2 per run, same on control)
- [pass] tokens across upgrade 0.11.0+rxe 0.9.14 -> a2+rxe 0.9.15 (same dir + Redis): old REST/MCP/OAuth access tokens 401 with clear body/WWW-Authenticate; old refresh 400 invalid_grant "the session behind this grant has expired; re-run the authorization flow"; new grant, new MCP token, OAuth re-run all work; server log clean
- [pass] rxe v0.9.15 demos dev on a2: dnd 27/0, flow 22/0, mantine 23/0, map 4/0 (OSM tiles blocked by proxy), highcharts 13/0 (a11y warnings), tickets 18/0 (3 tracebacks = ENT-15 bad-arg probes)
- [pass] AG Grid demo dev on a2: smoke 20/20, coldefs 7/7, features 46/47, model 24/29. Identical on 0.11.0 + rxe 0.9.15 and equal to the fixture's recorded baseline (clipboard driver assumption, ENT-32).
- [pass] vauth OIDC a2 dev + Redis: login/protected add/reload/logout ok, cookie sync 200; vdrv xtab 2/2 logged out 0 accepted; away 2/2
- [pass] xy 0.0.8 control on a2: 8/8 FAIL, ValueError "cannot build a valid xyd1 token" (reproduces)
- [pass] xy 0.0.10 on a2 dev and prod, and on 0.11.0 dev: 8/8 (@rxy.data scatter + @rxy.figure render, both update on event, hover payload, navigation, reload)
- [anomaly] xy[reflex] floors reflex>=0.9.6 with no cap, so an xy 0.0.8 app upgraded to reflex 0.12 resolves and then silently shows no charts (server-side ValueError only)
- [pass] reflex-workflow 0.2.0 + reflex-otel 0.2.1 + reflex 0.12.0a2 resolve with uv and pip; floors (none / reflex-base>=0.10.0) admit a2 and 0.12.0 final
- [pass] minimal workflow on Postgres 16 with ReflexInstrumentor + console traces: submit -> wake_in -> approve, spans expense_qa.submit/approve outcome ok
- [anomaly] otel log bridge: not in published reflex-otel 0.2.1 (unreleased news fragment at v0.12.0a2); OTEL_LOGS_EXPORTER=console exports nothing; reflex-base a2 otel.flush() runs without error

REVERIFIED:
- FINDING-001: fixed. Control enterprise-demo-new (a1 + rxe 0.9.14) still 0 rows + 403 in dev and in the cross-origin export. a2 + rxe 0.9.15: 20 rows in dev, prod and export.
- FINDING-003: fixed. Control stores owes_me 0. a2 stores 1 when ticked and 0 when unticked, in dev, prod and export.
- rxe-MCP (#320): fixed. Control $SB/envs/new-ent (memory) gives "State is read-only ..." on the upload tool, anonymous and OAuth. a2 + rxe 0.9.15 gives upload_required and the POST returns 200 on memory, disk and Redis.

ISSUES: none new.

NOT_COVERED: the retrieve_state 503 / stale-claim path end to end (see anomaly); ML-DSA-65 id tokens (the mock IdP only signs RS256); demos in prod; OIDC prod/stale and the entauth explorer suite; the a1 → a2 browser-session behaviour of an MCP grant beyond the REST/MCP token checks; reflex-workflow inside a running Reflex app (it was a standalone script); pip-installed workflow run (only resolved); WebKit/Firefox (Chromium only; a WebKit run would add Safari's credentials:'include' + SameSite=None/Partitioned cookie handling for the cross-origin grid fetch).
