# streams cluster — reflex 0.12.0a1 (baseline 0.11.0)

Scope: #7761 result streams (breaking+feature), #7955 awaitable browser scripts, base #7870 script scope, base #7794 event-loop fixes.

Env: SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa ; venvs $SB/envs/new (0.12.0a1), $SB/envs/prev (0.11.0), driver $SB/envs/driver.
Ports: FE 3180-3199, BE 8180-8199, Redis 8199.

## Status log (incremental)
- 00:10 setup; read docs yield_events.md, browser_javascript.md, wrapping-react/props.md (Async Callback Props) at v0.12.0a1.
- 00:25 App: `$SB/apps/streams/sapp` (copied to DEST/sapp). Scripts: `$SB/apps/streams/scripts` (DEST/scripts), driver `qa_lib.py`.
  Start dev 0.12: `$SB/bin/srv_start.sh $SB/envs/new $SB/apps/streams/sapp $SB/apps/streams/dev_new.log http://localhost:3180/ -- run --frontend-port 3180 --backend-port 8180`
  Run: `cd $SB/apps/streams/scripts && $SB/envs/driver/bin/python t1_values.py http://localhost:3180`
- t1 (0.12 dev) PASS: every JSON-ish return value arrives via `await addEvents([...])`: None→no value (stream resolves undefined), bool/int/float/str/list/dict/nested/dataclass/pydantic/tuple/set/bytes([97,98])/Decimal(1.5)/Enum("red")/datetime("2026-12-04 12:00:00")/object()→null, 1.3 MB list and 5 MB string OK (~65 ms).
  Benign: 2**60+1 loses precision (JS number), NaN/inf → null. `yield None` contributes no value. sync generator `return "done"` delivered as last value.
  Mixed list / unawaited coroutine (return or yield) → stream rejects with TypeError "Your handler S.mixed_list must only return/yield: None, Events or other EventHandlers referenced by their class (...), or a result value; not events mixed with other values, nor coroutines it did not await. Returned events of types <class 'reflex_base.event.EventHandler'>, <class 'int'>." (wording "Returned events of types <class 'coroutine'>" is slightly odd for the coroutine case).
  raise → rejects "ValueError: boom from handler"; yield-then-raise delivers 1 then rejects; bg handlers yield/return/raise all reach the stream; chain: stream = ["before","after"] only (chained handler's return not included, as documented); frontend events (rx.console_log) still run and are not values; unknown handler name → stream rejects with KeyError text. No unhandledrejection events.
- t2 (0.12 dev) PASS: single-handler trigger returns ResultStream (plain, lambda, throttle, debounce, temporal); multi-event trigger returns undefined (documented). Local AwaitBox component awaiting its callback shows the handler's list / "rejected: ValueError: options failed" / generator last value. react-select AsyncSelect loadOptions: typing "fin" shows "Finland", choose works (screenshot t2_new_dev_asyncselect.png).
  Raising on_click/on_change/on_submit: no unhandled rejection, no extra console error; toast "An error occurred. ... See logs for details." 30 rapid clicks: throttle(300)→4, debounce(300)→1, temporal→30; all burst streams settle.
  Harness gotcha (not a bug): Playwright `wait_for_function("window.__trig.on_plain")` CALLS the returned function → load_options(None).
