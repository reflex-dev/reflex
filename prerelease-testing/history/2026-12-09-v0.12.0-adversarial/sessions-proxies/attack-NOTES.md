# attack lane NOTES (0.12.0a4 sessions)
Env: backend 8900 (default), 8901 cors=["*"], 8902 cors=[explicit], 8903 cors=[], all --single-port prod on 127.0.0.64.
nginx app.corp.test(+siblings) https/http, evil.corp.test sibling (same-site). key.txt = REFLEX_SECRET_KEY.

CONFIRMED:
1. plain-HTTP cookie-tossing DoS (MEDIUM/LOW, plain-http only, regression vs 0.11.0).
   repro: plainhttp.js — sibling evil.corp.test sets `reflex_session_<hash>=junk; domain=corp.test`;
   app sees 2 plain cookies -> len!=1 -> session None every reload -> state reset(count 0), new token, uploads 403.
   Verified upload 200 (single cookie) vs 403 (duplicate) in python.
HELD UP:
 - default & cors=[]/explicit: all cross-origin ws/fetch/upload from evil refused (403/CORS). fixation prevented.
 - fresh-victim fixation PREVENTED (fixate2.js): victim gets fresh session_token, not attacker's.
 - JWT codec: alg=none/wrong-key/unknown-kid/cross-app-audience/use-flag/oversized all rejected.
 - cookie-bearing socket emits no exchange cred; endpoint robustness (GET/HEAD/OPTIONS/navigate/garbage) ok.
 - exchange replay needs trusted Origin; non-browser forging Origin==Host can mint cookie from a leaked 60s cred (by design).
 - no client-token leakage in reflex logs/access log (harness query-string hits were mine).
 - cors=["*"]: ws origin check disabled + credentialed CORS to any origin, BUT partitioned cookie not sent cross-site
   and victim client_token not obtainable cross-origin, so no victim-state access without knowing the token.
