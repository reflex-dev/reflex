# S-1 / FINDING-008 fix probe (reflex branch claude/project-thread-6k5qdr)

Backend-only probe app (`thrapp.py`, app_name `thrapp`, `rxconfig.py` with `plugins=[]`), run with
`reflex run --backend-only --backend-port 8977`. Get a token with
`curl -c jar.txt -X POST $B/_reflex/session -H 'Content-Type: application/json' -d '{}'`, then
`curl [-b jar.txt] "$B/probe/variants?token=$T&how=route|thread|executor|to_thread[&system=1]"` and
`curl "$B/probe/lifespan?token=$T"`.

Results on the fix (2026-12-06):

| hop | no cookie | owner's cookie | system=1 |
|---|---|---|---|
| route | raises | ok | |
| plain threading.Thread + run_coroutine_threadsafe | raises | raises | ok |
| loop.run_in_executor + run_coroutine_threadsafe | raises | raises | ok |
| asyncio.to_thread + run_coroutine_threadsafe | raises | ok | |
| lifespan task | ok (SYSTEM) | | |

"raises" = `SessionAuthorizationError: No session authorizes this client token: the code runs outside any request or
event, such as in a plain thread or an executor, or its request has no valid session cookie. Pass the session that owns
the client token as session_token, or SessionToken.SYSTEM for trusted server-side work.`
On 0.12.0a1 the thread and executor rows returned ok (ran as SYSTEM).
