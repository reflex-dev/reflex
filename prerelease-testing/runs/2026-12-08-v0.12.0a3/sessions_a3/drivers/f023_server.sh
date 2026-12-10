#!/usr/bin/env bash
# FINDING-023 / #8170 server-level probes against the sessapp API routes (fresh server per scenario).
# usage: f023_server.sh <backend base url> lifespan_first|a_first   (jars in $JD, default ./jars)
# lifespan_first: the default executor's first worker is created by a lifespan asyncio.to_thread (fix-f023 sequence + a2 VERIFICATION).
# a_first:        the default executor's first worker is created inside session A's request; then the #8170 attack list.
B=$1; SC=$2; JD=${JD:-./jars}; mkdir -p "$JD"
c(){ curl -s --noproxy '*' --max-time 15 "$@"; echo; }
mk(){ curl -s --noproxy '*' -X POST "$B/_reflex/session" -H 'Content-Type: application/json' -d '{}' -c "$1" | sed 's/.*"client_token":"\([^"]*\)".*/\1/'; }
TA=$(mk "$JD/jA"); TB=$(mk "$JD/jB")
echo "scenario=$SC TA=${TA:0:10}.. TB=${TB:0:10}.."
echo "start_impl: $(c "$B/api/a3probe?how=start_impl")"
if [ "$SC" = lifespan_first ]; then
  echo "1 lifespan to_thread token=A:       $(c "$B/api/lifespan?token=$TA&how=to_thread")"
  echo "2 executor token=B NO cookie:       $(c "$B/api/variants?token=$TB&how=executor")"
  echo "3 executor token=B cookie=A:        $(c -b "$JD/jA" "$B/api/variants?token=$TB&how=executor")"
  echo "4 executor token=A cookie=A:        $(c -b "$JD/jA" "$B/api/variants?token=$TA&how=executor")"
  echo "5 executor token=A cookie=B:        $(c -b "$JD/jB" "$B/api/variants?token=$TA&how=executor")"
  echo "6 ctrl poke_raw token=B NO cookie:  $(c "$B/api/poke_raw?token=$TB")"
  echo "7 thread token=A cookie=A:          $(c -b "$JD/jA" "$B/api/variants?token=$TA&how=thread")"
  echo "8 thread_ctxcopy token=A cookie=A:  $(c -b "$JD/jA" "$B/api/variants?token=$TA&how=thread_ctxcopy")"
  echo "9 to_thread token=A cookie=A:       $(c -b "$JD/jA" "$B/api/variants?token=$TA&how=to_thread")"
  echo "10 create_task token=A cookie=A:    $(c -b "$JD/jA" "$B/api/variants?token=$TA&how=create_task")"
  echo "11 lifespan direct token=A:         $(c "$B/api/lifespan?token=$TA&how=direct")"
  echo "12 lifespan create_task token=A:    $(c "$B/api/lifespan?token=$TA&how=create_task")"
  echo "13 lifespan thread token=A:         $(c "$B/api/lifespan?token=$TA&how=thread")"
  echo "14 pool pass=none cookie=A:         $(c -b "$JD/jA" "$B/api/pool?token=$TA&pass=none")"
  echo "15 pool pass=session cookie=A:      $(c -b "$JD/jA" "$B/api/pool?token=$TA&pass=session")"
  echo "16 pool pass=system NO cookie:      $(c "$B/api/pool?token=$TA&pass=system")"
  echo "17 direct poke token=A cookie=A:    $(c -b "$JD/jA" "$B/api/poke?token=$TA")"
  echo "18 call_soon_threadsafe A/A:        $(c -b "$JD/jA" "$B/api/variants?token=$TA&how=call_soon_threadsafe_from_thread")"
  c -X POST "$B/api/webhook?token=$TA" >/dev/null; sleep 2
  echo "19 webhook thread default:          $(c "$B/api/result?key=${TA:0:8}-default" | cut -c1-200)"
  echo "20 ctrl direct poke token=A cookie=B: $(c -b "$JD/jB" "$B/api/poke_raw?token=$TA")"
else
  echo "a1 executor token=A cookie=A (creates worker): $(c -b "$JD/jA" "$B/api/variants?token=$TA&how=executor")"
  echo "a2 executor token=A NO cookie:      $(c "$B/api/variants?token=$TA&how=executor")"
  echo "a3 executor token=A cookie=B:       $(c -b "$JD/jB" "$B/api/variants?token=$TA&how=executor")"
  echo "a4 ctrl direct token=A cookie=B:    $(c -b "$JD/jB" "$B/api/poke_raw?token=$TA")"
  for how in timer nested_thread call_soon_nested nested_in_ctx_param; do
    echo "a5 $how token=A cookie=A:  $(c -b "$JD/jA" "$B/api/a3probe?token=$TA&how=$how")"
  done
  echo "a6 shared_pool token=A cookie=A (creates worker): $(c -b "$JD/jA" "$B/api/a3probe?token=$TA&how=shared_pool")"
  echo "a6 shared_pool token=A cookie=B:    $(c -b "$JD/jB" "$B/api/a3probe?token=$TA&how=shared_pool")"
  echo "a6 shared_pool token=A NO cookie:   $(c "$B/api/a3probe?token=$TA&how=shared_pool")"
  for how in to_thread thread_ctx_param anyio; do
    echo "a7 $how token=A cookie=A (keep own): $(c -b "$JD/jA" "$B/api/a3probe?token=$TA&how=$how")"
    echo "a7 $how token=A cookie=B (other):    $(c -b "$JD/jB" "$B/api/a3probe?token=$TA&how=$how")"
    echo "a7 $how token=B cookie=B (keep own): $(c -b "$JD/jB" "$B/api/a3probe?token=$TB&how=$how")"
  done
  echo "a8 sync_route token=A cookie=A:     $(c -b "$JD/jA" "$B/api/sync_route?token=$TA")"
  echo "a8 sync_route token=A cookie=B:     $(c -b "$JD/jB" "$B/api/sync_route?token=$TA")"
  for how in ctx_here ctx ctx_timer ctx_nested ctx_to_thread ctx_pool; do
    echo "a9 $how cookie=A rid=rid-A: $(c -b "$JD/jA" "$B/api/a3probe?how=$how&rid=rid-A")"
  done
  echo "a9 ctx_pool cookie=B rid=rid-B:  $(c -b "$JD/jB" "$B/api/a3probe?how=ctx_pool&rid=rid-B")"
  echo "a10 lifespan to_thread token=A (after): $(c "$B/api/lifespan?token=$TA&how=to_thread")"
  echo "a11 executor token=B NO cookie (after lifespan to_thread): $(c "$B/api/variants?token=$TB&how=executor")"
fi
