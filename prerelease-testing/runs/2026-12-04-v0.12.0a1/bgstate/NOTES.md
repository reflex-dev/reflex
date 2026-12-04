# bgstate cluster — reflex 0.12.0a1 (baseline 0.11.0)

Scope: #7313 bg-task state model, #7381 mixin conflicts, #7713 in-place ops, #7964/#7907 awaiting handlers from bg,
#7769/#7776/#6841, #7033 state_explicit_event_handlers, base #7315 dispatch_value, #7314 moved modules, #7583 render
narrowing (stale-UI hunt); re-verify EVT-04, STATE-05, STATE-11..19.

Env: SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa ; venvs $SB/envs/new (0.12.0a1),
$SB/envs/prev (0.11.0), $SB/envs/driver (playwright). Ports FE 3300-3339 / BE 8300-8339, Redis 8339.
All python runs from cwd=$SB (never from a checkout). Every probe asserts the venv it runs in.
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/bgstate (app source `src/bgapp`, `drivers/`, `probes/`, `out/` JSON results, `logs/`, `shots/`, `class_state/`).
Every server below was started with `XDG_CONFIG_HOME=$SB/apps/bgstate/xdg` whose `.bunfig.toml` is `drivers/bunfig.minimumReleaseAge.toml` (see Environment note).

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

### Environment note (not a reflex finding)
At 21:48Z today radix published new versions (`@radix-ui/react-label@2.1.18`, `react-use-is-hydrated@0.1.4`, ...);
registry.npmjs.org served inconsistent metadata/tarballs (404), so a FRESH `reflex run` failed in bun install
("No version matching 0.1.4 found ... (but package exists)") on both versions. Workaround used for every server:
`XDG_CONFIG_HOME=$SB/apps/bgstate/xdg` holding `.bunfig.toml` = `[install] minimumReleaseAge = 7200` (bun 1.4.4 then
skips <2h-old versions). Other agents doing a fresh `reflex init/run` today will hit the same thing.

### P2 app `src/bgapp` (dev, disk manager) — driver `drivers/drive_bg.py`
App: `src/bgapp/bgapp/bgapp.py` ("/" bg/in-place/raise/mixins/shared/ComponentState; "/render" stale-UI page).
Run (each version in its own copy of the app dir, ports 3300/8300):
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
cp -r <DEST>/src/bgapp $SB/apps/bgstate/run/bgapp-new
cd $SB && XDG_CONFIG_HOME=$SB/apps/bgstate/xdg REFLEX_SECRET_KEY=qa-0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef EXPECT_VENV=new \
  $SB/bin/srv_start.sh $SB/envs/new $SB/apps/bgstate/run/bgapp-new $SB/apps/bgstate/logs/dev-new.log http://localhost:3300/ -- run --frontend-port 3300 --backend-port 8300 --loglevel debug
