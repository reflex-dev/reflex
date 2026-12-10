CLUSTER: runtime_gaps_a2
SUMMARY: I filled four of the a1 runtime gaps on 0.12.0a2, all in prod. The #7776 linked-lock fix holds: an event on a
linked SharedState that a supersede cancels while it waits for its second linked lock leaves nothing locked. That holds
in prod with Redis and with the memory manager, and the 0.11.0 memory-manager control hangs permanently. supersedes=True
result streams settle without hanging, and 60 results over 5 tabs and 3 workers never crossed tabs. SIGKILL or SIGTERM
mid-stream rejects every open stream at once with a clear message, and the page recovers without a reload loop. One new
issue (since a1): when a background task that yields values is running, even a graceful restart gives that tab a new
client token and resets its state. One pre-existing issue: after a SIGKILL every tab the dead worker served loses its
state. Rollback, prod runs of the example apps, and prod render counts were not reached in the timebox.
ARTIFACTS: /home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a2/runtime_gaps_a2/
TESTS:
- [pass] #7776 linked-lock leak, prod+Redis (3 workers) and prod memory: the first call is cancelled while it holds ta and waits on tb. The second call and C3's ta-only inc finish 0.2 s after tb is released. Later events on both tokens take 3-14 ms. No `*_lock` key is left in Redis. The control (0.11.0, memory manager) hangs every later LockA event for good.
- [pass] #7907 / supersedes=True result streams, prod+Redis: superseded streams resolve with `cancelled=true` and no value (~305 ms), and the last call gets `ret-3`. A bg await of a run that finished first returns its value. A run superseded mid-run raises CancelledError. No unhandled rejections.
- [anomaly] supersedes burst (5 back-to-back sync calls, a2 + Redis): call #1's stream says `cancelled=true` with no value, yet its body ran and its state change was kept. It did not occur with the memory manager. Timing race seen in 1 run, not run on a1.
- [pass] 5 tabs (3 in one context) x 3 workers, prod+Redis: 4 rounds x (result stream, 5-value yield stream, bg-awaited rx.call_script) = 60 results, 0 delivered to another tab, and each tab's state lists only its own entries.
- [anomaly] SIGKILL of the tab's granian worker mid-stream: granian respawns it. The 3 open streams reject in <0.5 s with "Disconnected from the backend (transport close) before the event finished." The socket reconnects at once and there is no banner or reload loop. But the tab gets a new client token and empty state (ISSUE 2).
- [anomaly] SIGKILL of the whole process group, restart after 10 s: streams reject at once. The banner reads "Cannot connect to server: websocket error. Check if server is reachable at ws://localhost:3300/_event". The tab reconnects 5 s after the restart, with no reload loop, but has a new token and empty state (ISSUE 2). 0.11.0 behaves the same and also flashes "An error occurred. Contact the website administrator.".
- [fail] Graceful SIGTERM restart while a bg task that yields values is running: that tab gets a new token and its state resets (ISSUE 1). An idle tab, a 0.11-compatible bg loop with no yield, and a bg task awaiting call_script all keep their token and state.
- [pass] Graceful restart, idle tab: same token and counter on 0.11.0 and 0.12.0a2.
- [anomaly] granian/pyo3 panic on every SIGTERM shutdown (both 0.11.0 and 0.12): "thread 'tokio-rt-worker' panicked ... Cannot drop pointer into Python heap without the thread being attached". Shutdown still completes.
- [skipped] Item 5 upgrade rollback / mixed-version backends; item 6 prod runs of nba/upload/lorem-stream and tp_components; item 7 prod render counts (timebox).
REVERIFIED:
- #7776: fixed. Control: 0.11.0 prod with the memory manager hangs every later LockA event; on 0.11.0 with Redis the lock is freed at once by GC, so Redis is not a valid control. a2 memory and a2 Redis: no lock left held.
ISSUES:
- TITLE: A graceful restart while a background task that yields values is running leaves that tab's token record in Redis: the tab reconnects with a new client token and all its state is reset
  SEVERITY: medium
  REGRESSION: new-feature (since a1; yielding a value from a background handler is new in 0.12)
  REPRO: see NOTES.md "Graceful restart" table. Start Redis on 8339. Copy <DEST>/rtapp to $W/run-new. Run `$W/scripts/start_prod.sh new $W/run-new <log>` (prints PGID). Then `QA_ONLY=long $SB2/envs/driver/bin/python <DEST>/scripts/t_kill.py http://localhost:3300 out.json shots term-long "kill -TERM -- -<PGID>; for i in \$(seq 1 20); do kill -0 -- -<PGID> 2>/dev/null || break; sleep 0.5; done; kill -9 -- -<PGID> 2>/dev/null; true" "<DEST>/scripts/start_prod.sh new $W/run-new <log2> > <out> 2>&1"`.
  EVIDENCE: out/kill-term-long-new.json: P token 8bf0e5 -> 3fd2f9, ticks=4 -> ticks=0. Q (no bg task) keeps 05146d. Redis still holds `token_manager_socket_record_...8bf0e5` (old instance id, PTTL 3540963). a1: out/kill-term-long-a1.json shows the same. Controls on a2: QA_ONLY=script and QA_PLAIN=1 keep their tokens.
- TITLE: After a SIGKILLed backend worker (OOM kill, crash, docker kill), every tab it served reconnects with a new client token and loses its Redis-held state; orphaned token records stay for redis_token_expiration (1 h)
  SEVERITY: medium
  REGRESSION: no (pre-existing; 0.11.0 behaves the same)
  REPRO: same server, then `$SB2/envs/driver/bin/python <DEST>/scripts/t_kill.py http://localhost:3300 out.json shots worker` (kills the tab's worker). For a full kill, use mode `full` with "kill -9 -- -<PGID>" plus the restart command.
  EVIDENCE: out/kill-worker-prod-new.json (tok 5a434d -> 07a357, ticks 4 -> 0); out/kill-full-prod-new.json (9d7a2a -> f17165); 0.11.0: out/kill-worker-prod-prev.json, out/kill-full-prod-prev.json. Cause: RedisTokenManager.link_token_to_sid treats any existing record as a duplicate tab.
NOT_COVERED: Items 5, 6 and 7 were not run (timebox). #7776 raise and hammer variants were not run. The b1 anomaly was not run on a1 + Redis. Issue 1's regression status for bg tasks that yield events on 0.11.0 was not tested. A Firefox or WebKit run would add browsers whose websocket close and reconnect timing differs from Chromium's.
