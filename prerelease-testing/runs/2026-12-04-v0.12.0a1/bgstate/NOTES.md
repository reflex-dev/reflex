# bgstate cluster — reflex 0.12.0a1 (baseline 0.11.0)

Scope: #7313 bg-task state model, #7381 mixin conflicts, #7713 in-place ops, #7964/#7907 awaiting handlers from bg,
#7769/#7776/#6841, #7033 state_explicit_event_handlers, base #7315 dispatch_value, #7314 moved modules, #7583 render
narrowing (stale-UI hunt); re-verify EVT-04, STATE-05, STATE-11..19.

Env: SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa ; venvs $SB/envs/new (0.12.0a1),
$SB/envs/prev (0.11.0), $SB/envs/driver (playwright). Ports FE 3300-3339 / BE 8300-8339, Redis 8339.
All python runs from cwd=$SB (never from a checkout). Every probe asserts the venv it runs in.

## Log (incremental)

### P1 Python probes (no server) — `probes/p_imports.py`, `probes/p_mixins.py`, `probes/p_mixins2.py`
Run: `cd $SB && EXPECT_VENV=new $SB/envs/new/bin/python -I <DEST>/probes/p_X.py` (and `EXPECT_VENV=prev $SB/envs/prev/bin/python ...`).
Logs: `logs/p_*.{new,prev}.txt`.
- #7314 old paths: `reflex.istate.proxy`, `.delta`, `.manager.token` import fine on 0.12 (they ARE `reflex_base.state.*`:
  `reflex.istate.proxy.__name__ == 'reflex_base.state.proxy'`). MutableProxy, ImmutableStateError, Delta, BaseStateToken importable. PASS.
- #7313 removed classes: `from reflex.istate.proxy import StateProxy` (also ReadOnlyStateProxy / ImmutableMutableProxy) ->
  plain `ImportError: cannot import name 'StateProxy' from 'reflex_base.state.proxy' (.../reflex_base/state/proxy.py)`.
  ANOMALY (low): no hint at the replacement, and the message names `reflex_base.state.proxy`, a module the user never
  imported. 0.11.0 imports all three.
- #7381 MixinVarNameConflictError: raised for two unrelated mixins declaring the same var — with defaults, with the SAME
  default+type, backend vars (`_secret`), ComponentState combos, different types. Message is clear and actionable
  (names var, state, both mixins and the 3 fixes) and the traceback points at the user's class line. Documented fixes work
  (combining state redeclares -> OK; diamond via a common mixin -> OK). Same-named computed vars on two mixins: no error
  (MRO wins) on both versions. 0.11.0 accepted all silently (first mixin wins).
- #7381 bugfix: parent `count: int = 7` + mixin `count: int` (no default) -> 0.12 child shares the parent var
  ((7,7) -> bump -> (8,8)); 0.11.0 had a separate shadow var ((7,0) -> (7,1)). PASS (fixed as documented).
  Mixin order `class C(MB_no_default, MA_default)`: 0.12 `['a']` (declared default), 0.11 `[]`. PASS.
- ISSUE candidate (low, new-feature): parent `count: int = 7` + mixin `count: str` prints the new type-mismatch warning
  through the deprecated `console.warn`, so the user ALSO gets
  `console.warn has been deprecated in version 0.9.9. use logger.warning(msg) ... (apps/bgstate/probes/p_mixins2.py:72)`
  — a deprecation notice blaming THEIR class statement for a call inside reflex
  (`reflex_base/vars/base.py:5227`, the only internal `console.warn` caller in the train).
