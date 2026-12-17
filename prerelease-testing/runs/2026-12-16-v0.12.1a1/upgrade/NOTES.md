# upgrade — reflex-examples 0.12.0 -> 0.12.1a1 in place + cold (macOS pass, 2026-12-16)

Agent: cluster `upgrade` (item 8). Ports 3420-3439 / 8420-8439 (dev FP=3420 BP=8420; prod single port 3421).

## Setup
- `SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa`, `W=$SB/apps/upgrade`.
- reflex-examples cloned at `$SB/downloads/reflex-examples` = **ebe19ff00dfee36f9d67a9a584840c6745950b05** (HEAD of main on 2026-12-16; same commit the fixtures pin).
- Staged with the curated fixtures: `cd $SB && EXAMPLES="form-designer data_visualisation basic_crud reflexle upload local-component nba github-stats twitter" bash prerelease-testing/fixtures/upgrade/bin/stage.sh`.
- macOS adaptations applied to the STAGED copy only (copied into `fixture-patches/` here):
  `up/bin/run_app.sh` (python `os.setsid()` instead of `setsid`), `up/bin/stop_app.sh` (`ps` instead of `/proc`),
  `bin/web_pkg.sh` (`ls -laT`; also snapshots `.web/bun.lock` and the `reflex.lock/` listing), `bin/env.sh` (node 22 first on PATH),
  `up/scripts/harness*.py`, `storage_probe.py`, `drive_examples_legacy.py` (bundled Chromium when `/opt/pw-browsers/chromium` is absent).
- Base venvs (user-like, no prerelease flag): `cd $SB && bash $W/up/bin/build_base_venvs.sh fd:form-designer dv:data_visualisation crud:basic_crud reflexle:reflexle upload:upload local-component:local-component nba:nba`
  -> every venv `reflex==0.12.0`, reflex-base/core/radix/markdown 0.12.0, sonner 0.10.1, dataeditor 0.10.2, plotly 0.11.0, hosting-cli 0.2.9,
  reflex-local-auth 0.5.0 (fd), reflex-global-hotkey 1.2.3 (reflexle), sqlalchemy 2.1.10 / sqlmodel 0.0.51 / pydantic 2.14.4 ([db] apps).
- Upgrade = `uv --no-config pip install --python <venv> --prerelease=allow -U 'reflex[...]==0.12.1a1'` (the `upgrade` helper in `up/bin/common.sh`).

## Results (filled in per app as runs complete)
