# hydration-computed — reflex 0.12.1a1 (vs 0.12.0)

Work dir: `$SB/apps/hydration-computed` (`SB=.../scratchpad/qa`). Ports used: 3220/8220 dev, 3222 prod, redis 8239.
All apps installed from PyPI venvs `$SB/envs/new` (0.12.1a1) and `$SB/envs/prev` (0.12.0); driver venv `$SB/envs/driver`
(Playwright bundled Chromium, headless). Every app asserts `/envs/$EXPECT_VENV/` in `reflex.__file__`; drivers assert `/envs/driver/`.

Layout here: `apps/<app>/` sources, `drv/` drivers, `bin/start.sh` (wrapper around `$SB/bin/srv_start.sh`: sets node 22 PATH,
EXPECT_VENV, telemetry off, prod => single port + REFLEX_API_URL), `results/` driver JSON, `logs/` trimmed logs, `shots/`.

Start/stop: `bin/start.sh <new|prev> <appdir> <label> <dev|prod> <fport> <bport> [ENV=val ...]` prints `PGID=`;
stop with `$SB/bin/srv_stop.sh <PGID>`. Redis: `redis-server --port 8239 --save '' --appendonly no`.

## 1. #8011 — raising frontend computed var during hydration (app `apps/hc`)

App: `Auth` (cached sync `profile`, dependent `greeting`, async `aprofile`, uncached `unc` on page `/unc`, `hyd` reading
`is_hydrated`, `issue_style` = the #8002 shape `self._data["user"]` with `logout` setting `_data = {}`), `Other.other_cv`
(page `/other`, depends on `loads_b`, which `/b`'s on_load increments), `Item.item_name` raises for route arg `bad`
(`/item/[iid]`), `/ctl` toggles which names raise (module set, or a shared file with `HC_BROKEN_FILE` for multi-worker
prod). Custom handler prints `HCHANDLER #n` (count = grep of the server log); `HC_DEFAULT_HANDLER=1` wraps the stock
handler instead.

Drivers:
* `drv/d8011.py <base> <log> <out.json> [shots]` — one tab, 27 steps (cached var broken, event recompute, issue shape
  logout -> full loads of other pages, route-arg var full/client nav/back, documented limits `hyd` and `unc`).
* `drv/d8011b.py <base> <log> <out.json> [shots]` — fresh browser context per scenario (A sync, B async, C sync+other,
  D other on its own page, E three independent vars), fresh load / reload / other page / fixed.

Rerun:
```
bin/start.sh new $W/apps/hc hc-new-dev dev 3220 8220          # (prev: copy to another dir, `bin/start.sh prev ...`)
$SB/envs/driver/bin/python drv/d8011.py  http://localhost:3220 logs/hc-new-dev.log  results/hc-new-dev.json
$SB/envs/driver/bin/python drv/d8011b.py http://localhost:3220 logs/hc-new-dev.log  results/hcb-new-dev.json
# prod+redis, stock handler, multi-worker:
bin/start.sh new $W/apps/hc hc-new-prodredis prod 3222 3222 REFLEX_REDIS_URL=redis://localhost:8239 HC_DEFAULT_HANDLER=1 HC_BROKEN_FILE=$W/broken.txt
$SB/envs/driver/bin/python drv/d8011b.py http://localhost:3222 logs/hc-new-prodredis.log results/hcb-new-prodredis.json
```

Results (new dev memory, new prod+Redis 8 workers; prev dev memory as baseline):
| check | 0.12.1a1 | 0.12.0 |
|---|---|---|
| issue shape: `logout` (KeyError in event) then full load of `/b` and `/` | **pass**: hydrated, on_load runs, 1 handler call per load, issue var shows the compiled default `alice` | hydration fails: `is_hydrated` false, page shows compiled defaults (`loads_b 0`), on_load never runs |
| route arg var raising, full load `/item/bad` | pass: hydrated, `item:` (compiled default), on_load ran, 1 handler call | not hydrated, on_load not run |
| fresh session, cached sync / async / dependent var raising (A, B) | pass: H=true, on_load runs, exactly 1 handler call per full load / reload / other page, `profile:alice` compiled default shown; after fix next load correct | (fails as above) |
| two/three independent raising vars (C, E) | pass for load; only the FIRST error reaches the handler (E: `sync-broken`; `async-broken`, `other-broken` never logged anywhere) | — |
| on_load that changes a dep of the raising var (`/b` with `other` broken) | anomaly (pre-existing event semantics): 2 handler calls per load (hydration + on_load event), on_load's whole delta lost (`loads_b` lags by one) | n/a (hydration already failed) |
| client nav to `/item/bad` (raise in the on_load/router event) | is_hydrated stays **false**, page keeps showing `item:1` on URL `/item/bad`, 1 handler call; back to `/item/1` recovers | identical (pre-existing) |
| documented limit `hyd` (reads is_hydrated) | H=false, on_load ran, handler called, no toast shown | identical |
| documented limit `unc` (cache=False) | snapshot never delivered (`loads_b 0`), on_load not run, **3 handler calls per load**, `Error flushing delta after handler State.hydrate_and_load failed` | identical |
| var raising on the DEFAULT state (compile) | `reflex compile` exits 1 with the KeyError | identical |
| `coroutine ... was never awaited` RuntimeWarning for a left-out async var | none | present in 0.12.0 log (fixed) |
| prod+Redis stock handler | toast `An error occurred. Contact the website administrator.` once per load, 18 handler calls = 18 `[Reflex Backend Exception]` log entries | — |

## 2. #8269 — route-arg dependencies through other states + startup perf (apps `apps/rt`, `apps/perf`)

`apps/rt`: routes `/p/[pid] /q/[qid] /r/[rid] /s/[sid] /x/[[...splat]] /multi/[pid]/[qid] /t/[tid]` (order via `RT_ORDER`,
`tid` registered LAST). Computed vars: async `get_state(Owner)._pid()` / `._tid()`, two hops (`Mid` helper awaiting
`get_state(Owner)`), direct, two args, `@property`, `deps=["rid"], auto_deps=False` + `getattr`, backend cv feeding a
frontend cv, a var added with `Reader.add_var("extra")` read by a cv, substate (`ReaderChild`) reading the parent cv and
`get_state`, mixin cv, inherited cv (`Child1(Base1)`), a property shadowed by a route arg name (`Shadow.sid`), catch-all,
`rx.ComponentState` cv.

* `drv/dep_probe.py` / `drv/dep_where.py` (offline, cwd = app dir): per-cv route-arg links; installed tables vs a full
  recompute; where each link is registered. `for i in $(seq 20); do (cd apps/rt && EXPECT_VENV=prev $SB/envs/prev/bin/python -I ../../drv/dep_where.py | sort | md5 -q); done | sort | uniq -c`
* `drv/drt.py <base> <out.json>` (`SEQ=` to shorten): client-side navigation through 22 steps incl. back/forward;
  every value compared with a fresh browser context loading the same URL.

| check | 0.12.1a1 | 0.12.0 |
|---|---|---|
| dependency tables across 20 processes (random class hashing) | **20/20 identical**, equal to a full recompute for the route args | 2 variants: **14/20 miss `State.tid` -> `via_get_state_tid`, `child_via_get_state`** (last registered arg, read through `get_state` helper) |
| browser, 22 client navigations x 3 server restarts | **0 stale values** (all 16 cvs incl. ComponentState, mixin, inheritance, add_var, explicit deps) | positive control: 6/6 restarts stale `via_get_state_tid`='' / `child_via_get_state`='c:' on `/t/1`, `/t/2` (one lucky full run with 0) |
| `Shadow.shown_sid` (property named like the arg on a substate) | always `s:fb` (property wins) | identical (not a regression; user shadowing) |
| `explicit_rid` (`deps=["rid"]`) | registered on both `State.rid` and `Reader.rid`, updates correctly | identical |

`apps/perf` (generated by `drv/gen_perf.py 50 8`: 50 states x 8 cvs = 400 cvs incl. list comprehensions, `get_state`
helpers across states, 50 routes `/r{i}/[arg{i}]`), `drv/perf_probe.py` (cwd = app dir), `results/perf_probe.txt`:

| metric (5 runs) | 0.12.1a1 | 0.12.0 |
|---|---|---|
| 50x `app.add_page` | **0.049-0.056 s** | 1.61-1.69 s |
| app module import | 0.37-0.42 s | 1.93-2.09 s |
| `reflex compile --dry` wall | 0.59-0.73 s | 2.15-2.47 s |
| tables == full recompute / missing `arg49 <- c48_2` (last arg via get_state) | true / none (5/5) | false / **missing 5/5** (3 of 3 earlier runs also missed it 2/3) |

## 3. #8029 — client-state setters no longer subscribe (app `apps/cs`, `apps/csdup`)

`apps/cs`: global `rx.client_state(0, name="cnt")` with setter-only buttons (`set(1)`, functional `set(lambda v: v+1)`,
bare `set` forwarding the click), reader text, set+read button, `rx.cond` on the value, `@rx.memo` setter / reader /
both, `rx.foreach` setter-only and set+read buttons, uncontrolled and controlled inputs, a reader mounted later behind
`rx.cond`, two declarations of one name (setter on one, reader on the other), tree-scoped `rx.client_state(0)` incl. a
setter in an `@rx.memo`, legacy `rx._x.client_state("leg", 0)`, defaults derived from a state var (global and local,
setter-only incl. in a memo), backend `push` / `retrieve`, second page.
`drv/render_hook.js` is a minimal `__REACT_DEVTOOLS_GLOBAL_HOOK__` (init script) counting, per element id, the
commits in which its nearest function component re-rendered; `drv/dcs.py <base> <out.json>` clicks through 23 actions.

| check | 0.12.1a1 | 0.12.0 |
|---|---|---|
| compiled hooks | setter-only components get `const xSet = useClientStateSetter(...)`, readers `const [x] = useClientState(...)`, set+read both | `useClientState` everywhere |
| re-renders of the 15 setter-only components over 22 actions (prod) | **0** | 80 |
| readers / set+read / cond / foreach set+read / memo reader re-render and show the new value | yes | yes |
| displayed values after every action, dev and prod | identical to 0.12.0 (20/20 dev, 23/23 prod) | — |
| setter before any reader mounted (late `rx.cond` reader), memo-owned local setter, state-derived defaults (`seed0!`/`seed0?` then `x`/`m`/`y`), push/retrieve, cross-page global | correct, no console errors | same |
| same name, different defaults (setter vs reader / setter vs setter / reader vs reader) — `apps/csdup` with `DUP_MODE` | `ClientStateConflictError` all 3 | same |

## 4. Re-verification HYD-01/02, HYD-08/09 (fixtures `fixtures/hydration`, patched copy)

The fixture tree was copied to `$W/fx` and patched for this macOS host (patch file `fx_macos.patch` here): Playwright's
bundled Chromium instead of `/opt/pw-browsers/chromium` (`executable_path=None`), `setsid` replaced by a python
`os.setsid()` exec, `ps -g` group checks replaced by `kill -0 -- -PGID`, node 22 on PATH in `env.sh`. Env for every
runner: `SB=$SB WORK=$W/fxwork PORT_RANGES="3220-3239 8220-8239" REDIS_PORT=8238`.
Positive-control venvs built from PyPI: `$SB/envs/hydration-computed-ctrl-a1` (reflex/reflex-base 0.10.0a1) and
`-ctrl-a3` (0.10.0a3), `uv --no-config pip install --prerelease=allow 'reflex[db]==0.10.0aN' 'pydantic<2.13'`.
100 ms RTT runners written for this pass: `bin/fx_rtt.sh <venv> <runs>` (dev, app 3230/8230, latency proxy 8231->8230,
`REFLEX_API_URL` = proxy; verified in `.web/env.json`) and `bin/fx_rtt_prodredis.sh <venv> <runs>` (prod + Redis 8239,
app 3232, proxy 3233->3232).

| ID | control | 0.12.1a1 | verdict |
|---|---|---|---|
| HYD-01 (F-002) `run_f002.sh <v> prod <label> 3220 3220` | 0.10.0a1: fresh load writes LS `cu_ls, wu_ls, wu_sync, wt_ls` (reproduces) | fresh x2 and returning: LS only `theme` + `reflex:ws://…/_event:expires_at`, SS token, session cookies (framework keys, **identical on 0.12.0**); v2 returning/fresh `*-dark-v2`, `wu-sync-v2`; sync tabs `sync-from-tabA` x3 | still fixed |
| HYD-02 (F-003) `run_cv.sh` | 0.10.0a1 a/b/g: `CVSTORE MATCHES cvstore_ctrl_a1_dev_abg` (`reload [l='bad']`) | dev seed 4: `CVSTORE MATCHES cvstore_dev.summary.txt`; prod seed 0: differs by one line only — the expected favicon-404 console error no longer appears | still fixed |
| HYD-08 (A3-11) `run_storm.sh <v> dev 3 3222 8222 S 6` + `summ_s.py` | 0.10.0a3: storms 3/3 localhost (20k-55k frames), 1/1 at 100 ms RTT | localhost 0/3, 100 ms RTT dev 0/3; all 7 tabs + LS `s5`, 117-121 frames, 0 in the quiet window | still fixed |
| HYD-09 (A3-12) `run_stamp2.sh <v> dev 3222 8222 3 1 6` | 0.10.0a3: /stamp storm 2/2 localhost (100k-200k frames), 1/1 at RTT | /stamp 0/3 localhost, 0/3 RTT dev, 0/3 RTT prod+Redis; one value in all 6 tabs; /same quiet; Playwright restore 7 + click (prod+Redis RTT) 3/3 converged `red`, docs6 2/2 one slug | still fixed |

Not run: the raw-CDP headful background-tab scenarios (`vraw.sh`, need xvfb / would open visible windows on the
shared desktop); the restore/docs scenarios ran headless through `vh_tabs.py` instead.

## 5. Adjacent: exception handler that redirects (`HC_REDIRECT=1`, `drv/d8011r.py <base> <log>`)

Handler returns `rx.redirect("/b")`; fresh context loads `/` with `profile` raising.
0.12.1a1: 1 handler call, trace `on_load_a#1 | on_load_b#1 | on_load_b2#1` (the original page's on_load runs, then the
target's). 0.12.0: trace `on_load_b#1 | on_load_b2#1` (hydration failed, `/`'s on_load never ran). Intended per the
changelog ("still runs the page's on_load handlers"), but worth knowing for apps whose handler sends users to a login
page: the protected page's on_load now runs first. Not reported as an issue.

## Issues

### I-1 (LOW, new behavior of #8011, not a regression): only the first raising computed var is ever reported
Repro: `apps/hc`, `bin/start.sh new $W/apps/hc x dev 3220 8220`, `drv/d8011b.py http://localhost:3220 logs/x.log out.json`
(scenario E: `async`, `sync`, `other` all raising). Every full load calls the handler once with `KeyError: 'sync-broken'`;
`async-broken` and `other-broken` never appear in the server log (`grep -c` in that run = only the B-scenario lines),
also with the stock handler (one `[Reflex Backend Exception]` per load). By design per the PR ("one error is
reported"), but for independent vars on different states this hides real failures until the first is fixed; nothing
is even logged at debug level. In 0.12.0 the page load failed outright, so not a regression.

### I-2 (LOW, pre-existing, identical on 0.12.0): client-side navigation to a route whose computed var raises
Repro: `apps/hc`, full load `/item/1`, click the `/item/bad` link (`Item.item_name` raises for `iid == "bad"`).
Result on both versions: `is_hydrated` stays **false** (anything gated on it stays in its loading state), the page at
URL `/item/bad` keeps showing `item:1`, handler called once, `on_load_item` for `bad` does not run; browser back to
`/item/1` recovers. #8011 fixed the full-load path (`/item/bad` loaded directly hydrates, shows the compiled default
`item:` and runs on_load) but the navigation path — the event that changes the router recomputes the var — still fails
the whole event. Same root cause as the PR's documented limits (`hyd`, `unc`: event deltas cannot tolerate a raising
var), and as an on_load that changes a dependency of a raising var: its entire delta is dropped (`/b` with `other`
broken shows `loads_b` one behind, 2 handler calls per load). Evidence: `results/hc-new-dev.json` steps s19-s22,
`results/hc-prev-dev.json` same steps.

## Summary
* #8011: works as described for cached sync/async/dependent and route-arg vars, dev + prod + Redis (8 workers), exactly
  one handler call per hydration, on_load runs, recovers after the var stops raising; documented limits reproduce as
  documented (and identically on 0.12.0). Also fixes the `coroutine ... was never awaited` warning of 0.12.0.
* #8269: fix confirmed against a reproducing 0.12.0 control (offline 14/20, browser 6/6); no missed update across 16
  indirect dependency shapes; startup claim confirmed (50x add_page 1.65 s -> 0.055 s).
* #8029: setter-only components stop re-rendering (80 -> 0), readers unaffected, values identical, prod OK.
* HYD-01, HYD-02, HYD-08, HYD-09: still fixed, each with a reproducing positive control.
