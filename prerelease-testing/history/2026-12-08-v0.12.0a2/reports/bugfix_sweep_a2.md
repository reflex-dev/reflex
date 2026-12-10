# bugfix_sweep_a2 — report (0.12.0a2, 2026-12-08)

CLUSTER: bugfix_sweep_a2
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/bugfix_sweep_a2/ (NOTES.md has every command)

## Summary
Checked 49 of the 59 bug-fix and performance entries of the 0.12 train on 0.12.0a2 with PyPI installs only. The checks used a python-level probe, a CLI app (exports, assets, handlers, loglevel, rename), a six-page probe app driven in Chromium in dev and in prod with Redis and 4 granian workers, and a header-injecting proxy for client_ip and origin checks. Every promise that was checked holds, and no regression against 0.11.0 turned up. 0.11.0 still fails where the fix applies: `reflex rename` leaves `ModuleNotFoundError`, and a reactive `Var.range` step does not compile there. One adjacent issue is pre-existing (0.11.0, a1 and a2 all show it): in prod with Redis and several workers, reloading while a long event chain runs sometimes gives the tab a new client token, and its state is lost. 10 entries were skipped (plotly x4, deploy, otel trace_flags, upload chunk parse, CORS Vary, disk-manager idle scan perf; reasons below).

## Tests
| entry | status | evidence |
|---|---|---|
| #7233 deleted assets | pass | todelete.txt removed from assets -> gone from frontend.zip and .web/public on next export |
| #7308 / #7017 dataclasses.field | pass | StateValueError: `DcState.items uses dataclasses.field(...) ... Use rx.field(...) instead.` |
| #7714 exception handler annotations | pass | handlers in a `from __future__ import annotations` module annotated `exception: AppError`, backend one wrapped by functools.wraps: dev starts, boom -> wrapper + handler run, toast shown |
| #7829 compile after interrupted dev run | pass | real `reflex run` killed 0.75 s in left .web/nocompile; `reflex compile` and `reflex export` compiled the edited page and removed the marker |
| #7849 backend-only bundled libraries | pass | no .web, `reflex run --backend-only` wrote .web/backend/bundled_libraries.json incl. @radix-ui/themes (same as full compile) |
| #7867 decorator-above-@rx.event warning | pass | one deprecation line per method (`first`, `second`) |
| #7880 client_ip normalization | pass | via proxy, hops=1: port, [v6]:port, [v6], ::ffff:v4 normalized; garbage, port 99999, zone id -> peer; hops=2 picks 2nd from right, short chain -> peer; hops=0 ignores XFF |
| #7892 origin warning text | pass | `... X-Forwarded-Proto 'https' trusted); the page was loaded over http but the trusted X-Forwarded-Proto says https ...` once per worker |
| #7903 memo lifecycle under cond/match/foreach | pass | prod: load logs item-x/y/z + match-a only; cond-mount only when shown; match-b on switch; item-w on add (dev doubles = StrictMode) |
| #7912 progress bar | pass | `Compiling 14/14`, `Creating Production Build 4/4`, `25/25` |
| #7938 update from another instance after first connect | pass | prod+Redis 4 workers: 0/50 pokes lost (all 4 workers served pokes), incl. poke as soon as token exists |
| #7947 deploy messages | skipped | needs a hosting login |
| #7960 --loglevel info vs rxconfig | pass | rxconfig WARNING: no flag hides app info; `--loglevel info` -> worker prints Info line with REFLEX_LOGLEVEL=info |
| #7969 reflex rename imports | pass | app_module_import + absolute/relative/`import x.y as` imports rewritten, compile rc=0; 0.11.0 rc=1 ModuleNotFoundError |
| #8042 export --zip-dest-dir | pass | export into app dir twice: backend.zip 29207 B both times, no zips inside; nested new dest dir created; --exclude-from-backend excludes .web/backend file |
| #8042 neighbor: old dest dir | anomaly | exporting to a different dest dir packs the previous export's zips/ (736 KB backend.zip); only the current dest dir is excluded |
| #8048 stylesheet rx.asset + frontend_path | pass | `?v=` dropped, CSS imported; with REFLEX_FRONTEND_PATH=/myapp the built myapp/assets CSS has the rule; applied in browser rgb(1,2,3) |
| #8048 shared asset with directories | pass | `rx.asset("icons/logo.svg", shared=True)` exported at external/cliapp/cliapp/icons/logo.svg, loads in browser |
| #8048 perf (no inspect.stack) | pass | installed source uses sys._getframe; shared assets work |
| #8054 oplock lock pruning | pass | REFLEX_OPLOCK_ENABLED, 12 tabs: cached_locks 2 -> 0 after leases end |
| #8060 CORS Vary | skipped | not reached (timebox) |
| #6162 delta building perf | pass | correctness: list/dict/set/tuple/nested/datetime/Decimal/Enum/dataclass/Optional deltas render exactly after two mutation rounds (dev + prod) |
| #7060 disk manager idle scan | skipped | perf-only, not reached |
| #7945 prod workers freeze heap | pass | granian 4 workers: gc.get_freeze_count() 119134/119156/119182/119158 per worker (0.11.0: 100840, forked); uvicorn/gunicorn not tried |
| #7734 JSON log trace_flags | skipped | needs OTel SDK/span; reflex-otel covered elsewhere |
| #7699 dataclass serialize get_type | pass | `({'x': 1, 'y': 'a'}, <class 'dict'>)` |
| #7706 ChildrenTypeError text | pass | names type `Foo` (no repr); EventSpec child adds `Bind an event to an event trigger such as on_click...` note |
| #7759 upload chunk parse error | skipped | needs a malformed server chunk; not reached |
| #7777 cancelled backlog >1000 | pass | 1500 chained events cancelled by reload: ticks stop, later events process, no RecursionError (dev, prod+Redis) |
| #7783 unannotated {} / () vars | pass | assigned {"k":1} and (1,2), rendered |
| #7788 PropsBase include/exclude nested | pass | include={'inner_p'} keeps nested {'aB':5,'cD':'y'} |
| #7823 DataEditor fallback cell | pass | unknown column type shows `fallback-1` (screenshot) |
| #7866 split by code points | pass | `a|😀|b|🎉` for split() and split('') |
| #7887 generic TypedDict indexing | pass | `P[int]['a']` compiles and renders 1 -> 42 |
| #7890 event arg set/frozenset/tuple | pass | `set:[(1,2),(3,4)]|frozenset:['a','b']|tuple:(1,'z')`; unhashable -> list |
| #7904 set_focus/blur/set_value Var ids | pass | per-row clear/focus act on own row; `set_focus(State.target_id)` works |
| #7914 Var.range reactive step | pass | step 0 -> stride 1, 3, -3 correct; 0.11.0 cannot compile it (VarTypeError) |
| #7917 cond(client_state.set, None) | pass | compiled `?.(_e)`; flag false no TypeError, flag true sets 5 |
| #7920 package handler reported once | pass | `(from package qa_pkg) ... reported once per process`, stack starts at handler, second click silent |
| #7920 first-import blocking | pass | names `sweep1.slowmod`, app line 391, to_thread advice, no importlib frames, `Stack when the threshold was reached` |
| #7946 ClientStateVar global_value/global_set in call_script | pass | set via call_script, read back via callback, push with other var's global_value |
| #7957 foreach bound method (base) | pass | classmethod -> `a-0 b-1 c-2`; instance method works |
| #7961 callables in triggers | pass | `lambda *args`, `**kwargs`, kw-only default fire; kw-only no default -> EventFnArgMismatchError with fix advice |
| #7968 GC excluded from blocking time | pass | 0.30 s gc.collect not reported; gc 0.28 s + sleep 0.15 s not reported |
| #8022 specialized TypedDict assignment | pass | assign P[str] and NotRequired-missing dict: no crash, no false type warning |
| #7878 collection validation perf | pass | correctness: wrong item still warns `Expected field 'DeltaState.li' to receive type 'list[int]'` |
| #7987 .wasm sidecars | pass | mod.wasm.gz in export |
| #8074 serializer cache 4096 | pass | lru maxsize 4096 |
| #8051 fetch_priority | pass | fetchPriority on img/link/script/rx.script; DOM `fetchpriority="high"`; source width/height; bad literal rejected |
| #7890 rx.match set equality | pass | `pySetMatch`; matches after server re-sends {"d","c"} |
| #7941 window_event_listener current state | pass | records q:m1:cs-a then w:m2:cs-b after state + client state change |
| #7944 object/bool var child | pass | basic only: bool/dict children render, no console error (custom Var type with hooks not built) |
| #7957 foreach param validation (core) | pass | kw-only and **kwargs render fns accepted; **kwargs gets no index |
| #7884 data_editor Delete | pass | no TypeError; on_delete gets selection; on_cell_edited gets cleared cell |
| #7408 plotly breaking/deprecation/feature/bugfix (4) | skipped | `plotly` python package not in shared venvs |
| #7824 toast.provider hotkey list | pass | `hotkey:["altKey", "KeyT"]`; a str now fails at build with a TypeError instead of crashing the page |
| reload during long chain, prod+Redis multi-worker | fail | new client token + state reset in 3/5 runs on a2, 1/4 a1, 2/5 0.11.0; 0/8 without the chain (ISSUE below) |
| data_editor unknown column type console noise | anomaly | glide `Warning: column.type is undefined for column.title=weird` ~12x per page load |
| engineio duplicate origin line | anomaly | benign: engineio logs `... is not an accepted origin.` right after reflex's own warning |

