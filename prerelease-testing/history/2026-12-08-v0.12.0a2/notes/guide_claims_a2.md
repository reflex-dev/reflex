# guide_claims_a2 — 0.12 upgrade guide behavior claims, built into real apps (0.12.0a2 vs 0.11.0)

Guide under test: PR #8125 head 51c853c14 (`../triage/upgrading-to-0-12@51c853c14.md`).
`SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa`, `SB2=$SB/a2`,
`W=$SB2/apps/guide_claims_a2` (work dir; full logs live there), `DEST` = this directory.
Ports: FE 3700-3719, BE 8700-8719. Every reflex command runs with `REFLEX_TELEMETRY_ENABLED=false`
(srv_start.sh sets it); every client command with `NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1`.

## Venvs (own, built by `build_envs.sh`, cwd=$SB, `uv --no-config`)
- `$SB2/envs/guide_claims_a2-new`  = `pip freeze` of `$SB2/envs/new` (reflex 0.12.0a2 train) + `plotly>=6,<7` (plotly.py needed for rx.plotly figures)
- `$SB2/envs/guide_claims_a2-prev` = freeze of `$SB2/envs/prev` (0.11.0, plotly comp 0.10.0) + `plotly>=6,<7`
- `$SB2/envs/guide_claims_a2-upg`  = same as prev, then upgraded IN PLACE to 0.12.0a2 for the plotly upgrade test
- `$SB2/envs/guide_claims_a2-pipstock` = `uv venv --seed` + stock `pip install 'reflex==0.12.0a2'` (HTTPX2 claim)
- a1 control where needed: `$SB2/envs/ctrl-0.12.0a1` (read-only)

## App 1: `guideapp/` (claims 1, 2, 3, 5, 6, 7, 9)
Source: `DEST/guideapp/` (`guideapp/guideapp.py`, `guideapp/cases.py` = case tables shared with the driver, `assets/gc.css`).
Pages: `/varops`, `/opt`, `/opt-len`, `/opt-rev`, `/opt-idx`, `/backend-fixes`, `/events`, `/bg`, `/table`, `/`, `/og-abs`.
Env switches: `GC_BAD=<case>[,<case>...]` adds a page using a backend var (`compare truth pytruth child href arg onload meta mixin kwonly`;
one case -> `/bad`, several -> `/bad-<case>`); `GC_DYNAMIC=1` adds an `@rx.dynamic` definition; `GC_KW=0` drops the
`lambda key, **kwargs` input (0.11 cannot build it); `GC_ARGS=0` drops the `lambda *args` input.

