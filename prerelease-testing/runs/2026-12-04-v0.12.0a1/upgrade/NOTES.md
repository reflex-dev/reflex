# upgrade cluster — reflex 0.11.0 -> 0.12.0a1 (2026-12-04)

Agent notes, written incrementally. Ports 3460-3519 / 8460-8519.
`SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`, work dir `W=$SB/apps/upgrade`
(staged with `prerelease-testing/fixtures/upgrade/bin/stage.sh`; reflex-examples @ ebe19ff).

Local changes to the staged fixture scripts (scratch only): `up/bin/common.sh` `upgrade()` and `up/bin/build_base_venvs.sh`
take `UPG_TOOL=pip` -> base venv built with `uv venv --seed` + `pip install -r requirements.txt reflex==0.11.0` (no `--pre`),
in-place upgrade with `python -m pip install -U ...` (pip's default only-if-needed strategy = what a pip user gets).
Default (uv) path = `uv pip install --prerelease=allow -U ...` (fixture default).
Copies of the modified scripts: `upgrade/scripts/`.

## Status log
- 22:57 start; staged fixtures (note: a first stage call landed in `/apps/upgrade` because of an `export SB=.. W=$SB/..`
  expansion slip; moved to `$W`, an empty `/apps` dir remains).
- 23:05 master sequence started: `$W/master/run_examples.sh` (fd pip, nba pip, upload uv, lorem-stream uv), log `$W/master/run_examples.log`.

## #7958 makemigrations with Enum / JSON defaults (no server)
Probe: `q/mig` (v1 = `Item(name)`, v2 adds `status: Status = Status.B` (Enum), JSON list `default=[]`, JSON dict
`default={"k": 1}`), scripts `q/mig_run.sh <venv>` and `q/mig_upgrade.sh <base-venv> <up-venv>` (one existing row inserted
between v1 and v2).
- fresh 0.12.0a1 (`mig_upgrade.sh new new`): makemigrations v2 rc 0, Enum -> `server_default=sa.text("'B'")`, two
  `Warning: The column 'item.tags' is added without a server default ...` lines, migrate rc 0, old row `(1,'old','B',None,None)`. PASS.
- 0.11.0 (`prev prev`): rc 1, `Alembic failed with CompileError: No literal value renderer ... <Status.B: 'b'>` (the bug #7958 fixes).
- **upgraded app (`prev new`: `reflex db init` + v1 on 0.11.0, then v2 on 0.12.0a1): still rc 1 with the same CompileError
  + 100-line traceback.** The fix lives in the `alembic/env.py` template (`reflex/.templates/alembic/env.py`, rewriter
  `add_column_with_server_default`), which `reflex db init` copies once into the app. An app initialized before 0.12 keeps
  its old `env.py` (sha unchanged after the upgrade) and never gets the fix; nothing tells the user to refresh `env.py`.
  -> ISSUE (regression: no; the fix does not reach upgraded apps).
