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