Rerun (copy the app first: `DEST/sync.sh`-style `tar` copy to `$W/guideapp-<tag>`, never run in DEST):
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB/a2/apps/guide_claims_a2
KEY=qa-$(printf 'a%.0s' {1..64})
# a2 dev / prod
REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $SB/a2/envs/guide_claims_a2-new $W/guideapp-new $W/logs/ga-new-dev.log http://localhost:3700/ -- run --frontend-port 3700 --backend-port 8700 --loglevel debug
REFLEX_API_URL=http://localhost:3701 REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $SB/a2/envs/guide_claims_a2-new $W/guideapp-new $W/logs/ga-new-prod.log http://localhost:3701/ -- run --env prod --frontend-port 3701 --backend-port 3701 --loglevel debug
# 0.11 dev (GC_KW=0: 0.11 cannot build `lambda key, **kwargs`)
GC_KW=0 REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $SB/a2/envs/guide_claims_a2-prev $W/guideapp-prev $W/logs/ga-prev-dev.log http://localhost:3702/ -- run --frontend-port 3702 --backend-port 8702 --loglevel debug
# drive (any of the above), then compare two runs
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/a2/envs/driver/bin/python -I $W/drive_guideapp.py http://localhost:3700 $W/out/new-dev.json
python3 $W/cmp.py $W/out/new-dev.json $W/out/prev-dev.json
# backend-var build errors: one `reflex compile` per case (copies the app to $W/guideapp-bad-<venv>)
$W/run_bad.sh guide_claims_a2-new ; GC_KW=0 $W/run_bad.sh guide_claims_a2-prev     # logs: $W/out/bad-<venv>/<case>.log
# 0.11 runtime of the cases 0.11 builds:
GC_KW=0 GC_BAD=compare,pytruth,onload ... srv_start.sh ... guideapp-prev ... ; drive_bad.py http://localhost:3702 compare,pytruth,onload
```
Raw outputs: `DEST/out/*.json` (new-dev, new-prod, prev-dev, prev-prod), `DEST/out/bad-*/*.log` (trimmed).

### Claim 1 — Var operations follow Python (a2 dev == a2 prod; 0.11 dev)
Browser value vs Python value for every case in `cases.py`, as a literal (`rx.Var.create(x) % y`) and as state vars set by an event.
- `%` (#7638): a2 matches Python for all 7 int + 5 float pairs, literal and state (e.g. `-7 % 3` = `2`, `7.5 % -2` = `-0.5`, `-1 % 1e9` = `999999999`). 0.11: JS remainder (`-1`, `1.5`, `-1`). Guide accurate.
- list `< <= > >=` (#7656): a2 matches Python for int, nested and str lists incl. mixed length (`[1,2] < [1,2,0]`, `[] < [0]`, `[2] < [10]`, `[-1] > [-10]`, `[[1,10]] > [[1,9]]`). 0.11: comma-joined string compare (`[1,10,0] >= [1,9,0]` false). Guide accurate.
- `title()` / `capitalize()` (#8041/#8071): a2 `"jean-luc".title()` = `Jean-Luc` (0.11 `Jean-luc`); `"o'neil's dog"` -> `O'Neil'S Dog`, `"1st place"` -> `1St Place`, `"x-ray_tube 2nd"` -> `X-Ray_Tube 2Nd`, `""`, `"ΣΑΣ".capitalize()` = `Σας`: all = Python.
  `capitalize()` now also matches Python for `"ǆemal"` -> `ǅemal` and `"ßa x"` -> `Ssa x` (0.11: `Ǆemal`, `SSa x`).
  **`title()` still differs from Python** for the same two strings, on a2 AND 0.11: `"ǆemal".title()` -> `Ǆemal` (Python `ǅemal`), `"ßa x".title()` -> `SSa X` (Python `Ssa X`). The a2 docstring of `StringVar.title` admits ß; the guide/changelog do not.
- optional str holding None (#7902): a2 `lower/upper/strip/title/split(" ")/split()/contains/startswith/replace` -> `""`/`false`, page renders; `o + "!"` -> `null!`, `f"[{o}]"` -> `[null]` exactly as the guide says. `length()` -> `0`, `reversed()` -> `""`, `o[0]` -> `""` (same on 0.11). 0.11: `/opt` shows "An error occurred while rendering this page ... TypeError: Cannot read properties of null (reading 'toLowerCase')". Guide accurate.
  Side observation (pre-existing, both versions): `StringVar.split()` with no argument splits into characters (`" | |H|e|l|l|o| ..."`), Python's `str.split()` splits on whitespace runs (`Hello|World`).
- `data-*`/`aria-*` (#8056): a2 DOM attribute `data-url_code`, `aria-my_label`; CSS `.dhook[data-url_code="en"]` applies. 0.11 DOM: `data-urlcode`, `aria-mylabel` (HTML lower-cases the `data-urlCode` React sets), and `[data-urlCode="en"]` matched (attribute names are case-insensitive in HTML). Dev console on a2: React `Invalid aria prop aria-my_label on <div>` error (any non-ARIA aria-* name; 0.11 had `aria-myLabel` which React also rejects? — 0.11 dev console did not show it).
  (Correction to the line above: 0.11 dev console shows TWO React errors, `Invalid aria prop aria-myLabel` and `React does not recognize the data-urlCode prop ... spell it as lowercase data-urlcode`; a2 shows only the aria one, which any non-ARIA `aria-*` name triggers.)

### Claim 2 — Backend vars in the UI (#7908): `reflex compile` per case, `$W/run_bad.sh` (logs `DEST/out/bad-*/<case>.log`)
a2: every case fails the build (rc 1) with `BackendVarFormatError`, last line `Happened while evaluating page 'bad'`:
`compare` (`rx.cond(State._secret == "x", ...)`), `truth` (`rx.cond(State._secret, ...)`), `pytruth` (`rx.text("T") if State._secret else ...`),
`child`, `href` (`rx.link(href=...)`), `arg` (`State.take(State._secret)`), `onload` (`add_page(on_load=State._secret)`, raised from `add_page`), `meta` (`add_page(meta=[{"content": State._secret}])`, not in the guide).
Text for all of those: `Backend var 'BackState._secret' exists only on the server and has no frontend value, so it cannot be used in the UI. Use BackState._secret.default_value() for its default value, declare it as ClassVar[...] for a constant shared by all sessions, or use a regular state var for a value the UI should show and update. To print or log the field itself in server code, use repr().`
`mixin` (`rx.text(CountMixin.mcount)`) gives a DIFFERENT text: `Var 'CountMixin.mcount' is declared on a mixin state, which has no frontend vars. Access it through a state that includes the mixin instead. To print or log the field itself in server code, use repr().`
Fixes (page `/backend-fixes`, dev+prod a2): regular var `rx.cond(State.secret == "x")` -> `Match`; `State._secret.default_value()` -> `x` and in `rx.cond(... == "x")` -> `Match`; `ClassVar[str]` -> `shared-const`; mixin var through `UsesMixin.mcount` -> `5`; regular var as handler arg -> `x`. All work.
0.11.0 (same app, `GC_KW=0`): `compare` BUILDS and the page always shows `No match`; `pytruth` BUILDS and always shows `Truthy`; `onload` BUILDS, the page renders, and every load logs `ValueError: Unexpected event type, <class 'reflex_base.vars.base.Field'>.`;
**`truth` (`rx.cond(State._secret, ...)`) already raised the identical `BackendVarFormatError` on 0.11.0** (0.11.0 CHANGELOG #7651); `child`/`mixin` -> `ChildrenTypeError: Component Text received child Field(default='x', ...)`; `href` -> `TypeError: Invalid var passed for prop ReactRouterLink.to ... got value Field(...)`; `arg` -> `EventHandlerTypeError: Arguments to event handlers must be Vars or JSON-serializable. Got Field(...)`; `meta` -> `TypeError: Invalid var passed for prop Meta.content`.

### Claim 3 — og:image (#8006), a2 prod `curl -s --noproxy '*' localhost:3701/<path>`
- `/` (no `image=`): prerendered HTML has no `og:image` (only charset, viewport, title). `/og-abs/` (`image="https://example.com/og.png"`): `<meta content="https://example.com/og.png" property="og:image"/>`. 404 page: no og:image. In the browser DOM (dev and prod) the same.
- 0.11.0 dev DOM for `/`: `og:image=favicon.ico`. Guide accurate.
- `reflex_base.constants.DefaultPage.IMAGE == ''`, `Page404.IMAGE` missing on a2 and a1 (`py/probe_imports.py`).

### Claim 5 — rx.data_table theming (#8098), page `/table`, light and `prefers-color-scheme: dark` (Playwright `emulate_media`), a2 dev+prod, 0.11 dev
- a2: in dark mode every table is dark (td `rgb(24, 25, 27)`, text `rgb(237, 238, 240)`); 0.11: stays white/black. `class_name="my-table"`, `height="180px"` and `style={"border": ...}` land on the div around `.gridjs-container` (wrapper `class="my-table css-..."`, height 180px, overflow auto, 3px border). 0.11: no wrapper; the class is nowhere in the DOM.
- stylesheet `.my-table td.gridjs-td {red}` does NOT apply (td stays theme white/dark), `.my-table2 .gridjs-table td.gridjs-td {green}` applies, `style={"& td.gridjs-td": {...blue}}` applies — exactly as the guide and data_table.md say.
- Note: `rx.theme(..., appearance="dark")` nested in a page renders no appearance at all (`Theme._render` removes the prop), so the "appearance" route is the app theme / color mode, not a nested theme. `id=` passed to `rx.data_table` lands nowhere in the DOM (a2 and 0.11).

### Claim 6 — event arguments and forms (page `/events`)
- #7961: a2 `on_key_down=lambda *args: Ev.rec_all(*args)` -> handler gets `key='a'` and the info dict (`alt_key, ctrl_key, meta_key, shift_key`); 0.11: only the key, backend `TypeError: Ev.rec_all() missing 1 required positional argument: 'info'`.
  `lambda key, **kwargs:` works on a2; 0.11 page build: `TypeError: events_page.<locals>.<lambda>() takes 1 positional argument but 2 were given`.
  `lambda key, *, info:` a2 build error: `EventFnArgMismatchError: Event on_key_down cannot pass the keyword-only argument 'info' of <function ...>: a function given to an event trigger gets the trigger's arguments by position only. Give 'info' a default value, or move it before the `*` so it takes one of the trigger's arguments.\nSee https://reflex.dev/docs/events/event-arguments/` (says how to fix: guide accurate). 0.11: the TypeError above.
