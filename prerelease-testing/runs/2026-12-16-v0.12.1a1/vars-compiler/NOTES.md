# vars-compiler — reflex 0.12.1a1 (vs 0.12.0)

All runs from `$SB/apps/vars-compiler/` (neutral dir), venvs `$SB/envs/new` (0.12.1a1) and `$SB/envs/prev` (0.12.0),
Playwright bundled Chromium from `$SB/envs/driver`, node 22.22.3 on PATH, ports 3260-3261 / 8260.
`SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa`

## 1. String ops vs Python (#8136 replace, #8205 title, #8264 strip) — `strapp/`
App `strapp/strapp/strapp.py` renders 347 corpus cases (`strapp/corpus.py`: title/capitalize/upper/lower/len/reversed over
36 unicode inputs incl. ligatures, digraphs, ß, Greek iota-subscript, Georgian, final sigma, Deseret; strip/lstrip/rstrip with
no arg, "xy", emoji, "" over 13 inputs incl. every Python whitespace char, ZWNBSP, ZWSP, NEL, FS-US; replace with $-sequences,
empty search, `$` search, emoji) twice: on a literal Var (`L-`) and on a state var (`S-`), plus replace with a state-var new value
(`V-`, re-checked after an event changes the text), a JS regex search Var (`X-`) and a `str | None` var (`N-`).
Driver `drive_str.py <url> <out.json>` compares each span's textContent with Python's result.

Rerun (dev):
```
cd $SB/apps/vars-compiler/strapp && export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH
EXPECT_VENV=new $SB/bin/srv_start.sh $SB/envs/new $PWD new-dev.log http://localhost:3260/ 400 -- run --frontend-port 3260 --backend-port 8260
$SB/envs/driver/bin/python -I drive_str.py http://localhost:3260/ new-dev.json ; $SB/bin/srv_stop.sh <PGID>
# prod: REFLEX_API_URL=http://localhost:3261 ... -- run --env prod --frontend-port 3261 --backend-port 3261
```
Results (`logs/*-dev.json`, `logs/*-prod.json`):
- new dev: **707/707 match Python**, console clean (only benign HydrateFallback/vite/devtools lines), no failed requests.
- prev dev: 104 mismatches, all the documented bugs (title of digraphs/ligatures/ß/Georgian/iota-subscript, strip of FS–US/NEL and
  ZWNBSP, replace `$$ $& $\` $'`) — fixed on new.
