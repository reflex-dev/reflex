#!/usr/bin/env bash
# verifier copy of the reporter's start_prod.sh: ports 3940 / Redis 8959, own work dir.
# usage: [QA_NO_REDIS=1] start_prod.sh <venv-name: new|prev|ctrl-0.12.0a1> <appdir> <log> [port=3940] [workers=3]
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
W=$SB/a2/apps/verify_runtime_gaps_a2
V=$1; APP=$2; LOG=$3; P=${4:-3940}; WK=${5:-3}
if [ -n "${QA_NO_REDIS:-}" ]; then SM=REFLEX_STATE_MANAGER_MODE=memory; else SM=REFLEX_REDIS_URL=redis://localhost:8959; fi
cd $SB && env XDG_CONFIG_HOME=$W/xdg QA_EXPECT_VENV=$V GRANIAN_WORKERS=$WK $SM \
  REFLEX_API_URL=http://localhost:$P REFLEX_SECRET_KEY=qa-0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef \
  $SB/bin/srv_start.sh $SB/a2/envs/$V $APP $LOG http://localhost:$P/ -- run --env prod --frontend-port $P --backend-port $P --loglevel debug