- #7890: `set[str]` <- `["b","a","b"]` arrives as `set {'a','b'}`, `frozenset[int]` as frozenset, `tuple[int, ...]` as `(1, 2, 2)`, `tuple[str, int]` as `('x', 7)`; 0.11: `list` each time. `rx.match(State.tag_set, ({"a","b"}, ...), ({"a","b","c"}, ...))` matches by elements on a2 (`ab-match`, `abc-match`); 0.11: `no-match` for both.
- #7540 forms: dict/unannotated handler gets `agree: 'on'`/`sw: 'on'` when checked and no key when unchecked; TypedDict `bool` -> `False`/`True`; two-thumb slider -> `'range[]': ['20', '80']` (0.11: `'80'` plus id-keyed extras `cb_agree`, `email`, `slider2`, `sw`);
  `rx.form.FormData`: `form_data['range[]']` = `'80'`, `getlist('range[]')` = `['20', '80']` (same on 0.11: FormData already existed). Compile warning (a2 dev+prod, once per id, deduped):
  `Warning: The form control with id 'email' has no `name`, so its value is not included in the form data. Set `name='email'` to submit it; a checkbox or switch then submits 'on' or nothing rather than True or False, so read it as a `bool` field of a TypedDict to get a bool.` 0.11: DeprecationWarning "Submitting the form control with id 'email' by its `id` has been deprecated in version 0.10.1 ...".
  Console on both versions: React "Checkbox is changing from uncontrolled to controlled" (x2) — pre-existing.

