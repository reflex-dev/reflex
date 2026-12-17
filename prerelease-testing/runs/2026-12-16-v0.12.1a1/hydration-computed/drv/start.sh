#!/usr/bin/env bash
# usage: start.sh <venv:new|prev> <appdir> <label> dev|prod <fport> <bport> [extra env assignments...]
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa; W=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa/apps/hydration-computed
V=$1; APP=$2; L=$3; M=$4; FP=$5; BP=$6; shift 6
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$HOME/.bun/bin:$PATH
export EXPECT_VENV=$V REFLEX_TELEMETRY_ENABLED=false
for kv in "$@"; do export "$kv"; done
if [ "$M" = prod ]; then
  export REFLEX_API_URL=http://localhost:$FP
  exec $SB/bin/srv_start.sh $SB/envs/$V $APP $W/logs/$L.log http://localhost:$FP/ 500 -- run --env prod --frontend-port $FP --backend-port $BP --loglevel debug
else
  exec $SB/bin/srv_start.sh $SB/envs/$V $APP $W/logs/$L.log http://localhost:$FP/ 500 -- run --frontend-port $FP --backend-port $BP --loglevel debug
fi
