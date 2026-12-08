#!/usr/bin/env bash
# emb_srv.sh start <venv> <appdir> <log> <prod|dev> | stop
#   prod: single port 3744 (REFLEX_API_URL=http://localhost:3744, or $API_URL); dev: frontend 3746, backend 8746.
#   QA_CORS / QA_EMBED_ORIGIN pass through to rxconfig.py. Shared key, no Redis (disk state manager default).
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; W=$SB2/apps/upgrade_paths_a2
KEY=qa-2222222222222222222222222222222222222222222222222222222222222222
case $1 in
  start)
    VENV=$2; APP=$3; LOG=$4; MODE=$5
    if [ "$MODE" = prod ]; then
      out=$(REFLEX_SECRET_KEY=$KEY REFLEX_API_URL=${API_URL:-http://localhost:3744} GRANIAN_WORKERS=1 \
        $SB/bin/srv_start.sh $VENV $APP $LOG http://localhost:3744/ping -- run --env prod --frontend-port 3744 --backend-port 3744 --loglevel info)
    else
      out=$(REFLEX_SECRET_KEY=$KEY ${API_URL:+REFLEX_API_URL=$API_URL} \
        $SB/bin/srv_start.sh $VENV $APP $LOG http://localhost:3746/ -- run --env dev --frontend-port 3746 --backend-port 8746 --loglevel info)
    fi
    echo "$out" | tail -3; echo "$out" | sed -n 's/^PGID=//p' > $W/run/pgid.emb ;;
  stop)
    G=$(cat $W/run/pgid.emb); kill -TERM -- -$G 2>/dev/null
    for i in $(seq 1 20); do kill -0 -- -$G 2>/dev/null || break; sleep 0.5; done
    kill -9 -- -$G 2>/dev/null; echo "stopped $G" ;;
esac
