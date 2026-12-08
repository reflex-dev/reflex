#!/usr/bin/env bash
# usage: f008_curl.sh <backend base url>   -- FINDING-008 / #8141 probes against the sessapp API routes
B=$1
T=$(curl -s --noproxy '*' -X POST $B/_reflex/session -H 'Content-Type: application/json' -d '{}' -c ${JAR:-/tmp/f008.jar} | sed 's/.*"client_token":"\([^"]*\)".*/\1/')
echo "token=${T:0:12}..."
echo "poke_raw (request, no cookie):  $(curl -s --noproxy '*' "$B/api/poke_raw?token=$T")"
echo "poke_raw (request, WITH cookie): $(curl -s --noproxy '*' -b ${JAR:-/tmp/f008.jar} "$B/api/poke_raw?token=$T")"
curl -s --noproxy '*' -X POST "$B/api/webhook?token=$T" >/dev/null; sleep 2
echo "webhook thread default:   $(curl -s --noproxy '*' "$B/api/result?key=${T:0:8}-default")"
curl -s --noproxy '*' -X POST "$B/api/webhook?token=$T&mode=system" >/dev/null; sleep 2
echo "webhook thread system:    $(curl -s --noproxy '*' "$B/api/result?key=${T:0:8}-system")"
for how in create_task to_thread thread_ctxcopy executor thread call_soon_threadsafe_from_thread; do
  echo "variants $how (no cookie):   $(curl -s --noproxy '*' "$B/api/variants?token=$T&how=$how")"
  echo "variants $how (WITH cookie): $(curl -s --noproxy '*' -b ${JAR:-/tmp/f008.jar} "$B/api/variants?token=$T&how=$how")"
done
echo "starlette api_transformer lifespan task: $(curl -s --noproxy "*" "$B/api/st_lifespan?token=$T")"
for how in direct create_task to_thread thread; do
  echo "lifespan $how: $(curl -s --noproxy '*' "$B/api/lifespan?token=$T&how=$how")"
done
for pass in none session system; do
  echo "pool pass=$pass (WITH cookie): $(curl -s --noproxy '*' -b ${JAR:-/tmp/f008.jar} "$B/api/pool?token=$T&pass=$pass")"
done
echo "ctxinfo (WITH cookie): $(curl -s --noproxy '*' -b ${JAR:-/tmp/f008.jar} "$B/api/ctxinfo")"
echo "ctxinfo (no cookie):   $(curl -s --noproxy '*' "$B/api/ctxinfo")"
echo "guide_example SYSTEM:  $(curl -s --noproxy '*' "$B/api/guide_example?client_token=$T")"
