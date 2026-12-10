# bgstate cluster report — reflex 0.12.0a1 (baseline 0.11.0)

ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/bgstate/ (NOTES.md has every command)

## Summary
The background-task state model (#7313) behaves as documented in dev, prod + Redis (8 workers and GRANIAN_WORKERS=3)
and with state_explicit_event_handlers on: every write outside `async with self` (assign, +=, append, dict, dataclass
attr, alias +=, calling a handler method) raises a clear ImmutableStateError without mutating, get_state outside the lock is
read-only and becomes writable when self is entered, nested `async with` and awaiting a bg handler under the lock give
clear errors, 5 bg tasks + 20 clicks lose no update, and the #7713/#7769/#7907/#7964/#7381/#6841 fixes all reproduce as
fixed against 0.11.0. The #7583 stale-UI hunt (31 checkpoints over two pages, dev + prod) found no stale UI, and it
measured 20-40 % fewer component renders. EVT-04, STATE-05 and STATE-11..19 still behave as fixed. Findings: three
low-severity message-quality issues. A fresh bun install failed today because of the radix packages npm had just
published; this is an environment problem, not a reflex one.

## Tests
- pass — bg writes outside lock (9 kinds): ImmutableStateError, backend unchanged (0.11: alias += and items += mutated silently)
- pass — uncaught bg error: task dies, toast + traceback at user line (prod: generic toast)
- pass — get_state/rx.get_state in bg: read-only outside, writable via `async with self` / `async with other`; nested async with -> clear error
- pass — await fg handler from bg outside/inside lock; caught exception -> no toast (#7907; 0.11 showed toast)
- pass — bg override `await super().work()` via mixin and parent (#7964; 0.11 raised)
- pass — 5 bg tasks x20 + 20 clicks = 120 (dev, prod+Redis)
- pass — SharedState bg across 2 tabs; private-state bg writing linked SharedState (0.11 failed); ComponentState bg isolated
- pass — bg task outliving tab (navigate away / close): continues; docs page-close recipe still stops the loop
- pass — in-place ops fg/bg incl. alias and nested (#7713)
- pass — #7769 cancelled handler's change kept across dev hot reload (0.11 lost it); raise kept on both
- pass — #7381 MixinVarNameConflictError (clear message; documented fixes work); mixin no-default redeclare shares parent var
- pass — #7314 old import paths import
- pass — #7033 explicit handlers: clear EventHandlerValueError + docs anchor; whole app works in explicit mode
- pass — base #7315 dispatch_value: speculative value then backend overwrite (dev, prod)
- pass — #7583 /render 19/19 dev, prod 8w, prod 3w; /render2 12/12; 0.11 same
- pass — #7583 render counts: inc_b 101->74, inc_a 117->92, bump_row0 107->77, nested_append 101->60
- pass — #6841 linked SharedState deltas: 1868 B with router data (0.11) -> 159 B, none (0.12)
- pass — EVT-04: 6/6 tabs got all backend-initiated deltas (prod+Redis, 8 workers and 3 workers)
- pass — class_state suite: 54 probes, rc identical 0.12 vs 0.11
- anomaly — new mixin type warning triggers console.warn deprecation blaming the user's file
- anomaly — removed StateProxy import: bare ImportError naming reflex_base.state.proxy
- anomaly — ImmutableStateError for another state says "Use `async with self`"
- anomaly — "Attempting to send delta to disconnected client '<token>'" per delta (both versions)
- anomaly — class-level backend var comparisons now raise BackendVarFormatError (improvement)
- anomaly — environment: npm radix publish broke fresh bun installs (bun minimumReleaseAge workaround)

## Re-verified
- EVT-04: fixed — 6/6 deltas delivered, prod + Redis, default (8) and 3 workers
- STATE-05: fixed — BaseStateMeta contract holds, custom metaclass constructs, 119/120 rxe modules import (same on 0.11)
- STATE-11..18: fixed (moot) — class assignment/patching still raises the documented TypeError; field patching round-trips
- STATE-19: fixed — dev guard rejects `_x__y`, identical to 0.11

## Issues
1. LOW (new-feature) The mixin type-mismatch warning in `reflex_base/vars/base.py:5227` goes through the deprecated `console.warn`, so the user also gets a deprecation notice blaming their own class statement.
   Repro: `cd $SB && EXPECT_VENV=new $SB/envs/new/bin/python -I $DEST/probes/p_mixins2.py`. Evidence: `$DEST/logs/p_mixins2.new.txt`, line 1.
2. LOW (new-feature) Importing a removed proxy class gives `ImportError: cannot import name 'StateProxy' from 'reflex_base.state.proxy'`. The message has no hint at the replacement and names a module the user never imported.
   Repro: `cd $SB && EXPECT_VENV=new $SB/envs/new/bin/python -I $DEST/probes/p_imports.py`. Evidence: `$DEST/logs/p_imports.new.txt`.
3. LOW (new-feature) ImmutableStateError on a state obtained with get_state / rx.get_state tells the user to "Use `async with self`". For that object the fix is `async with <that state>`.
   Repro: drive_bg, step `get_state_flow`. Evidence: `$DEST/out/bg-dev-new.json`.

## Not covered
- #7776 SharedState lock leak on cancel: could not trigger a cancel while the locks were being taken.
- #7907 supersedes=True result return.
- bg tasks combined with session enforcement / API routes: sessions cluster.
- Render counts in prod builds: the hook needs a dev build.
- The 0.11 prod baseline for /render: dev baseline only.
