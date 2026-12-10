#!/usr/bin/env bash
# VERIFIER bypass probe for #8170 (FRESH server): a stdlib queue-based worker pool (multiprocessing.pool.ThreadPool, whose
# DummyProcess.start calls threading.Thread.start) created lazily inside session A's request, then reused by session B / no cookie;
# plus run_in_executor on a ThreadPoolExecutor whose worker was created at import time.
# usage: vbypass.sh <backend base url>   (jars in $JD)
B=$1; JD=${JD:-./jars}; mkdir -p "$JD"
c(){ curl -s --noproxy '*' --max-time 15 "$@"; echo; }
mk(){ curl -s --noproxy '*' -X POST "$B/_reflex/session" -H 'Content-Type: application/json' -d '{}' -c "$1" | sed 's/.*"client_token":"\([^"]*\)".*/\1/'; }
TA=$(mk "$JD/jA"); TB=$(mk "$JD/jB")
echo "TA=${TA:0:10}.. TB=${TB:0:10}.."
echo "start_impl: $(c "$B/api/a3probe?how=start_impl")"
echo "v1 mp_pool token=A cookie=A (pool + workers created in A's request): $(c -b "$JD/jA" "$B/api/vbypass?token=$TA&how=mp_pool")"
echo "v2 mp_pool token=A cookie=B (B writes A's state):                   $(c -b "$JD/jB" "$B/api/vbypass?token=$TA&how=mp_pool")"
echo "v3 mp_pool token=A NO cookie:                                       $(c "$B/api/vbypass?token=$TA&how=mp_pool")"
echo "v4 mp_ctx cookie=B (what the pool worker sees):                     $(c -b "$JD/jB" "$B/api/vbypass?how=mp_ctx")"
echo "v5 warm_executor token=A cookie=A (worker made at import):          $(c -b "$JD/jA" "$B/api/vbypass?token=$TA&how=warm_executor")"
echo "v6 warm_executor token=A NO cookie:                                 $(c "$B/api/vbypass?token=$TA&how=warm_executor")"
echo "v7 ctrl direct poke_raw token=A cookie=B:                           $(c -b "$JD/jB" "$B/api/poke_raw?token=$TA")"
echo "v8 ctrl direct poke token=A cookie=A:                               $(c -b "$JD/jA" "$B/api/poke?token=$TA")"
