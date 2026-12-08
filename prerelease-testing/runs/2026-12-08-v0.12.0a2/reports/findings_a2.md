# findings_a2: report

CLUSTER: findings_a2
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/findings_a2/ (NOTES.md has every command)

## Summary
I re-ran every a1 finding assigned to this cluster against its positive control and then on 0.12.0a2.
- FINDING-016 is fixed. In a pip -U graph built fresh on a2, the whole train resolves, the rx.toast.dismiss injection no longer runs (`injected_script_ran=False`), the TypedDict form compiles, and the false "has no `name`" form-field warning is gone. The a1 pip graph still reproduces all three.
- The other findings (004, 006, 010, 011, 012, 013, 014, 015, 017, 018, 019) give output identical to a1. a2 adds no warning for the load_dotenv case.
- #8030 works as described. Compile and export succeed and produce the same output as a1, apart from version strings. Exit time drops: a 600-page compile takes 13.3 s on a2 against 21.5 s on a1. Peak RSS is unchanged. A dev hot-reload loop stays flat, and a bad page still exits rc=1 with the same error.
- Logging (#8115/#8117): the terminal and `--json` behave correctly. One new low issue (L-1): a DEBUG handler that the user attaches to the `reflex` logger in `rxconfig.py` lowers the whole logger to DEBUG on a2. The user's other handlers on that logger that have no level of their own then receive DEBUG records too.

## Tests
- [pass] FINDING-016 re-verification (pip -U a2 graph): control rc=1 / warning / injected=True; a2 rc=0 / no warning / injected=False
- [pass] #8030 compile 160 and 600 pages a2 vs a1: rc 0. a2 is faster (3.5 s vs 5.5 s, 13.3 s vs 21.5 s); peak RSS the same (~127 MB, ~310 MB)
- [pass] #8030 export identity: .web/app identical; frontend.zip 926 files, contents identical modulo vite hashes, REFLEX_VERSION and the manifest version; backend.zip differs only in requirements.txt
- [pass] #8030 bad component: compile/export rc=1, same ForeachVarError on a2/a1/0.11
- [pass] #8030 dev hot-reload x5: worker 143 MB flat, gc thresholds restored to [700,10,10], pages render; same as a1
- [anomaly] backend worker gc.get_freeze_count() ~84k on a1 and a2: intended pre-fork freeze (exec.py:1131), benign
- [pass] logging terminal at warning/info/debug: no records below the CLI level; same as a1/0.11
- [pass] logging --json: all lines valid JSON. reflex.* lines carry extras (a non-JSON object goes through str; canonical keys win over spoofed ones). Granian lines carry canonical keys only
- [anomaly] --json --loglevel warning still prints the two info 'App running at' / 'Backend running at' banner lines (all versions)
- [pass] user `myapp` logger and root basicConfig: identical on all versions, no duplicates
- [pass] user handler on `reflex` attached in the app module: CLI-level+ only, the same on all versions
- [fail] user DEBUG handler on `reflex` attached in rxconfig.py: on a2 the logger drops to DEBUG and NOTSET handlers get DEBUG records (L-1)
- [anomaly] blocking-detector stack sample ends inside its own GC callback (blocking.py:142 `_time_collection`); a sampling artifact, file unchanged since a1
- [anomaly] `reflex compile` of an uninitialized app prints the SitemapPlugin warning twice (a1 too)

## Reverified
- FINDING-004: still-broken (intended). a1 and a2: env set but cfg_db_url/redis_url null, StateManagerDisk; no new warning. 0.11: config values used, StateManagerRedis
- FINDING-006: still-broken (docs). t4_scope 54/172 on a1 and a2, JSON byte-identical; 0.11 125/172; still only a Performance changelog line
- FINDING-010: still-broken. `console.warn has been deprecated in version 0.9.9...` printed first on a1 and a2
- FINDING-011: still-broken. On prod+Redis, following the hint still raises the identical ImmutableStateError on a1 and a2
- FINDING-012: still-broken. `...deprecated in version 0.11.0` on a1 and a2
- FINDING-013: still-broken. A 3 MB named file submit is silently dropped and the websocket reconnects at ~30 s on a1 and a2
- FINDING-014: still-broken. A part without a filename returns 500 with `UploadValueError: Uploaded file is not an UploadFile.hello` on a1 and a2
- FINDING-015: still-broken. Backend-only wrap: 404 with no marker; memo: 400 with marker; same on a1 and a2
- FINDING-016: fixed. Control: rc=1, warning shown, injected=True. a2 pip -U graph: rc=0, no warning, injected=False
- FINDING-017: still-broken. On a1 and a2, makemigrations v2 fails with rc=1 and CompileError for `<Status.B: 'b'>`; the env.py sha is unchanged
- FINDING-018: still-broken. AttributeError, and IndexError with initial_value="", rc=1 on a1 and a2; 0.11 rc=0
- FINDING-019: still-broken. Core was not re-released; an sdist build gives 35 stubs vs 36 in the wheel, and core/upload.pyi is missing

## Issues
### L-1: A DEBUG-level handler on the `reflex` logger attached in rxconfig.py lowers the logger to DEBUG; the user's other NOTSET handlers on it then get DEBUG records (LOW, regression yes, since a2)
Repro: rebuild W from DEST. Then for each venv `v` in new, ctrl-0.12.0a1 and prev, run `LOGAPP_SRC=logapp_rxcfg bash $W/log/run_log.sh <v> rxcfg-info NOTSET -- --loglevel info`.
- What the script does: dev on 3226/8226, Chromium clicks #emit, then it summarizes.
- Where the handlers are: `log/logapp_rxcfg/rxconfig.py` attaches FileHandler(level=DEBUG) to `logging.getLogger('reflex')`. The app module attaches another FileHandler with no level.

Evidence: log/out/{new,ctrl-0.12.0a1,prev}/rxcfg-info/
- a2: the worker reports `reflex=DEBUG`. user_reflex_cfg.log has 149 lines (102 DEBUG), and the app's NOTSET user_reflex.log has 90 lines (52 DEBUG, including RXPLUG-DEBUG). The terminal is unchanged.
- a1: `reflex=INFO`, 7 and 3 lines, no DEBUG. 0.11.0: `reflex=INFO`, 6 and 3 lines, no DEBUG.
- The same DEBUG handler attached in the app module gets nothing below INFO on all versions, so where the handler is attached decides the outcome.

## Not covered
- CPython 3.14.0-3.14.4, the incremental-GC branch of #8030: only 3.14.6 is available here.
- #8160: the reflex-otel flush with a real OTLP exporter belongs to downstream_a2.
- Prod-mode logging (multi-worker `--json`).
- FINDING-004 in prod: a1 showed dev and prod identical, and config loading did not change.
- WebKit/Firefox: only Chromium is available here. A WebKit run would add Safari's form/file and websocket behaviour for 013/015.
- Timings come from single runs on a shared 4-CPU box.