### Claim 7 — background tasks (page `/bg`, guide sample class `State` verbatim)
- Guide sample on a2: items stay empty; server log `reflex_base.utils.exceptions.ImmutableStateError: State is read-only outside of the event that holds its lock. Use `async with self` to modify state.` (text = guide). 0.11: items `b,b` (silent change, then the `async with` append).
- `self.items2 += ["c"]` outside the lock: a2 ImmutableStateError, backend unchanged `[]`; 0.11 `Background task StateProxy is immutable outside of a context manager. ...` but backend already `['c']`. Guide accurate.
- `from reflex.istate.proxy import StateProxy|ReadOnlyStateProxy|ImmutableMutableProxy` on a2 and a1: `ImportError: cannot import name 'StateProxy' from 'reflex_base.state.proxy'`; not importable from `reflex`, `reflex.state` or `reflex_base.state.proxy` either. 0.11.0 also exported `BaseStateToken, Event, EventContext, Field, MethodType, Sequence` from that module; a2 does not (`py/probe_imports.py`).
- `rx.get_state(token, Other)` in a bg task: a2 returns `Other`, write outside -> `ImmutableStateError: Other is read-only ...`, inside `async with o:` -> works (UI shows `inside`). 0.11: `ReadOnlyStateProxy`, both writes `NotImplementedError: This is a read-only state proxy.`
- bg override calling `await super().bump()` (mixin parent and plain parent state): a2 `n=11`, no error; 0.11 `ImmutableStateError: Background task StateProxy is immutable outside of a context manager.` and `n=10`. Guide accurate.

### Claim 9 — `@rx.dynamic` (#8079): `GC_DYNAMIC=1 reflex compile` on a2 -> `DeprecationWarning: @rx.dynamic has been deprecated. It will be completely removed in 1.0. (guideapp/guideapp.py:509)`; line 509 is the `@rx.dynamic` line. Accurate. (Unlike `rx.plotly.mapbox`'s notice it names no version.) 0.11: no warning.

### Claim 8 — HTTPX2 (#7970), `$SB2/envs/guide_claims_a2-pipstock` (stock `pip install 'reflex==0.12.0a2'`): `$P -I py/probe_httpx.py`
`import httpx` / `certifi` / `httpcore` (and `sniffio`) -> `ModuleNotFoundError: No module named 'httpx'` etc.; `httpx2 2.18.1`, `httpcore2 2.18.1` installed. `import httpx2 as httpx` has Client, AsyncClient, get, post, Response, Request, HTTPError, HTTPStatusError, TimeoutException, ConnectError, Timeout, Limits, MockTransport; `httpx.get("https://pypi.org/simple/reflex/")` through the sandbox proxy -> 200, with SSL_CERT_FILE unset (OS store) and set to the proxy bundle; `SSL_CERT_FILE=/nonexistent` -> `FileNotFoundError`. Accurate.

