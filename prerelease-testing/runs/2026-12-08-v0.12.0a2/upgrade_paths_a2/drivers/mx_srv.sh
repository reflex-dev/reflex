#!/usr/bin/env bash
# mx_srv.sh start|stop : two backends on one Redis (8759) for the mixed-version test (upgrade_paths_a2).
#   start: 0.11.0 backend-only prod on 8741 (dir mx/be-prev) and 0.12.0a2 on 8742 (dir mx/be-a2), GRANIAN_WORKERS=1, shared key,
#          REFLEX_DEPLOY_URL=http://localhost:3741 (the proxy). Prints worker pids as --pidmap for mx_drive.py.
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; W=$SB2/apps/upgrade_paths_a2
KEY=qa-1111111111111111111111111111111111111111111111111111111111111111
TAG=${TAG:-mx}
case $1 in
  start)
    for spec in "prev 8741 be-prev" "new 8742 be-a2"; do set -- $spec
      REFLEX_REDIS_URL=redis://localhost:8759 REFLEX_SECRET_KEY=$KEY GRANIAN_WORKERS=1 REFLEX_DEPLOY_URL=http://localhost:3741 \
        $SB/bin/srv_start.sh $SB2/envs/$1 $W/mx/$3 $W/logs/$TAG-be-$1.log http://localhost:$2/ping -- run --env prod --backend-only --backend-port $2 --loglevel info \
        | tee /dev/stderr | sed -n 's/^PGID=//p' > $W/run/pgid.$2
    done
    m=""
    for spec in "8741 v0.11" "8742 a2"; do set -- $spec; g=$(cat $W/run/pgid.$1)
      for pid in $(pgrep -g $g); do m="$m$pid=$2,"; done; done
    echo "PIDMAP ${m%,}" ;;
  stop)
    for p in 8741 8742; do g=$(cat $W/run/pgid.$p 2>/dev/null) || continue; kill -TERM -- -$g 2>/dev/null; done; sleep 4
    for p in 8741 8742; do g=$(cat $W/run/pgid.$p 2>/dev/null) || continue; kill -9 -- -$g 2>/dev/null; done; echo stopped ;;
esac
