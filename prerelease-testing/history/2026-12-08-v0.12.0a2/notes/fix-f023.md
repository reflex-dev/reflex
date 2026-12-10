# FINDING-023 fix evidence (branch claude/project-thread-rw4bsj, off main 9863851)

Fix: on interpreters where threads inherit context (sys.flags.thread_inherit_context),
reflex_base/event/context.py replaces threading.Thread.start so a new thread inherits
every contextvar except the EventContext. Threads and executor workers have no session
on every build; asyncio.to_thread and explicit copy_context() keep it.

- f023-py314t-prod-unfixed.txt: QA sessapp (sessions_a2/apps/sessapp, assert line removed),
  CPython 3.14.6t, `reflex run --env prod --backend-only --backend-port 3900`, GRANIAN_WORKERS=1,
  on main without the fix: lifespan to_thread first, then executor for B's token without a cookie
  -> ok:true (bypass reproduces).
- f023-py314t-prod-fixed.txt: same server with the fix: every executor / plain thread / lifespan
  thread / pool pass=none case raises "No session authorizes this client token"; to_thread,
  thread_ctxcopy, create_task with cookie, lifespan direct/create_task/to_thread, pool
  pass=session|system still work. Matches the a2 CPython 3.12 results.
- repro.py: in-process app-level matrix; run with `-X thread_inherit_context=0|1` on 3.14 or
  plainly on 3.14t. Before the fix the =1 run returns ok for every case; after, =0 and =1 match.