## App 2: `gplot/` (claim 4, Plotly.js 4) — driver `drive_gplot.py <base> <out.json>`
Pages: `/` (scatter, bar, heatmap, pie, 3D surface, state figure + bump), `/none` (state figure None + `layout=`), `/mapbox` (Mapbox figure through a `rx.plotly` subclass whose `on_relayout` passes event data), `/mapbox-ns` (`rx.plotly.mapbox` + stock `on_relayout` with no args), `/map` (`rx.plotly.map` subclass + `Scattermap`/`layout.map`, the guide's migration). `GP_NONONE=1` drops `/none` (0.11 prod build cannot prerender it).
```
REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $SB/a2/envs/guide_claims_a2-new $W/gplot-new $W/logs/gp-new-dev.log http://localhost:3704/ -- run --frontend-port 3704 --backend-port 8704 --loglevel debug
REFLEX_API_URL=http://localhost:3705 REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $SB/a2/envs/guide_claims_a2-new $W/gplot-new $W/logs/gp-new-prod.log http://localhost:3705/ -- run --env prod --frontend-port 3705 --backend-port 3705
GP_NONONE=1 REFLEX_API_URL=http://localhost:3707 ... guide_claims_a2-prev ... gplot-prev ... --env prod --frontend-port 3707 --backend-port 3707
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/a2/envs/driver/bin/python -I $W/drive_gplot.py http://localhost:3704 $W/out/plot/new-dev.json
NO_PROXY=... $SB/a2/envs/driver/bin/python -I $W/probe_relayout.py http://localhost:3705 /map p-map    # does plotly_relayout fire, does state get it
```
- a2 dev+prod: all 6 figures render (svg; surface has a WebGL canvas), `window.Plotly.version` = `4.3.0` (`.web/node_modules/plotly.js` 4.3.0); bump replaces the state figure (bar, title `updated 1`). 0.11: `3.7.0`.
- Mapbox figure via `rx.plotly`: renders as `scattermap` on a MapLibre canvas, `layout.map`, console warning `Plotly.js 4 removed Mapbox traces and layout.mapbox. Reflex renames them to scattermap, choroplethmap, densitymap and layout.map until Reflex 1.0. Use the MapLibre names in the figure instead.` once per page.
  `rx.plotly.mapbox(...)`: compile `DeprecationWarning: rx.plotly.mapbox has been deprecated in version 0.12.0. Use rx.plotly.map with MapLibre traces and layout.map instead. It will be completely removed in 1.0. (gplot/gplot.py:109)` + the same browser warning. 0.11: renders with the Mapbox canvas and Plotly's own `WARN: mapbox subplots and traces are deprecated!` console trace.
- Tiles: `tile.openstreetmap.org` is refused by the sandbox proxy (403 / ERR_TUNNEL_CONNECTION_FAILED), so maps render markers + "© OpenStreetMap contributors" on a blank background; console shows `AJAXError: Failed to fetch` per tile; the server log gets `Error: Map error.` (0.11: `Error: Mapbox error.`). Environment, not reflex.
- `on_relayout` event data: dev a2 subclass handler gets `map._derived, map.bearing, map.center, map.pitch, map.zoom` for both the Mapbox (renamed) and the `rx.plotly.map` figure; 0.11 dev the Mapbox figure gives `mapbox.*` keys. The STOCK `on_relayout` is `no_args_event_spec` on both versions: a handler gets no data at all (a 1-arg handler is a build error), so the guide's "on_relayout data uses map.* keys" is only observable through a subclass / JS.
- **`on_relayout` never reaches the backend in prod** (a2 prod twice, 0.11 prod once): `plotly_relayout` fires in the browser with `map.*` keys (probe_relayout.py), but the state counter stays `0` and the keys `""`. In dev (a2 and 0.11) the same drag/wheel gives counts 2-3. Other events on the page (button) work in prod.
- None figure + `layout=`: a2 dev+prod renders an empty plot titled "layout set", then the figure after `set`; 0.11 prod BUILD fails prerendering `/none`: `TypeError: Invalid value used as weak map key at mergician ... Error: Prerender: Request failed for /none/: ... Received a 500`. Fixed as the changelog says.
  Compile warning on a2 AND 0.11 for that use: `Warning: Passing None to a Var that is not explicitly marked as Optional (| None) is deprecated. Passed ...p_state.fig_none... of type plotly.graph_objs._figure.Figure | None to <class 'plotly.graph_objs._figure.Figure'>.`
- Guide's "Migrating Mapbox figures" (Scattermapbox -> Scattermap, layout.mapbox -> layout.map, no token): the migrated figure renders with `rx.plotly.map`, no browser warning. Works as written.
- Upgrade in place (`$SB2/envs/guide_claims_a2-upg`, app `$W/gplot-upg`, same .web): 0.11.0 dev run (Plotly 3.7.0, mapbox canvas, relayout `mapbox.*`), stop, `uv --no-config pip install --prerelease=allow 'reflex==0.12.0a2' 'pydantic<2.15'` (plain `-U` without the flag is refused by uv: "reflex-base was requested with a pre-release marker ... pre-releases weren't enabled" — uv behavior), restart: `.web` now has plotly.js 4.3.0, all pages render, Mapbox renamed with the warning, relayout `map.*`. No errors.

## Not done / limits
- a1 (`ctrl-0.12.0a1`) was not run in the browser: every a2 deviation found here also reproduces on 0.11.0, so `since` = pre-existing; the docs items do not depend on the version. a1 only for `probe_imports.py`.
- Map tiles blocked by the sandbox; Mapbox `mapbox://` styles, buttons/sliders with Mapbox paths, templates with mapbox settings, MathJax and Chart Studio removals were not exercised.
- Firefox/WebKit not available.

## Issues raised (details, corrections and repros in ../reports/guide_claims_a2.md)
1. MEDIUM, pre-existing: `rx.plotly` `on_relayout` never reaches the backend in prod (map figures; dev fine; 0.11 prod same).
2. LOW docs: backend-var truth-test claim wrong for `rx.cond(State._secret, ...)` (raised on 0.11 too); mixin error names another fix.
3. LOW, pre-existing: `title()` vs Python for ǆ/ß (`Ǆemal`/`SSa X`); `capitalize()` matches.
4. LOW docs: stock `on_relayout` passes no data, so "on_relayout data uses map.* keys" needs a subclass/JS.
5. LOW docs: StateProxy wording ("other names still import", "isinstance ... always false").
6. LOW docs: 0.11 DOM attribute was `data-urlcode`, not `data-urlCode`.
7. LOW, pre-existing: Optional figure var to `rx.plotly(data=...)` warns "Passing None to a Var that is not explicitly marked as Optional".
Anomalies (no issue): `StringVar.split()` with no argument splits into characters (Python: whitespace); `rx.data_table(id=...)` lands nowhere in the DOM; nested `rx.theme(appearance=...)` drops `appearance`; `@rx.dynamic` notice names no version; app named `gc` fails with `ModuleNotFoundError: No module named 'gc.gc'; 'gc' is not a package` (stdlib shadow, user error, no hint); React "Checkbox is changing from uncontrolled to controlled" on both versions.

## VERIFICATION (independent)

Verifier work dir `$SB2/apps/verify_guide_claims_a2` (own copy of `gplot` without `.web`, own servers on 4020 / 4021+9021, all stopped by
process group). Venvs used read-only: `guide_claims_a2-new` (a2 + plotly 6.9), `guide_claims_a2-prev` (0.11.0), `ctrl-0.12.0a1`.
Evidence and scripts: `verify/` (scripts `verify/vprobe_relayout.py`, `verify/vdom_attr.py`, `verify/py/v*.py`; the app with the extra pages is
`verify/gplot-verify.py`; outputs `verify/*.txt`). Every python script asserts the venv it runs in and runs with `-I` from `/tmp`.
```
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; V=$SB/a2/apps/verify_guide_claims_a2; KEY=qa-$(printf 'b%.0s' {1..64})
DRV="env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/a2/envs/driver/bin/python -I"
# gplot copy + verifier pages /scatter-rl (stock + data on_relayout on a scatter), /map-white (style white-bg: no tiles), /map-rerender (OSM + state-bound title)
REFLEX_API_URL=http://localhost:4020 REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $SB/a2/envs/guide_claims_a2-new $V/gplot-new $V/logs/gp-new-prod.log http://localhost:4020/ -- run --env prod --frontend-port 4020 --backend-port 4020
$DRV $V/vprobe_relayout.py http://localhost:4020 /scatter-rl p-sc-plain     # likewise p-sc-data, /map-white p-map, /map p-map, /map-rerender p-map '#retitle'
VP_FAKE_TILES=1 $DRV $V/vprobe_relayout.py http://localhost:4020 /map p-map  # likewise /mapbox p-mapbox, /mapbox-ns p-mapbox-ns
REFLEX_SECRET_KEY=$KEY $SB/bin/srv_start.sh $SB/a2/envs/guide_claims_a2-new $V/gplot-new $V/logs/gp-new-dev.log http://localhost:4021/ -- run --frontend-port 4021 --backend-port 9021
$DRV $V/vprobe_relayout.py http://localhost:4021 /map p-map                  # and /map-white p-map
for v in guide_claims_a2-new guide_claims_a2-prev ctrl-0.12.0a1; do $SB/a2/envs/$v/bin/python -I $V/py/vbackvars.py /a2/envs/$v/; done
for v in guide_claims_a2-new guide_claims_a2-prev ctrl-0.12.0a1; do $SB/a2/envs/$v/bin/python -I $V/py/vtitle.py /a2/envs/$v/ $V/out/vtitle-$v.js; node $V/out/vtitle-$v.js; done
for v in guide_claims_a2-new guide_claims_a2-prev; do $SB/a2/envs/$v/bin/python -I $V/py/vrelayout_spec.py /a2/envs/$v/; done
for v in guide_claims_a2-new guide_claims_a2-prev ctrl-0.12.0a1; do $SB/a2/envs/$v/bin/python -I $V/py/vproxy_names.py /a2/envs/$v/; done
for v in guide_claims_a2-new guide_claims_a2-prev; do $SB/a2/envs/$v/bin/python -I $V/py/vdattr.py /a2/envs/$v/; $SB/a2/envs/$v/bin/python -I $V/py/vnonefig.py /a2/envs/$v/; done
$DRV $V/vdom_attr.py
```
`vprobe_relayout.py` prints the number of `plotly_relayout` listeners on the graph div before it adds its own (react-plotly's handler shows up
there), then wheels and drags, then reads the state-bound `#relayout-keys` / `#relayout-plain`. `VP_FAKE_TILES=1` answers
`tile.openstreetmap.org/**` with a local 256x256 PNG (`verify/tile.png`) through Playwright routing.

### Issue 0 (on_relayout never reaches the backend in prod): RECLASSIFIED, environment-triggered upstream behavior, low
- a2 prod, real (blocked) tiles: reproduces. `/map` and `/map-rerender`: react-plotly listeners `0`, `plotly_relayout` fires with `map.*`
  keys, state stays `''`; re-rendering the plot (retitle -> title `t0+`) does not attach the handler either; `/mapbox-ns` count `0`.
- a2 prod, same server, **no tile failure**: `on_relayout` reaches the backend every time. `/scatter-rl` stock trigger count `2`, data subclass
  `xaxis.range[0],...`; `/map-white` (white-bg style, needs no network) `map._derived,map.bearing,map.center,map.pitch,map.zoom`;
  with `VP_FAKE_TILES=1` the reporter's own pages work in prod: `/map` and `/mapbox` keys `map.*`, `/mapbox-ns` count `3`
  (`verify/a2-prod-vprobe.txt`, `verify/a2-prod-vprobe-faketiles.txt`). Control in the same run without fake tiles: `/mapbox-ns` count `0`.
- a2 dev (blocked tiles): `/map` listeners `2`, keys `map.*` (as the reporter saw), although the log also has `Error: Map error.`
  (`verify/a2-dev-map-error-excerpt.txt`).
- Mechanism: plotly.js 4.3.0's map subplot rejects the `Plotly.react` promise on the first `error`/`tile.error`/`source.error` event
  (`rejectOnError`, `.web/node_modules/plotly.js/dist/plotly.js:203375-203383`, message `Map error.`). react-plotly.js 4.1.0 calls
  `syncEventHandlers()` only in the `.then` after `Plotly.react`; its `.catch` only calls `onError` (`dist/chunk-WUFMRSJ6.mjs:151-175`), so a map
  whose first render sees a failed tile never gets ANY `on_*` handler attached (on_click, on_hover too, not only on_relayout). Dev differs by
  timing (StrictMode remount), not by Reflex code. Reflex only pins those versions (`reflex_components_plotly/plotly.py:129,131` at v0.12.0a2).
- So the reporter's result comes from the sandbox proxy refusing `tile.openstreetmap.org`. What remains for real users: in prod, a map whose
  tile source fails during the first render (offline, firewall, rate limit, a 404 tile) silently loses all its event handlers. Upstream
  (plotly.js + react-plotly.js), pre-existing (same chain on 0.11 per the reporter's 0.11 prod run), severity low. Not a Reflex defect.

### Issue 1 (backend-var truth-test wording; mixin error names another fix): CONFIRMED, docs, low, since a1
`verify/vbackvars.txt` (no server; component creation + render):
- 0.11.0: `bool(State._secret)` = `True` (it is a `Field`), `State._secret == "x"` = `False`, `rx.cond(State._secret == "x", ...)` builds with
  `cond_state: false`, `rx.text(..) if State._secret else ..` builds the Truthy branch, but **`rx.cond(State._secret, ...)` already raised the
  identical `BackendVarFormatError` on 0.11.0**. So "truth-testing it, which on 0.11 gave a plain True, so rx.cond always took the same branch"
  is wrong for `rx.cond(State._secret)`; only a Python truth test gave True.
- a2 and a1: every case raises `BackendVarFormatError`. Mixin (`rx.text(CountMixin.mcount)`, `rx.cond(CountMixin.mcount == 5, ...)`) raises the
  same class but the text is `Var 'CountMixin.mcount' is declared on a mixin state, which has no frontend vars. Access it through a state that
  includes the mixin instead. ...` (`reflex_base/vars/base.py:4715-4720` at v0.12.0a2), not the regular-var / default_value / ClassVar fix the
  guide sentence lists. Side note: on 0.11, `rx.cond(CountMixin.mcount == 5, ...)` built silently (`cond_state: false`).
- The reporter's corrections are accurate.

### Issue 2 (title() vs Python for ǆ/ß): CONFIRMED, low, pre-existing, documented in the docstring
`pyTitle` (`reflex_base/.templates/web/utils/state.js:2730-2747`, `packages/reflex-frontend/src/utils/state.js` at v0.12.0a2) starts a word with
`char.toUpperCase()` (line 2737) while `pyCapitalize` (2716) uses `toTitlecase()`. Node: `'ǆ'.toUpperCase()` = `Ǆ`, `'ß'.toUpperCase()` = `SS`,
`'ﬁ'.toUpperCase()` = `FI` (so `"ﬁne art".title()` gives `FIne Art`, Python `Fine Art`). The reporter's a2 prod run has the same 4 mismatches
(`out/new-prod.json`). 0.11 (`verify/vtitle.txt`): title AND capitalize differ for all of ǆ/ß/ǈ/ﬁ, and `"jean-luc".title()` = `Jean-luc`.
`StringVar.title` docstring (`reflex_base/vars/sequence.py:923-931`) states the ß behavior, so it is an intended limitation the guide bullet omits;
`title()` could use the `toTitlecase()` that `capitalize()` already uses.

### Issue 3 (stock on_relayout gives no data): CONFIRMED, docs, low, pre-existing
`verify/vrelayout_spec.txt`: on a2 and 0.11, `rx.plotly(on_relayout=S.with_data)` and `on_relayout=lambda d: S.with_data(d)` both fail with
`EventFnArgMismatchError: Event on_relayout only provides 0 arguments, but ... requires at least 1 arguments ...`; a no-arg handler compiles to
`addEvents([ReflexEvent(... ({  }) ...)], args, ...)`. `on_relayout: EventHandler[no_args_event_spec]` at
`packages/reflex-components-plotly/src/reflex_components_plotly/plotly.py:202` (v0.12.0a2). So the changelog line (plotly CHANGELOG.md:5),
`docs/library/graphing/other-charts/plotly.md:276` and the guide's "on_relayout data uses map.* keys" describe Plotly's event data, which a Python
handler on the stock trigger never sees; it is observable through JS or a subclass that redeclares the trigger (reporter's RelayoutPlotly; the
verifier's prod runs show `map.*` through it).

### Issue 4 (StateProxy wording): NARROWED, docs, low, since a1
`verify/vproxy_names.txt`: every name 0.11's `reflex.istate.proxy` DEFINED other than the three removed classes still imports on a2
(`MutableProxy`, `serialize_mutable_proxy`; `ImmutableStateError` too). What no longer imports are the module's incidental re-exports
(`BaseStateToken`, `Event`, `EventContext`, `Field`, `MethodType`, `Sequence`, `asyncio`, `constants`), which are not API; so "its other names
still import" is fine for real names. The `isinstance(self, StateProxy) ... is always false` half is wrong as the reporter says: the import
raises `ImportError: cannot import name 'StateProxy' from 'reflex_base.state.proxy'` (a2 and a1), so the check is never reached. Additional gap:
0.11 also exported `ImmutableMutableProxy` from `reflex.state`; a2 and a1 do not, and the guide names only `reflex.istate.proxy`.

### Issue 5 (0.11 DOM attribute was data-urlcode): CONFIRMED, docs, low
`verify/vdattr.txt`: 0.11 compiles `"data-urlCode":"en"`, `"aria-myLabel":"lbl"`; a2 `"data-url_code":"en"`, `"aria-my_label":"lbl"`. In
Chromium, both a script-set (`setAttribute`, the React client path) and a parsed (prerendered HTML) `data-urlCode` become DOM attribute
`data-urlcode`, `dataset` `{"urlcode":"en"}`, `dataset.urlCode` undefined, and `[data-urlCode="en"]` still matches (outline solid). So 0.11
"rendered" `data-urlCode` only in the compiled JSX; the DOM a script reads had `data-urlcode`. The guide's CSS advice holds; a script that
needs updating is one that used `data-urlcode` / `dataset.urlcode`, not the camel-cased name. The reporter's correction is accurate.

### Issue 6 (Optional figure warns "Passing None to a Var..."): CONFIRMED, low, pre-existing
`verify/vnonefig.txt`: `rx.plotly(data=PS.fig_none, layout=...)` with `fig_none: go.Figure | None` logs on a2 and 0.11 `Passing None to a Var
that is not explicitly marked as Optional (| None) is deprecated. Passed ...fig_none... of type plotly.graph_objs._figure.Figure | None to
<class 'plotly.graph_objs._figure.Figure'>.`; also in the verifier's a2 prod run log. Cause: `data: Var[Figure]` (not `Figure | None`) at
`reflex_components_plotly/plotly.py:137` while `_render` handles None (`self.data ... ?? {}`) and the plotly CHANGELOG (line 17) advertises the
None-figure fix; the warning comes from `satisfies_type_hint` (`reflex_base/components/component.py:594`). "Deprecated" implies a future error
for a supported pattern.

Cleanup: verifier servers stopped (ports 4020, 4021, 9021 free), `.web` of the verifier copy deleted.
