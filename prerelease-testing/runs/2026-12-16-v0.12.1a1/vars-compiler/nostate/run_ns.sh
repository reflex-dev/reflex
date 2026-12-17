#!/bin/bash
# usage: run_ns.sh <venv> [--env prod] -- <scenario...>
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
V=$1; shift; EXTRA=""; [ "$1" = "prod" ] && { EXTRA=prod; shift; }
cd "$(dirname "$0")"; mkdir -p out
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=$V
for s in "$@"; do
  if [ -n "$EXTRA" ]; then export REFLEX_ENV_MODE=prod; fi
  SCENARIO=$s $SB/envs/$V/bin/reflex compile --no-rich > out/$V-$s$EXTRA.log 2>&1; rc=$?
  echo "$s$EXTRA rc=$rc | $(grep -E "Error|error:" out/$V-$s$EXTRA.log | tail -1 | cut -c1-250)"
done