## Reverified
None: this cluster covers changelog entries, not a1 findings.

## Issues
- TITLE: Reloading while a long event chain runs (prod + Redis, several workers) sometimes gives the tab a new client token and loses its state
  SEVERITY: medium
  REGRESSION: no (since: pre-existing; 0.11.0 shows it too)
  REPRO: see NOTES.md section 7. `setsid redis-server --port 8739 --save '' --appendonly no &`; then
  `PYTHONPATH=$D/apps/qa_pkg_root GRANIAN_WORKERS=4 REFLEX_REDIS_URL=redis://localhost:8739 REFLEX_API_URL=http://localhost:3721 REFLEX_SECRET_KEY=qa-<64 hex> $SB/bin/srv_start.sh $E/new <copy of $D/apps/sweep1> <log> http://localhost:3721/ -- run --env prod --frontend-port 3721 --backend-port 3721`;
  then `cd $D/drivers && NO_PROXY=localhost,127.0.0.1 $E/driver/bin/python drive_queue_reload.py http://localhost:3721 yes`, repeated 3-5 times. Steps: bump twice (n=2), arm, reload (on_load returns 1500 chained 20 ms events), reload again 3 s later.
  EVIDENCE: `reload 1 (backlog running): token=79b81a31f099 {'ticks': '136', 'n': '2'}` -> `reload 2: token=6d812a0e34f6 {'ticks': '0', 'n': '0'}`. a2 4 workers 3/5, a2 1 worker 0/1, a1 4 workers 1/4, 0.11.0 4 workers 2/5 (with 0.12-only pages removed), 0.11.0 without the chain 0/8 reloads. Nothing is logged. A likely cause, not verified: the old socket is still registered in Redis on another worker, so the new connection looks like a duplicate tab.

## Not covered
#7408 plotly (4 entries; the plotly python package is not installed), #7947 deploy (needs a login), #7734 OTel trace_flags, #7759 upload chunk parse logging, #8060 CORS Vary, #7060 disk idle-scan perf, #7849 with reflex-enterprise (only core reflex), #7945 under uvicorn/gunicorn, #8048 symlink-failure fallback, #7944 with a custom Var type that carries hooks. No 0.11.0/a1 positive controls for #7829, #7714, #7960, #8054 (they passed on a2). The performance entries were checked for correctness only, not for speed. Chromium only; a WebKit or Firefox run would add coverage of keyboard/focus events (#7904, #7941) and of glide canvas delete handling (#7884).