cd $SB && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python <DEST>/drivers/drive_bg.py http://localhost:3300 $SB/apps/bgstate/out/bg-dev-new.json $SB/apps/bgstate/shots/dev-new
```
(same with `prev`). Results `out/bg-dev-{new,prev}.json`.

| check | 0.12.0a1 | 0.11.0 |
|---|---|---|
| progress loop `async with self: progress += 1` x5 | UI 0,1,2,3,4,5 incremental | same |
| writes outside lock (assign, +=, append, dict set/update, dataclass attr, `items += [..]`, alias `+=`, `self.fg_inc()`) | every one raises `ImmutableStateError: BgState is read-only outside of the event that holds its lock. Use \`async with self\` to modify state.`; backend unchanged (`items=[]`) | message "Background task StateProxy is immutable outside of a context manager"; **alias `+=` silently mutated, and `self.items += [...]` raised AFTER mutating** (backend items=['y','z'] while UI showed []) — fixed by #7713 |
| `await self.get_state(Other)` outside lock | allowed, read-only; write raises ImmutableStateError naming `Other` | raised ImmutableStateError (task died) |
| uncaught write / append outside lock | task dies; red toast "An error occurred. ImmutableStateError: BgState is read-only ... See logs for details."; traceback with user line in server log | same (old message) |
| get_state before block, write inside `async with self` | ok (10) — as documented | n/a (died earlier) |
| get_state inside + write | ok, same object | n/a |
| `async with other` (no self) | ok | n/a |
| `rx.get_state(token, Other)` in bg | returns `Other`; write outside raises (message says "Use `async with self`" — slightly off, it should be `async with <that state>`); `async with s` works | n/a |
| nested `async with self` | `ImmutableStateError: The state is already mutable. Do not nest \`async with self\` blocks.` | n/a |
| await fg handler outside / inside lock | both ok; caught `ValueError` from `await BgState.fg_raise()` -> **no toast** (#7907) | ok, but **error toast "ValueError: fg boom" shown although the task caught it** |
| await bg handler inside lock | `EventHandlerTypeError ... yield it instead` (clear) | same |
| yield rx.toast / yield handler from bg | toast shown, counter +1 | same |
| 5 bg tasks x20 + 20 user clicks | 120/120, no lost update | 120 |
| bg override + `await super().work()` (mixin and parent) | mix=11, p=11, no error (#7964) | super() raised ImmutableStateError (10) |
| ComponentState bg (two instances) | 3 / 0 (isolated) | same |
| SharedState bg across 2 tabs linked to one token | both tabs +3 / +3 | same |
| long bg task, tab navigates away mid-task and returns | task continued, 24 | same |

Server log anomaly (both versions): one `Warning: Attempting to send delta to disconnected client '<client token>'`
per delta while the tab is away (~21 lines per drive_bg run; same count on 0.11.0) — noisy and it prints the client token into logs.
On 0.12 the logged id is `<token>.<suffix>`.

### P3 in-place operators (#7713) — same driver, `ip_*` buttons
0.12: n=15, tags ["b","z"], alias `items += ["b"]` and `alias += ["alias"]` reach the UI (["a","b","alias"]), nested
`self.nested["l"] += [2]` ok, `bits ^= 3` 6, `text *= 3` xxx; bg: alias `+=` and `self.bg_items += [...]` inside lock
reach UI; outside lock raises ImmutableStateError and does NOT mutate. 0.11: alias changes never reached UI (["a"]);
bg outside `+=` raised but the item "outside" was still appended. PASS (fixed).

### P4 #7769 disk manager keeps changes of raising / cancelled handlers — `drivers/drive_raise_restart2.py`
Note: `reflex run` deletes `.states` at startup on both versions (`reset_disk_state_manager`), so a full restart always
starts fresh (by design). The meaningful test is a dev backend hot reload (`drivers/touch_reload.sh` appends a comment
to the app module): `APP=<app dir> ... drive_raise_restart2.py http://localhost:3300 <out.json> <DEST>/drivers/touch_reload.sh`
- 0.12: raise x2 -> r=2 kept after reload; `change_then_slow` (r += 100 then sleep 30, cancelled by the reload) -> r=102
  kept. 0.11: raise kept (2), the cancelled handler's +100 LOST (r=2). PASS (fixed).
- Handler is NOT cancelled when the tab disconnects (both versions): it finishes after 30 s; a returning tab shows the
  initial values until its hydrate gets the lock (~27 s). Benign/expected.

### P5 #7583 stale-UI hunt — `/render` + `drivers/drive_render.py`
19 checkpoints; after every mutation every read-out (plain var, f-string, `.to_string()`, computed, computed-of-computed,
computed over list of dicts, `rx.cond`, `rx.match`, `rx.foreach` over list[dict] with nested in-place mutation, `@rx.memo`
with a var prop and with a list prop, dict/dataclass `.to_string()`, substate computed over a parent var, async computed var
in ANOTHER state via `get_state(RState)`, `rx._x.client_state`, bg task mutating 3 fields + a substate, 10 rapid mixed
clicks, reload) is compared with a Python model.
`cd $SB && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python <DEST>/drivers/drive_render.py http://localhost:3300 <out.json> <shotdir>`
- 0.12 dev: 19/19; prod+Redis 8 workers: 19/19; prod+Redis GRANIAN_WORKERS=3: 19/19. 0.11 dev: 19/19. No stale UI.
- base #7315 `dispatch_value`: `[RState.a.dispatch_value(100), RState.set_a_to(5)]` shows 100 at once, 5 ~12 ms later;
  `[loading.dispatch_value(True), slow_work]` shows LOADING at once, idle after 1.0 s (dev + prod). 0.11: n/a.
- Render COUNTS not measured (no profiler hook in a prod build); behavior only.

### P6 prod + Redis (EVT-04 and the bg driver)
Redis: `setsid redis-server --port 8339 --save '' --appendonly no &`. Server:
`cd $SB && [GRANIAN_WORKERS=3] XDG_CONFIG_HOME=$SB/apps/bgstate/xdg REFLEX_REDIS_URL=redis://localhost:8339 REFLEX_API_URL=http://localhost:3301 REFLEX_SECRET_KEY=qa-0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new <app copy> <log> http://localhost:3301/ -- run --env prod --frontend-port 3301 --backend-port 3301`
- EVT-04 `drivers/drive_evt04.py http://localhost:3301 6 <out.json>`: 6 browser contexts each start a bg progress loop +
  5 concurrent bg counters: default workers (8 spawned on 4 CPUs): 6/6 tabs got every delta (progress 5, counter 100)
  in 1.1 s; GRANIAN_WORKERS=3: 6/6. **EVT-04 still fixed.**
- drive_bg on prod+Redis (8 workers): identical to dev except error toasts read "An error occurred. Contact the website
  administrator." (prod hides the message, expected). Concurrency 120/120, SharedState across tabs, mixins, long task OK.
- Only console noise: one 404 (favicon) per page.

### P7 #7033 state_explicit_event_handlers — `probes/explicit/{rxconfig.py,p_explicit.py}` (cwd = that dir)
0.12: undecorated methods (sync, async, mixin) stay plain functions; `event_handlers` = only `@rx.event` ones + setvar;
wiring one to `on_click` / `on_load` raises `EventHandlerValueError: S.plain_inc is wired to on_click but is not an event
handler. Decorate it with @rx.event ... See https://reflex.dev/docs/events/events-overview/#explicit-event-handlers`
(anchor exists in docs/events/events_overview.md). Mixin method named by its mixin (`Mix.mix_plain`). PASS.
Minor: `on_click=lambda: S.plain_inc()` gives a bare `TypeError: S.plain_inc() missing 1 required positional argument: 'self'`.
0.11 accepts the config key silently (no effect: every method is a handler).

### P8 re-verify STATE-05, STATE-11..19 (fixture `prerelease-testing/fixtures/class_state`, copied to `$SB/apps/bgstate/class_state/src`)
Venvs built PyPI-only: `bgstate-csnew` (reflex[db,testing]==0.12.0a1 + pydantic<2.15, pytest, numpy, pandas, playwright 1.63.0,
`--prerelease=allow --only-binary :all:`), `bgstate-csprev` (0.11.0, no prerelease flag).
Run: `cd $SB && SB=$SB NEW=bgstate-csnew PREV=bgstate-csprev W=$SB/apps/bgstate/class_state REDIS_PORT=8339 bash $SB/apps/bgstate/class_state/src/bin/run_python_suite.sh bgstate-csnew` (and csprev).
- rc.txt identical for all 54 probes on 0.12.0a1 and 0.11.0 (`class_state/evidence/rc.{new,prev}.txt`).
- STATE-11..18 (class assignment / patching): every `State.x = ...`, `mock.patch.object`, monkeypatch still raises the
  documented TypeError naming the declaring state (adv7495, pt_moot 25 passed, pt_converted, n039 204 passed). Only line
  numbers differ. STATE-19 guard7495 dev/prod identical. => still moot/fixed.
- STATE-05 (`probes/probe_state05_meta.py`, run with new-ent/prev-ent, CI=true): `type(rx.State) is BaseStateMeta`; a
  BaseStateMeta-derived metaclass on a State subclass constructs; 119/120 rxe modules import (the 1 failure is
  `reflex_enterprise.testing.plugin` needing pytest) — identical on both. Fixed.
- Behavior change seen in derive_a: class-level `S._backend == 'x'` / `bool(S._backend_field)` now raise
  `BackendVarFormatError` (0.11 returned False/True silently); `rx.text(S._u_str)` gives BackendVarFormatError instead of
  ChildrenTypeError. Improvement, not in the changelog lines of this cluster.
- docs probe: the upgrade guide's class-assignment sample imports `httpx`, absent from 0.12 installs (#7970 httpx2) —
  upgrade cluster's territory.

### P9 #7583 more read patterns — `/render2` + `drivers/drive_render2.py BASE OUT_JSON`
Inherited parent var read through the child class (`R2Child.x`), dataclass attribute (`R2.obj.n`), list index + dict key
(`R2.lst[0]["n"]`), `.length()`, `R2.x + R2.y`, computed over a BACKEND var (`_secret`), `@rx.var(deps=["x"], auto_deps=False)`,
`@rx.var(cache=False)`, `rx.cond(lst.length() > 2)`, `rx.foreach` with index, a var in `custom_attrs` (data-x), `@rx.memo` fed
by a substate computed var. 12/12 checkpoints on 0.12 dev and 0.11 dev (explicit-deps var stays stale on `inc_y` on both,
as designed). No stale UI.

### P10 #7583 re-render counts — `drivers/drive_rcount.py BASE OUT_JSON` (dev builds; minimal DevTools hook counts
component fibers re-created per commit). Component renders for ONE click on `/render`:
| action | 0.11.0 | 0.12.0a1 |
|---|---|---|
| inc_b (field read by 6 components) | 101 | 74 |
| inc_a | 117 | 92 |
| bump_row0 (list[dict] nested) | 107 | 77 |
| nested_append (dict[list]) | 101 | 60 |
| inc_e (other state) / inc_d (substate) | 65 / 65 | 65 / 65 |
| cs_set (client_state) | 77 | 77 |
-> 20-40 % fewer component renders for fields of the page's main state; other-state/substate/client_state unchanged
(already isolated). Matches the #7583 claim; values stayed correct (P5/P9).

### P11 #7033 explicit mode with a real app
The whole bgapp (mixins, ComponentState, SharedState, bg tasks) run with `REFLEX_STATE_EXPLICIT_EVENT_HANDLERS=true`
(server log shows `state_explicit_event_handlers=True`): drive_bg results identical to the default mode
(`out/bg-dev-new-explicit.json`; only set-ordering of `ip-tags` differs). PASS.

### P12 #6841 SharedState router data — `drivers/drive_shared_ws.py BASE OUT_JSON` (2 contexts join one room, capture
received websocket frames)
0.11: every delta for a linked SharedState carried the full `rx_router_*` block (url, session incl. client_token/session_id,
headers): 1868 bytes per delta frame. 0.12: deltas carry only the changed shared var (159-203 bytes), no router data.
Each tab only ever saw its own token on 0.11 (no cross-client leak). Fixed as documented.

