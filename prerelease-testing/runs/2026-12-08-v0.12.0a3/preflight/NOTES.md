# Preflight (orchestrator), 0.12.0a3 — 2026-12-08 19:47-20:05 UTC

`SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa`, checkout `/home/user/reflex` (tags fetched).

## Discovery — 21/21 published
`uv run --script .claude/skills/prerelease-test/scripts/check_release_versions.py --ref v0.12.0a3` (from the checkout):
reflex 0.12.0a3 and reflex-base 0.12.0a3 are new (tags `v0.12.0a3`, `reflex-base-v0.12.0a3` on the train tip `7d0d2a0b4`);
every other package as in a2 (core/radix 0.12.0a1, plotly 0.11.0a1, the rest patch a1s; hatch-reflex-pyi 0.10.0,
reflex-build-sdk 0.1.6, reflex-hosting-cli 0.2.6, reflex-otel 0.2.1, reflex-workflow 0.2.0, reflex-release 0.2.3a1).
Exit 0, "All packages are published and installable."

## Venvs (`bootstrap_envs.sh`, NEW_VERSION=0.12.0a3 PREV_VERSION=0.11.0 CTRL_VERSIONS=0.12.0a2, rxe 0.9.15)
- new: reflex/base 0.12.0a3 + the a1 component train; prev: 0.11.0 with its own-era siblings (core/radix 0.11.0,
  plotly 0.10.0, build-sdk 0.1.1, hosting-cli 0.2.2); ctrl-0.12.0a2: a2 + the a1 component train; new-ent / prev-ent:
  + reflex-enterprise 0.9.15.

## Smoke — clean
Blank template, `reflex run` dev (3050/8050) and `--env prod` single port (3051) in Chromium with `drive_app.py`
(`expect_text: Welcome to Reflex`): clean, no console output, no failed request (`smoke-dev.json`, `smoke-prod.json`).
Prod `POST /_reflex/session` with `Origin: http://localhost:3051` returns 200 and both cookies.

## Wheel contents vs tag — PASS
`check_wheel_sources.py --base v0.12.0a2 --ref v0.12.0a3`: the 3 changed Python source files are identical in `envs/new`.
The one changed frontend file (`packages/reflex-frontend/src/utils/state.js`) ships as
`reflex_base/.templates/web/utils/state.js` and is byte-identical to the tag (`cmp`).

## Metadata and resolution
- reflex 0.12.0a3 `Requires-Dist`: `reflex-base==0.12.0a3` (exact), every `reflex-components-*` floored at its train a1,
  `reflex-hosting-cli>=0.2.3`.
- Stock pip (no `--pre`): `pip install reflex==0.12.0a3` resolves the whole a3/a1 train (`pip-stock.txt`); `pip install
  reflex==0.11.0` then `pip install -U reflex==0.12.0a3` resolves the same graph, `pip check` clean (`pip-upgrade.txt`).

## .pyi audit — PASS
`check_release_versions.py --ref v0.12.0a3 --specs > specs.txt && xargs audit_pyi.py --manifest-ref v0.12.0a3 < specs.txt`:
122 stubs ship in both wheel and sdist across the 21 packages, counts match `pyi_hashes.json`, no foreign stubs.
(reflex 3, components-core 36, radix 65, ...; reflex-base 0.) Core is not re-released, so a1 FINDING-019 is unchanged.
