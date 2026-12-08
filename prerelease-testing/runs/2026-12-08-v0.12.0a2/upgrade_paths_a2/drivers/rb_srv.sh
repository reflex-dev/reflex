#!/usr/bin/env bash
# rb_srv.sh <action> [args] : server control for the rollback test (upgrade_paths_a2).
#   start <venv> <appdir> <log>  : prod single port $PORT (default 3740) + Redis 8759, key, GRANIAN_WORKERS=${WORKERS:-2}; writes PGID to $W/run/pgid
#   stop                          : SIGTERM the group in $W/run/pgid, 15 s grace, then SIGKILL
#   pip <spec...>                 : python -m pip install into $RBVENV (the "user's" venv)
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; W=$SB2/apps/upgrade_paths_a2
RBVENV=${RBVENV:-$SB2/envs/upgrade_paths_a2-rb}
PORT=${PORT:-3740}
KEY=${QA_KEY:-qa-1111111111111111111111111111111111111111111111111111111111111111}
mkdir -p $W/run
case $1 in
  start)
    VENV=$2; APP=$3; LOG=$4
    out=$(cd $SB && REFLEX_REDIS_URL=${REDIS_URL:-redis://localhost:8759} REFLEX_SECRET_KEY=$KEY GRANIAN_WORKERS=${WORKERS:-2} \
      REFLEX_API_URL=http://localhost:$PORT $SB/bin/srv_start.sh $VENV $APP $LOG http://localhost:$PORT/ping -- \
      run --env prod --frontend-port $PORT --backend-port $PORT --loglevel info)
    echo "$out"; echo "$out" | sed -n 's/^PGID=//p' > $W/run/pgid.$PORT ;;
  stop)
    G=$(cat $W/run/pgid.$PORT); kill -TERM -- -$G 2>/dev/null
    for i in $(seq 1 30); do kill -0 -- -$G 2>/dev/null || break; sleep 0.5; done
    kill -9 -- -$G 2>/dev/null; echo "stopped $G" ;;
  pip)
    shift; (cd $SB && $RBVENV/bin/python -m pip install "$@" 2>&1 | tail -3)
    $RBVENV/bin/python -m pip freeze 2>/dev/null | grep -E '^reflex' | tr '\n' ' '; echo ;;
esac
