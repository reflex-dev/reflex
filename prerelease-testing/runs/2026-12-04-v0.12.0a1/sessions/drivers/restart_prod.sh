#!/usr/bin/env bash
# restart_prod.sh <venv> <oldpgid|-> <logname> [KEY]  -> restarts prod+Redis(8159) 3 workers on :3142, prints new PGID line
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
V=$1; OLD=$2; LOGN=$3; KEY=${4:-}
[ "$OLD" != "-" ] && $SB/bin/srv_stop.sh $OLD
sleep 1
if [ -n "$KEY" ]; then export REFLEX_SECRET_KEY="$KEY"; else unset REFLEX_SECRET_KEY; fi
cd $SB/apps/sessions/sessapp
REFLEX_REDIS_URL=redis://localhost:8159 REFLEX_API_URL=http://localhost:3142 GRANIAN_WORKERS=${GRANIAN_WORKERS:-3} \
  $SB/bin/srv_start.sh $V $SB/apps/sessions/sessapp $SB/apps/sessions/logs/$LOGN.log http://localhost:3142/ -- run --env prod --frontend-port 3142 --backend-port 3142 --loglevel debug
for i in $(seq 1 30); do curl -s --noproxy '*' -o /dev/null -w '%{http_code}' http://localhost:3142/ping | grep -q 200 && break; sleep 1; done
grep -n "SECRET_KEY\|Unrecognized" $SB/apps/sessions/logs/$LOGN.log | head -3