- regex Var search `"/(\w+)@(\w+)/g"` with `"$2 at $1"` on "alice@example bob@test": prev `example at alice test at bob`, new
  `$2 at $1 $2 at $1`; `"<$&>"`: prev `<alice@example> <bob@test>`, new `<$&> <$&>`. Documented break (#8136 news), no opt-out.
- None-able var: every op renders "" (length "0") on both, no crash.
- new prod: 26 mismatches, ALL are `\r` rendered as `\n` (prerendered HTML normalizes CR; React hydration does not patch it).
  prev prod: same CR effect (10 pure-CR rows + the 94 documented bugs). Not a regression, not a string-op bug.

## 2. Duplicate-route rejection (#7882) — `routes/`
`routes/rtapp/rtapp.py` picks a route set by `SCENARIO`; `routes/run_routes.sh <venv> <scenario...>` runs `reflex compile` per
scenario and prints rc, last error line, compiled route files. Output: `logs/routes-new.txt`, `logs/routes-prev.txt`.
Valid apps accepted on both (no false positive): `/blog/[slug]`+`/blog/new` (either order), `/a`+`/a/[id]`+`/a/[id]/edit`,
`/`+`/docs`+`/docs/intro`+`/docs/[[...splat]]`, `/`+`/[[...splat]]`+`/about`, `/`+`/Index`, `/[lang]`+`/[lang]/about`+`/[lang]/contact`,
`/foo`+`/foo__bar`+`/foo__bar/[id]`, `/shop/[cat]/x/[id]`+`/shop/[cat]/y/[slug]`, one component on `/x` `/y` `/`, `@rx.page` + add_page.
Newly rejected (rc=1, `RouteValueError: Route \`about\` conflicts with route \`About\`; routes are matched case-insensitively.`):
`/About`+`/about`, `/Item/[id]`+`/item/[id]`, `/[lang]/About`+`/[lang]/about`, `/my__page`+`/my__Page`, `/my-page`+`/My-Page`,
`/a/B/[id]`+`/a/b/[id]`. On prev (macOS, case-insensitive APFS) these compiled rc=0 but only ONE route file exists in
`.web/app/routes` (e.g. only `[About]._index.jsx`): one page was silently lost, so the new error is a correct fix, not a break.
Unchanged on both: exact dup / `/`+`/index` / trailing slash -> "Tried to add page ... same route already exists";
`/item/[id]`+`/item/[slug]` rejected on both (message reworded). Error raised from `compile_app` -> `_check_routes_conflict`, the
traceback does not point at the user's add_page line (same as prev for the dynamic-name error).
Enterprise 0.10.0 registers `/login`, `/logout`, auth callback, forbidden, MCP consent pages with plain `app.add_page`: an app page
differing only in case from those would now be refused (correctly; previously one page was unreachable).

## 3. Deterministic compile (#8285) — `detapp/`
`detapp` = 12 states with LocalStorage/Cookie/SessionStorage vars under two parents, a computed var returning a component with
plotly + gridjs data_table + video, ComponentState ×2, an rx.memo, client-only components in pages and in three `extra_app_wraps`.
`detapp/compile_seeds.sh <venv> <seed>...` runs `reflex compile` with `PYTHONHASHSEED=<seed>` (separate processes) and snapshots
`.web` minus node_modules/lock/build into `snap/<venv>-<seed>`; then `diff -r`.
Venvs: `$SB/envs/vars-compiler-new` / `-prev` (my own: reflex[db] 0.12.1a1 / 0.12.0 + plotly, pandas, pyright, mypy, pytest;
prev siblings pinned to the 0.12.0-era sonner 0.10.1 / plotly 0.11.0 / dataeditor 0.10.2).
- new: seeds 1, 2, 3, random, 1 again -> **whole `.web` byte-identical**. PASS.
- prev (positive control): seed 1 vs 2/3/random differ in `utils/context.jsx` `clientStorage` order and `initialState` /
  `initialStateHashes` (serialized component). `logs/detapp-prev-seed1-vs-seed3.diff`.
- Limitation: the compiled `app/root.jsx` had only one dynamic import (gridjs); plotly/video in wraps do not emit `import(`,
  so the root-sort fix was not exercised with ≥2 entries.

## 4. enable_state=False guard (#7630) — `nostate/`
`nostate/run_ns.sh <venv> [prod] <scenario...>` (`reflex compile`; `LITERAL=0` drops a literal "useStateContext(" text).
`static` page = 25 stateless components (memo with props, color_mode button, literal cond/foreach, markdown, data_table, dialog,
accordion, tabs, select, code_block, tooltip, script, toast/console_log/redirect events, moment, upload + selected_files).
| scenario | new | prev |
|---|---|---|
| static (with literal "useStateContext(" text) | rc 0 | rc 1 (string-scan false positive, fixed) |
| static, LITERAL=0 / prod | rc 0 / rc 0 | rc 0 / rc 0 |
| lib_unrendered (imported library module defines a State + an rx.memo reading it, never rendered) | rc 0 | rc 1 with literal, rc 0 without |
| lib_pure_rendered (library memo with props only) | rc 0 | rc 0 (LITERAL=0) |
| lib_state_rendered / state_in_page / state_in_memo_comp (auto-memo) / state_in_app_wrap / state_in_rx_memo | rc 1 ReflexRuntimeError | rc 0 (compiles, broken at runtime) |
No false positive. Message on new: "To access rx.State in frontend components, at least one subclass of rx.State must be defined
in the app." — misleading when the user DID define a State subclass and set `enable_state=False` (same text as prev; UX nit).
Browser (dev, new and prev, `/rich-static`): renders, toast shows, console_log logs, redirect navigates; console has only an
`UNSAFE_componentWillMount` strict-mode error from a third-party component, identical on prev.

## 5. Mapping-indexed-by-Var error (#8284) and `rx.vars.ref` (#7897) — `misc/`
`misc/run_misc.sh <venv> mapping mapping_ok list_index mapping_in_foreach` (logs `logs/mapping-*.log`):
- new: `TypeError: Cannot index a plain Python mapping with a Var. The Var is only a placeholder at compile time and has no key to
  look up. Attach the data to a State field, wrap the mapping with rx.Var.create(), or pass the mapping as an rx.Var[...] argument
  to an @rx.memo function.` raised at the user's `LABELS[S.key]` line (also inside rx.foreach). Matches the changelog.
  prev: `Cannot access a primitive map with a Var. Consider calling rx.Var.create() on the map.`
- The sequence variant is unchanged on both: `Cannot index into a primitive sequence with a Var. Consider calling
  rx.Var.create() on the sequence.` (wording now inconsistent with the mapping message; nit).
- The error's advice works: `@rx.memo def label_of2(labels: rx.Var[dict[str,str]], which: rx.Var[str])` renders Alpha -> Beta.
  BUT a memo parameter named `key` silently renders "" (React strips `key`; only a dev console warning) — same on prev, not a
  regression, but the new message steers users toward exactly this pattern (`labels[key]`).
- `rx.vars.ref` (SCENARIO=ref, `drive_ref.py`, `logs/ref-new-dev.json`): compiles to `getRegisteredRef("ref_my_input")`; a custom
  hook reading `.current` sees the static input, a state-bound (auto-memoized) input, a conditionally mounted input (null -> INPUT
  -> null on unmount -> INPUT on remount), from inside an `@rx.memo` body, and after navigating away and back; a never-mounted id
  stays null. No server/console errors attributable to reflex (the Fragment "Invalid prop out" errors are my probe component's).

## 6. Typing (#8259 rx.cond, #8270 EnvVar, #6722 EventChain.invocation, #8271 pointer detail, #7897 ref) — `typing/`
`typing/run_types.sh` runs pyright 1.1.414 and mypy 2.5.0 (installed in my venvs) on `typing/sample.py` with each venv's python.
Output `logs/{pyright,mypy}-vars-compiler-{new,prev}.txt`.
| | new | prev |
|---|---|---|
| pyright | 2 errors | 7 errors |
| mypy | 3 errors | 14 errors |
- Fixed on new: mypy `rx.cond(flag, "a", "b")` etc. no-overload errors (6 calls) now `Var[str]`/`Var[int]`/`Var[int | float]`;
  `EnvVar("X", "", str)` infers `EnvVar[str]`, `EnvVar[str](..., type_=str)` and `E: EnvVar[int] = EnvVar("X", 3, int)` accepted,
  `.type_` is `TypeForm[str]`; `chain.invocation.call(...)` accepted; `info["detail"]` on `PointerEventInfo` accepted;
  `rx.vars.ref` typed `ObjectVar[dict[str, Any]]`.
- Remaining on new: (a) `EventChain(..., invocation=Var(_js_expr="notfn"))` rejected — intended by #6722 (a downstream that passed
  a plain Var now gets a type error; runtime unchanged); (b) pyright: `on_mouse_up=S.on_ptr` (handler taking PointerEventInfo)
  rejected, same on prev (pre-existing); (c) mypy: `FOO: EnvVar[bool] = env_var(False)` descriptor pattern rejected, same on prev.
- Runtime unchanged: `EnvVar(...).get()` and `str(rx.cond(...))` identical on both.

## 7. Re-verification STATE-05, STATE-11..19 — `class_state/`
Fixture `prerelease-testing/fixtures/class_state` copied to `$SB/apps/vars-compiler/class_state/src`; ran
`SB=... W=$SB/apps/vars-compiler/class_state bash src/bin/run_python_suite.sh vars-compiler-{new,prev}` (51 probes/suites each).
- rc.txt identical new vs prev (`logs/class_state_py/rc-{new,prev}.txt`); with digits/paths normalized, every log is identical
  except the version banner and noise (Mock ids, thread-race end values in thread_fields, a time.time() tie in v1_late p4b,
  a negative hash in derive_e_format). pt_moot 25 passed, pt_converted 25 passed, pt_n039_fields 204 passed/1 skipped,
  guard7495 dev rejects `_sneaky__name`, prod accepts (as documented). large_* rc=1 on both (probe reads /proc/self/status,
  Linux-only: fixture portability note) and storage_setdefault/storage_fields/v8_storage rc=1 on both (expected stops).
- STATE-05 (`class_state/metaclass_probe.py`, run with vars-compiler-new/-prev, new-ent/prev-ent): `type(rx.State) is
  BaseStateMeta` True; a `BaseStateMeta`-derived metaclass constructs a state + substate; class assignment raises the documented
  TypeError; reflex_enterprise 0.10.0 imports 118/119 modules on new and prev (only `reflex_enterprise.testing.plugin`: no pytest).
  Note: `BaseStateMeta` is importable from `reflex_base.vars`, not `reflex.state` (same on prev).
- #8260 (`class_state/mixin_warn_probe.py`): new prints only the plain logger warning ("The var `count` in __main__.Page is
  declared as int by __main__.Base, but the mixin __main__.Uses types it as str; ..."); prev printed the console.warn deprecation
  notice first plus "Warning: ..." via console. Matches changelog.

## Cleanup
All servers I started were stopped with srv_stop.sh (PGIDs 72947, 73399, 73619, 73902, 77121, 78856, 80460, 81716); `.web/` of
every app deleted. Ports 3260-3263 / 8260-8263 verified free.
