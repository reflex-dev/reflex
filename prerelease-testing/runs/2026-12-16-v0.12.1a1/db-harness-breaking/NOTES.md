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
