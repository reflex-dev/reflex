# Preflight — 0.12.0a2 (orchestrator, 2026-12-08)

`SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`, `SB2=$SB/a2`. Every command runs from a
neutral directory with `uv --no-config`; nothing installs from a checkout.

| check | command | result |
|---|---|---|
| discovery | `cd $SB2 && uv --no-config run --script /home/user/reflex/.claude/skills/prerelease-test/scripts/check_release_versions.py --ref v0.12.0a2 --repo /home/user/reflex` | 21/21 published, wheel + sdist (`discovery.txt`). New since a1: reflex 0.12.0a2, reflex-base 0.12.0a2, reflex-build-sdk 0.1.6, reflex-hosting-cli 0.2.6, reflex-workflow 0.2.0, reflex-otel 0.2.1. |
| venvs | `NEW_VERSION=0.12.0a2 PREV_VERSION=0.11.0 CTRL_VERSIONS=0.12.0a1 ENT_SPEC='reflex-enterprise[mcp]==0.9.15' bootstrap_envs.sh $SB2 --enterprise` | resolved graphs in `bootstrap-resolved.txt`; prev is all 0.11-era finals |
| requirements | `importlib.metadata.requires('reflex')` in `$SB2/envs/new` | `reflex-base==0.12.0a2`; every `reflex-components-*` floored at its train a1 (`requires-reflex-a2.txt`) — PKG-05 / FINDING-016 resolution fixed (#8130) |
| stock pip | `pip install reflex==0.12.0a2` in a fresh seeded venv | whole train (core/radix 0.12.0a1, sonner 0.10.1a1, plotly 0.11.0a1, ...) (`pip-graphs.txt`) |
| pip -U from 0.11.0 | `pip install 'reflex[db]==0.11.0'` then `pip install -U 'reflex[db]==0.12.0a2'` | whole train; `httpx 0.29.0` stays installed from 0.11 (as in a1) |
| wheel sources | `check_wheel_sources.py --repo /home/user/reflex --base v0.12.0a1 --ref v0.12.0a2 --site-packages $SB2/envs/new/lib/python3.12/site-packages` | PASS: 8 changed source files identical; reflex-otel and reflex-workflow not installed (not reflex deps) |
| stubs | `audit_pyi.py --manifest-ref v0.12.0a2 reflex==0.12.0a2 reflex-base==0.12.0a2` | PASS (3 stubs in reflex, 0 in reflex-base, wheel == sdist) |
| smoke dev | `reflex init --template blank` in `$SB2/apps/smoke`, `reflex run --frontend-port 3050 --backend-port 8050`, `drive_app.py http://localhost:3050/` | clean (`smoke-dev.json`) |
| smoke prod | `reflex run --env prod --frontend-port 3051 --backend-port 3051`, `drive_app.py http://localhost:3051/` | clean (`smoke-prod.json`) |
| Python 3.11 / 3.14 | `pip install 'reflex[db]==0.12.0a2'` in seeded 3.11.18 and 3.14.6 venvs, `reflex init --template blank`, `reflex export --no-zip` | both rc 0, no warnings |
| Python 3.15 | `pyver_smoke.sh 315 3.15.0b4` (seeded venv, `pip install 'reflex[db]==0.12.0a2'`, `reflex init --template blank`, `reflex export --no-zip`) | rc 0 throughout, whole train resolved. 3.15.0b4 is the newest 3.15 this uv offers; reflex lists a 3.15 classifier. |
| free-threaded 3.14t | `pyver_smoke.sh 314t 3.14t`, then `apps/pv314t` (counter, background task, `asyncio.to_thread`) in prod: `REFLEX_SECRET_KEY=qa-... srv_start.sh envs/py314t apps/pv314t ... -- run --env prod --frontend-port 3052 --backend-port 3052`, `driver/bin/python -I drive_ft.py http://localhost:3052/` | Install and export rc 0. GIL stays disabled after importing reflex, granian, pydantic_core and sqlalchemy. Prod: 3 clicks give count 3, background task reaches 5, state survives reload, `to_thread` handler sets 42, page shows `gil=False`, no console errors or failed requests. Only extra log line is granian's own `[WARNING] free-threaded Python support is experimental!`. |
| dependency floors with CVE fixes (#8038, #8080) | `uv pip list` in `envs/new` and `envs/pip-stock`; `.web/package.json` of `apps/smoke` | python-engineio 4.15.2 (>= 4.13.2), python-socketio 5.19.0 (>= 5.16.2), react-router and `@react-router/*` 8.5.3. `envs/new` has redis 8.2.1b2 because the campaign builds it with `--prerelease=allow`; stock pip resolves redis 8.2.0. |
| CI at the a2 code | `gh api .../actions/runs?branch=main` | main 883414aaa (a2 code without the changelog commit): unit-tests, integration-tests (incl. reflex-docs browser tests) and docs tests green. Earlier reds on main are the known xy pin (fixed by #8162) and test-infra flakes (workflow postgres timing, macOS `reflex_release` maintenance.lock copy race). |
