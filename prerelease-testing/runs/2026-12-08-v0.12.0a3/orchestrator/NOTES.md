# Orchestrator checks (0.12.0a3)

`SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa`; apps under `$SB/apps/orch/`.

## FINDING-012 (#8167) — FIXED
`$SB/envs/<venv>/bin/python -I probe_static.py` (copied from `../2026-12-08-v0.12.0a2/findings_a2/probes/`), output `f012.txt`:
- ctrl a2: `BaseVarShadowsInheritedVarError has been deprecated in version 0.11.0. ...`
- a3: `BaseVarShadowsInheritedVarError has been deprecated in version 0.12.0. Nothing raises it: a substate may redeclare an inherited var. It will be completely removed in 1.0.`

## Downstream smoke on a3
- xy 0.0.10 (`orch-xy-a3`: `reflex==0.12.0a3 'xy[reflex]==0.0.10' 'pydantic<2.15' 'redis<8.2.1b1'`), app and driver from
  `../2026-12-08-v0.12.0a2/downstream_a2/{xyapp,drivers/drive_xy.py}`: dev (3052/8052) 8/8 PASS, prod single port (3053)
  8/8 PASS (`xy-a3-prod.json`): `@rxy.data` scatter and `@rxy.figure` render, re-render after the event, hover reaches
  state, navigation and reload keep state. Server logs clean. Console: WebGL ReadPixels perf notes and one 404 (no
  favicon in the app), same as a2.
- reflex-enterprise 0.9.15 AG Grid (`downstream_a2/entgrid`, `envs/new-ent`, `CI=true`, dev 3054/8054,
  `drive_entgrid.py http://localhost:3054 a3-dev`): both ModelWrapper and SSRM `/abstract-wrapper-data` return 200 with rows;
  both session cookies set; console only the AG Grid trial banner. FINDING-022 (plain HTTP from a LAN host) is in `sessions_a3`.

## CI
- The a3 runtime code equals main `e765af91a` (#8170) plus #8168 (docs and docker-example Caddyfiles only); the train tree
  differs from main `c9d55370b` only in changelogs, news fragments and versions/floors in pyproject files.
- main `e765af91a`: unit-tests and integration-tests **success**.
- main `c9d55370b` (= a3 source): unit-tests failed one test on ubuntu 3.11
  (`tests/units/utils/test_token_manager.py::test_redis_token_manager_enumerate_tokens`, `assert 3 == 2`, with
  "attached to a different loop" Redis errors; token_manager is untouched since a2, and #8170's patch is inactive on 3.11),
  integration-tests failed `reflex-docs-macos (3.11)` on the known prerender timeout. Earlier main runs on this train
  (2939f9914, 85a2f4e18) failed only on the known flakes (`reflex_workflow` runner timing on 3.14, docs-macos prerender).
  Failed jobs of both c9d55370b runs re-run 2026-12-08 ~20:00 UTC: unit-tests attempt 2 **success** (all legs);
  integration-tests attempt 2 failed `reflex-docs-macos (3.11)` again on the same prerender timeout. That job fails
  intermittently on main before and after the a3 fixes (b51e0a4a6, 85a2f4e18, 2939f9914, c9d55370b, 663fb7690; passes on
  883414aaa, 596d0a02b, e765af91a). The Linux docs browser tests (`reflex-docs (3.11/3.12)`), which drive the docs app in a
  browser, pass on every a3-code commit. Every other integration leg (app harness + Playwright, memory and Redis,
  3.11-3.15) passes on c9d55370b.
- main has one commit past the a3 source: 663fb7690 (#8176, filelock bump in uv.lock, dev dependency only).
- The train branch runs only the release workflows: `publish (reflex-base)` and `publish-last (reflex)` succeeded on
  `7d0d2a0b4`. A first materialize dispatch at 19:03 UTC failed with `continued-prerelease requires the newest version to
  be an alpha; newest for reflex-otel is '0.2.1'` (reflex-otel was selected); the 19:05 dispatch without it succeeded.

## What the final looks like (simulated in a throwaway clone)
`orchestrator/release_sim/wave.sh` in a `git clone` of the checkout at `7d0d2a0b4` (plan, materialize, commit, tag locally;
nothing pushed). `release-from-prerelease` cannot ship the train in one dispatch:
1. wave 1: reflex-base 0.12.0, components code 0.11.1, dataeditor 0.10.2, gridjs 0.10.1, lucide 1.1.3, markdown 0.10.1,
   moment 0.10.2, plotly 0.11.0, radix 0.12.0, react-player 0.10.1, recharts 0.10.1, sonner 0.10.1, reflex-docgen 0.10.1,
   reflex-release 0.2.3. Held back: reflex (needs component finals) and reflex-components-core (`reflex-base >= 0.12.0a1`
   has no final yet).
2. wave 2 (after reflex-base 0.12.0 is tagged): reflex-components-core 0.12.0, floor lifted to `reflex-base >= 0.12.0`.
3. wave 3 (after core 0.12.0 is tagged): reflex 0.12.0, every component floor lifted to its final
   (`release_sim/final-pins.diff`); the build pins `reflex-base==0.12.0`.
Each final changelog collapses the alpha sections into one `## v0.12.0` heading (no `a` headings remain).