### P13 `/extra` — `drivers/drive_extra.py BASE OUT_JSON` (+ server log lines `QA doc_loop`)
- `yield` inside `async with self` then more writes: ok on both (n=2).
- exception raised inside `async with self` after `n += 7` and caught outside: change kept and sent (n=9), both versions.
- private-state bg task: `room = await self.get_state(Room)` outside the lock, `async with self: room.shared_n += 100`
  -> both linked tabs show 100 on 0.12; on 0.11 the `get_state` outside the lock raised and nothing happened.
- docs recipe "Terminating Background Tasks on Page Close" (`client_token not in app.event_namespace.token_to_sid`) still
  works with the new `<hex>.<hex>` client tokens: loop stopped after 5 iterations when the tab's context closed (both).

## Summary of issues / anomalies (details above)
1. LOW, new-feature — reflex's own new mixin type-mismatch warning (`reflex_base/vars/base.py:5227`) goes through the
   deprecated `console.warn`, so users also get "console.warn has been deprecated in version 0.9.9 ... (<their file>:<class line>)".
   Repro: `cd $SB && EXPECT_VENV=new $SB/envs/new/bin/python -I <DEST>/probes/p_mixins2.py` (log `logs/p_mixins2.new.txt`, line 1).
2. LOW, new-feature — `from reflex.istate.proxy import StateProxy` (and `ReadOnlyStateProxy`, `ImmutableMutableProxy`) on 0.12
   gives a plain `ImportError: cannot import name 'StateProxy' from 'reflex_base.state.proxy'` — no pointer to the
   replacement and it names a module the user did not import. Repro: `probes/p_imports.py` (`logs/p_imports.new.txt`).
