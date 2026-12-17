# db-harness-breaking — reflex 0.12.1a1 vs 0.12.0

SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/db-harness-breaking ; scripts copied to `scripts/` here. Ports 3380-3399 / 8380-8399.

## 1. #7704 breaking surface (path_ops.ln) + public API diff

### API diff (`scripts/api_surface.py`)
Rerun: `cd $W; for e in new prev; do EXPECT_VENV=$e $SB/envs/$e/bin/python -I scripts/api_surface.py api_$e.json; done`
then diff (inline snippet in transcript; `api_diff.txt` here). 351 modules each, 0 import errors, no module added/removed.
Names removed from module `dir()` new vs prev:
- `reflex.utils.path_ops.ln` — the documented removal.
- `reflex.compiler.compiler.code_uses_state_contexts` — was only a re-import from `reflex.state` (still exported there). Not a break.
- `reflex.utils.processes.interrupt_main` — was `from _thread import interrupt_main`. Not a break.
- `reflex_base.event.processor.base_state_processor.warnings`, `reflex_components_core.core.upload.ImportVar` — stdlib/internal imports.
=> PASS: no undocumented public removals.

### Caller of ln (`scripts/ln_probe.py`)
- new: `path_ops.ln(...)` -> `AttributeError: module 'reflex.utils.path_ops' has no attribute 'ln'`; `from reflex.utils.path_ops import ln` -> ImportError. No hint pointing to `Path.symlink_to()` (no module `__getattr__` shim).
- prev: `ln(src, dst)` on a fresh src file raises `FileExistsError` — the 0.12.0 implementation was inverted (`src.symlink_to(dest)` makes *src* the link), so `ln` never worked for its documented purpose. Real-world impact of the removal is therefore ~nil.

### Downstream grep
Published wheels downloaded to `$SB/downloads/dhb/<pkg>` (pip download --no-deps): reflex-enterprise 0.10.0, local-auth 0.5.0,
global-hotkey 1.2.3, chakra 0.8.2.post1, ag-grid 0.0.11, clerk 1.0.3, hosting-cli 0.2.9, workflow 0.2.1, feedback 0.1.0, otel 0.2.2a1,
build-sdk 0.1.8, pyplot, azure-auth, google-auth, image-zoom, calendar, monaco, color-picker, motion, type-animation,
magic-link-auth, simpleicons, webcam, mui-datagrid, audio-capture, text-loop, chat (mantine/supabase/dnd not on PyPI).
`grep -rn "path_ops" --include='*.py'` over all: zero hits. Nobody imports path_ops at all.
`gh search code "path_ops.ln"`: only reflex's own news fragment and AmmarBasha2011/apl-reflex (an Arabic-alias name table
mapping strings to `reflex.utils.path_ops.ln` among every other path_ops function; a mechanical dump, not a user).
=> PASS (context): breaking-in-a-patch is policy-level only; no observed downstream caller.

## 2. #8268 context-taking column default (`scripts/db8268.sh`, app template `tmpl/dbapp`)
Rerun: `scripts/db8268.sh new $W/run8268_new` and `... prev $W/run8268_prev` (logs `logs/db8268_*.log`).
Sequence: db init → migrate (Item(name)) → insert row → add `slug` with `sa_column_kwargs={"default": f(context)}`.
- new, NOT NULL: exit 1, `Cannot add the NOT NULL column 'item.slug' with a default that raised when evaluated for the migration (AttributeError: 'NoneType' object has no attribute 'get_current_parameters'): the migration has no value for rows that a database already holds. Set server_default=... or make the column nullable.` No revision written. PASS.
- new, nullable: warning `The column 'item.slug' is added without a server default, since its default raised ...: existing rows will hold NULL.`; revision written, migrate OK, rows hold NULL. PASS.
- prev: `Alembic failed with AttributeError: 'NoneType' object has no attribute 'get_current_parameters'` + ~60-line traceback (baseline confirms the fix).
- **Existing app, env.py written by 0.12.0 `reflex db init`** (`scripts/db_oldenv.sh`, `logs/db_oldenv.log`): new reflex leaves env.py untouched (it carries the template marker, so it is "template", not "legacy") and makemigrations still fails with the bare `Alembic failed with AttributeError ...` + full traceback, no hint that the env.py template is outdated / how to pick up the fix. This matches the changelog caveat ("move that file aside, run reflex db init and copy back your changes") but the user at the terminal gets no pointer. ANOMALY (low, not a regression).

## 3. #7891 hand-edited env.py with relative script_location (`scripts/db7891.sh`, `logs/db7891_*.log`)
Matrix: script_location ∈ {`%(here)s/alembic`, `alembic`, `./alembic`} × env.py failure {RuntimeError, SyntaxError} × cwd {/private/tmp/..., /tmp/... symlink} × {makemigrations, migrate}.
- new: all 24 cells → exit 1, one-line `Alembic failed with <Err>: ...` + `alembic/env.py is not the Reflex template: move it aside and run reflex db init to write the current template.`, 0 tracebacks. PASS.
- prev: `%(here)s` cells same as new; relative `alembic` / `./alembic` cells print the full traceback (37–49 lines) and no hint. Fixed.

## 4. #7874 metadata merge (`scripts/meta7874.py`, `logs/meta7874.log`)
Rerun: `cd $W; EXPECT_VENV=new $SB/envs/new/bin/python -I scripts/meta7874.py <scenario> $W/meta_new` (scenarios listed in the script).
| scenario | new | prev |
|---|---|---|
| single rx.Model | item | item |
| rx.Model + DeclarativeBase, distinct tables | item, thing | same |
| rx.Model `item` + DeclarativeBase `item` | InvalidRequestError "Table 'item' is defined by both pkg.b.Base and reflex.model.Model." | silently one table (which one wins is set-order dependent) |
| two DeclarativeBases distinct | a, b | same |
| two DeclarativeBases same table | InvalidRequestError naming both | silently one |
| same table name, different schema | dup, s1.dup | same |
| models in several modules + plain sqlmodel.SQLModel + `__tablename__` override | custom_tbl, item, other | same |
| single- & joined-table inheritance (SA) + rx.Model | emp, eng, item | same |
| two bases sharing one MetaData | a, b, item | same |
| same models file imported via two module paths (`pkg.models` and `models`) | InvalidRequestError "Table 'a' is defined by both models.Base and pkg.models.Base." | a, item (silently de-duplicated) |
| importlib.reload of the SA models module (registered or detected Base) | a(+extra), item | same |
| reload where a *registered* Base was renamed (stale Base still in ModelRegistry.models) | InvalidRequestError "defined by both pkg.a.Base and pkg.a.NewBase" | OK |
| reload of an rx.Model module | "Table 'item' is already defined" | same (pre-existing) |
Valid shapes: no false positives. Two behavior changes vs prev, both arguably correct and clearly worded: double import via two module paths, and a stale explicitly-registered base after an in-process reload (reflex itself only reloads in-process via get_app(reload=True), which no CLI path calls in 0.12.1a1 — dev reload restarts the worker).
