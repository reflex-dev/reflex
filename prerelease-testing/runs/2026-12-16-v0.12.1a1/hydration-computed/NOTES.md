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
