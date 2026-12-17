#!/bin/bash
# usage: run_routes.sh <venv-name> <scenario...>; prints scenario: rc + last error line
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
V=$1; shift
cd "$(dirname "$0")"
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=$V
mkdir -p out/$V
for s in "$@"; do
  rm -rf .web
  SCENARIO=$s $SB/envs/$V/bin/reflex compile --no-rich > out/$V/$s.log 2>&1; rc=$?
  routes=$(ls .web/app/routes 2>/dev/null | tr '\n' ' ')
  err=$(grep -E "Error|error" out/$V/$s.log | tail -1)
  echo "$s rc=$rc | $err | routes: $routes"
done