3. LOW, new-feature — ImmutableStateError for a state obtained via `rx.get_state(token, Other)` / `self.get_state(Other)`
   says "Other is read-only ... Use `async with self` to modify state." — the fix for that object is `async with other`
   (or entering self). Repro: drive_bg step get_state_flow (`out/bg-dev-new.json`).
4. Anomaly, both versions — `Warning: Attempting to send delta to disconnected client '<client token>'` once per delta
   while a tab is away (21 lines for one 24-step bg task), printing the client token into the log.
5. Environment (not reflex): fresh bun installs failed today because of just-published radix packages; worked around with
   bun `minimumReleaseAge` (see top).

## VERIFICATION (independent)

Verifier working dir: `$SB/apps/verify_bgstate` (own app copies, own `.web`, own ports FE 3940-3942 / BE 8940-8942,
Redis 8959). Evidence copied to `bgstate/verify/`. Every server and Redis was stopped by process group / PID; `.web` deleted.

### ISSUE 0 (summary item 1): mixin type-mismatch warning goes through deprecated `console.warn` — CONFIRMED (low, new-feature)
```
V=$SB/apps/verify_bgstate; mkdir -p $V/probes $V/logs; cp <DEST>/probes/p_mixins2.py <DEST>/probes/p_imports.py $V/probes/
cd $SB && for v in new prev; do REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=$v $SB/envs/$v/bin/python -I $V/probes/p_mixins2.py > $V/logs/p_mixins2.$v.txt 2>&1; done
```
- 0.12.0a1 line 1: `console.warn has been deprecated in version 0.9.9. use logger.warning(msg) on logging.getLogger(__name__) instead. It will be completely removed in 1.0. (apps/verify_bgstate/probes/p_mixins2.py:72)` — line 72 is the user's `class Ch2(MS2, Par2):`. Then the real warning. (`verify/p_mixins2.new.txt`)
- 0.11.0: no warning at all (the type check is new in #7381, 4c74006d6); child.count was a separate shadow var. (`verify/p_mixins2.prev.txt`)
- Root cause: `packages/reflex-base/src/reflex_base/vars/base.py:5227` (`_warn_restated_type`) calls `console.warn`, whose
  body calls `_shim_deprecation("warn", ...)` (`reflex_base/utils/console.py:280`, deprecated since #6867 / v0.10.0). The module
  already has `logger` (used at base.py:3260, 4962). It is the only Python `console.warn` caller in reflex/reflex_base/
  components-core/radix. Not an env quirk; not documented. Fix: `logger.warning(...)`.

### ISSUE 1 (summary item 2): removed StateProxy/ReadOnlyStateProxy/ImmutableMutableProxy give a bare ImportError — REFUTED as a defect (documented removal); optional DX polish
```
cd $SB && for v in new prev; do REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=$v $SB/envs/$v/bin/python -I $V/probes/p_imports.py > $V/logs/p_imports.$v.txt 2>&1; done
cd $SB && $SB/envs/new/bin/python -I -c 'from reflex.istate.proxy import StateProxy'
```
- Reproduces exactly: `ImportError: cannot import name 'StateProxy' from 'reflex_base.state.proxy' (...)`; the plain
  interpreter adds Python 3.12's own `Did you mean: 'MutableProxy'?` (misleading, but that is CPython's suggestion). 0.11.0 imports all three.
- But the removal is the documented breaking change: root CHANGELOG.md at v0.12.0a1, line 5 (#7313): "`StateProxy`,
  `ReadOnlyStateProxy` and `ImmutableMutableProxy` are removed from `reflex.istate.proxy`, and `rx.get_state` returns the
  state". There is no replacement class to point to (the state itself is the replacement). The module name
  `reflex_base.state.proxy` appears because `reflex/istate/proxy.py` aliases itself in `sys.modules` (#7314), which is how
  every name lookup on that path reports. No train package (reflex, reflex_base, components, reflex-enterprise 0.9.14)
  imports the removed names. A module `__getattr__` in `reflex_base/state/proxy.py` naming the changelog would be polish,
  not a fix-before-release item.

### ISSUE 2 (summary item 3): ImmutableStateError hint "Use `async with self`" for get_state results — NARROWED
Repro (reporter's step + a verifier handler `verify_hint` that FOLLOWS the hint; `verify/verify_patch.py` adds it to a copy of `src/bgapp`):
```
mkdir -p $V/run && cp -r <DEST>/src/bgapp $V/run/bgapp-new && python3 -I <DEST>/verify/verify_patch.py $V/run/bgapp-new/bgapp/bgapp.py
mkdir -p $V/xdg && cp $SB/apps/bgstate/xdg/.bunfig.toml $V/xdg/
# dev (disk manager)
cd $SB && XDG_CONFIG_HOME=$V/xdg REFLEX_SECRET_KEY=qa-0123...cdef EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $V/run/bgapp-new $V/logs/dev-new.log http://localhost:3940/ -- run --frontend-port 3940 --backend-port 8940 --loglevel debug
cd $SB && NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python -I <DEST>/verify/verify_drive.py http://localhost:3940 $V/out/verify-dev-new.json
# prod + Redis (8 workers)
setsid redis-server --port 8959 --save '' --appendonly no &
cd $SB && XDG_CONFIG_HOME=$V/xdg REFLEX_REDIS_URL=redis://localhost:8959 REFLEX_API_URL=http://localhost:3941 REFLEX_SECRET_KEY=qa-0123...cdef EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $V/run/bgapp-new $V/logs/prod-redis-new.log http://localhost:3941/ -- run --env prod --frontend-port 3941 --backend-port 3941
cd $SB && NO_PROXY=... $SB/envs/driver/bin/python -I <DEST>/verify/verify_drive.py http://localhost:3941 $V/out/verify-prod-redis-new.json
# 0.11.0 baseline: same app copy (`verify/bgapp.verify-prev.py`, self.get_state wrapped in try), EXPECT_VENV=prev, ports 3942/8942
```
| case (bg task) | 0.12 dev (disk) | 0.12 prod+Redis | 0.11.0 dev |
|---|---|---|---|
| reporter's get_state_flow: `rx.get_state(own token, Other)` write outside | ImmutableStateError "Other is read-only ... Use `async with self`" (reproduced) | same | n/a (ReadOnlyStateProxy) |
| `rx.get_state(own) is self.get_state(Other)` | True | **False** | False (ReadOnlyStateProxy) |
| follow the hint: `async with self:` then write the rx.get_state result | **ok** | **ImmutableStateError, same text "Use `async with self`" while inside `async with self`** | NotImplementedError "This is a read-only state proxy." |
| `async with s:` (rx.get_state docstring: "read-only outside of `async with` it") | ok | ok | NotImplementedError |
| `self.get_state(Other)` outside, write | ImmutableStateError (same text) | same | get_state itself raised |
| follow the hint for the self.get_state result (`async with self:` then write) | ok (documented) | ok | n/a |
| `rx.get_state(peer tab token / fabricated token)` from a bg handler | SessionAuthorizationError "The session does not authorize this client token." (by design #7364) | same | allowed, read-only proxy |
| self write outside | ImmutableStateError (hint correct) | same | old message |
- So the hint is correct for `self` and for states from `self.get_state` (docs/events/background_events.md:36-37 "Entering `self` also makes the states the task got from `self.get_state` ... writable"), and cross-token `rx.get_state` cannot happen from a browser event (session enforcement). It is wrong only for an `rx.get_state` result, and only where the state manager hands back a separate tree (Redis/prod): following the hint fails with the identical message. With the disk manager the same code works, so the hint steers users to code that passes in dev and fails in prod+Redis.
- Root cause: `reflex_base/state/proxy.py:219-223` (`_check_writable`) has one generic message for every state; `reflex/istate/wrappers.py:32` binds the separately loaded tree's lock to the event context, and `async with self` only takes self's tree lock (same object on disk, different object on Redis).
- Regression: new-feature (0.11.0 `rx.get_state` returned a never-writable `ReadOnlyStateProxy`). Severity low (error-message quality; documented workaround `async with s`; dev/prod divergence noted).
