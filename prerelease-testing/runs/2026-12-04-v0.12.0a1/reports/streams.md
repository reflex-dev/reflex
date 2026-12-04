# CLUSTER: streams (reflex 0.12.0a1 vs 0.11.0)

SUMMARY: Result streams (#7761), awaitable browser scripts (#7955), script scope narrowing (base #7870) and base #7794 were exercised end-to-end in real Chromium, in dev and in prod + Redis + GRANIAN_WORKERS=3, with 0.11.0 baselines. Result streams and awaited scripts behave as documented in every case tried, including every error message in browser_javascript.md, verbatim. That covers 29 value types, mixed and coroutine TypeErrors, background handlers, chains, supersedes, drops mid-stream, react-select AsyncSelect loadOptions, a local component that awaits its callback, throttle/debounce/temporal, reload/close/navigate mid-call, two tabs, and multi-worker. Raising triggers show the same toast and console as 0.11.0, with no unhandled rejections. The storage-blocked error loop from 0.11.0 is fixed. Two low-severity issues: #7870 silently removes 76 names (and changes `event`) from rx.call_script scope, filed only as a performance change; and a blocked localStorage still crashes the whole app (pre-existing).

ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-04-v0.12.0a1/streams/ (NOTES.md, sapp/ app source, scripts/, results/)

## TESTS
- [pass] t1 value types via `await addEvents` (dev+prod): None/bool/int/float/str/list/dict/nested/dataclass/pydantic/datetime/date/tuple/set/bytes/Decimal/Enum/object()/empty containers, 1.3 MB list, 5 MB string; for-await vs await; generator return value; yield-then-raise; bg yield/return/raise; chain (only own values); frontend events still run; unknown handler rejects with KeyError.
- [pass] mixed events+values and unawaited coroutine (return and yield) raise TypeError; the stream rejects with the full message in dev and "Contact the website administrator." in prod.
- [anomaly] TypeError wording for a coroutine: "Returned events of types <class 'coroutine'>". This is a nit; the message is otherwise clear.
- [pass] supersedes=True: the old stream ends normally, with cancelled=true and its values so far; the new stream completes.
- [pass] socket dropped mid-stream (engine.close / socket.disconnect): the stream rejects immediately with "Disconnected from the backend (...) before the event finished." No hang. Dispatching while disconnected reconnects and resolves.
- [pass] single-handler triggers return a ResultStream (plain, lambda, throttle, debounce, temporal, frontend-only call_script); a multi-event trigger returns undefined (documented). 0.11.0 returned a Promise of undefined.
- [pass] react-select AsyncSelect loadOptions gets the handler's options: typing "fin" shows Finland and selecting works (dev and prod SSR). On 0.11.0 it shows "No options".
- [pass] local AwaitBox component: it shows the handler's return value, "rejected: ValueError: options failed", and the generator's last value. 0.11.0 shows "got undefined" for all three.
- [pass] raising on_click/on_change/on_submit: same single toast and console as 0.11.0, and no unhandledrejection on either version.
- [pass] 30 rapid clicks: throttle(300)=4 (3 in prod), debounce(300)=1, temporal=30. Every burst stream settles. Throttled-out calls share the open dispatch's stream; once that stream settles they get undefined.
- [anomaly] by design, a throttled-out loadOptions call resolves with the results of an earlier query (inputs ger/ja/fi all got France).
- [pass] await rx.call_script/call_function/run_script in a background handler (dev and prod with 3 workers): results of each type, Promise results, timeout=None, and 50 concurrent gathers all work. Every documented error message is reproduced verbatim: BrowserScriptError, BrowserResultSerializationError (DOM/window/function/symbol/BigInt/circular/size), TimeoutError (timeout=1, browser_call_timeout=3 from rxconfig), EventHandlerValueError (timeout=0), EventHandlerTypeError (inside async with self, regular handler, callback+await).
- [pass] disconnects: navigating client-side mid-call still delivers the result. Reloading mid-call raises BrowserDisconnectedError: in dev in 1.2 s ("reloaded"), in multi-worker prod after the 6.0 s grace period (documented). A closed tab raises the grace-period error after 6.0 s. Two tabs at once both work.
- [pass] callback= style and the docs' ViewportState demo ("1280 x 720") work.
- [pass] #7870: docs and community snippets still work (window.location, getElementById, localStorage, scrollTo, clipboard, var/function/let, token, getToken, refs, navigate, params, socket, addEvents+ReflexEvent, queueEvents, applyRestEvent, window.__reflex).
- [fail] #7870: 76 names in scope on 0.11.0 are gone, including env, Cookies, io, uploadFiles, eventLoop, the React hooks, and the `event` meaning (see ISSUES).
- [pass] base #7794 storage: with sessionStorage blocked, 0.12 shows one "Cannot connect to server: Failed to read the 'sessionStorage' property..." banner after 7 storage reads. 0.11.0 read storage 142 858 times and raised 154 470 unhandled rejections in 10 s.
- [skipped] base #7794 freeze: the call_script+callback, queued event and socket drop scenario (engine.close / disconnect / offline) did not freeze 0.11.0 either, so the positive control was not reproduced. 0.12 stays responsive and runs the callback and the queued event.
- [fail] blocked localStorage: "Application Error", because ThemeProvider throws SecurityError. This happens on 0.11.0 too.
- [anomaly] server warnings print the full client token: "Attempting to send delta to disconnected client '<token>'" (background write after the tab closed) and "Lock for token <token>_<state> was held too long". Forwarded to the sessions cluster.

## REVERIFIED
- (no registry IDs assigned to this cluster)

## ISSUES
- TITLE: rx.call_script scope lost 76 names and changed `event` (base #7870); documented only as a performance entry, not as a breaking change
  SEVERITY: low
  REGRESSION: yes
  REPRO: SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa. Copy DEST/sapp to a dir and start 0.12 dev: `$SB/bin/srv_start.sh $SB/envs/new <appdir> <log> http://localhost:3180/ -- run --frontend-port 3180 --backend-port 8180`. Then `cd DEST/scripts && $SB/envs/driver/bin/python t4_scope.py http://localhost:3180 /tmp/new.json`. Repeat with `$SB/envs/prev` (0.11.0) on 3181/8181 and diff (results/t4_scope_diff.txt). Minimal repro: `rx.button(on_click=rx.call_script("env.EVENT"))` or `rx.call_script("new Cookies().get('x')")` throws "ReferenceError: env is not defined" (or "Cookies is not defined") on 0.12; both worked on 0.11.0. `rx.call_script("event.name")` returned "_call_script" on 0.11.0; on 0.12 `event` is window.event (the socket MessageEvent), so it is undefined without any error.
  EVIDENCE: results/t4_scope_new_dev.json vs results/t4_scope_prev_dev.json: snippets `env.EVENT`, `getBackendURL(env.EVENT).href`, `new Cookies()`, `io`, `event_queue.length`, `useEffect`, `eventLoop`, `uploadFiles` give OK on 0.11.0 and ReferenceError on 0.12.0a1. The base CHANGELOG mentions it only under Performance ("names the module does not export, such as its imports, are no longer in scope").
- TITLE: Blocked localStorage crashes the whole app with "Application Error" (ThemeProvider SecurityError)
  SEVERITY: low
  REGRESSION: no
  REPRO: Start the app as above, then `cd DEST/scripts && $SB/envs/driver/bin/python t5_7794.py http://localhost:3180 storage /tmp/x`. This adds an init script whose window.localStorage/sessionStorage getters throw a SecurityError DOMException, as Chromium does when site data is blocked. The page renders "Application Error". Same on 0.11.0.
  EVIDENCE: Console "SecurityError: Failed to read the 'localStorage' property from 'Window': Access is denied for this document. The above error occurred in the <ThemeProvider> component". Screenshots: results/t5_new_dev_storage_blocked_localStorage_sessionStorage.png, results/t5_prev_dev_storage_blocked_localStorage_sessionStorage.png

## NOT_COVERED
A real third-party-iframe or cookie-blocking browser profile; blocking was emulated with an init script. Killing and restarting the backend process mid-stream; engine.close/socket.disconnect were used instead, and Chromium's set_offline does not drop websockets. Measuring leaks in the pending-request maps, which are not exported. Streams combined with @rx.memo, ComponentState, or client_state. A 0.11.0 baseline in prod with Redis. The "nested too deeply" message (3000 levels parsed fine) and the "frontend built for another version" message. The #7794 fixes for an unmounted app reconnecting and the IPv6 api_url.
