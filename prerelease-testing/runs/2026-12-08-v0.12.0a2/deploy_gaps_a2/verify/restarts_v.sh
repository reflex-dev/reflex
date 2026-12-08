#!/usr/bin/env bash
# restarts_v.sh <venv> <appdir> <label> <n> <secs> <workers> : start `uvicorn --factory --workers W` (REFLEX_ENV_MODE=prod) n times in an
# already-exported app dir on port 9009; per start report worker deaths / tracebacks / lockfile errors and reflex.lock md5.
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB/a2/apps/verify_deploy_gaps_a2
VENV=$1; D=$2; L=$3; N=$4; SECS=$5; WK=$6
cd $D || exit 2
for i in $(seq 1 $N); do
  LOG=$W/logs/restarts-$L-$i.log
  curl -s --noproxy '*' -m 2 -o /dev/null http://127.0.0.1:9009/ping && { echo "PORT 9009 BUSY"; exit 1; }
  REFLEX_TELEMETRY_ENABLED=false REFLEX_ENV_MODE=prod REFLEX_REDIS_URL=redis://localhost:9019/8 REFLEX_SECRET_KEY=qa-$(printf 'a%.0s' {1..64}) \
    setsid $VENV/bin/uvicorn --factory --workers $WK --host 127.0.0.1 --port 9009 sessapp.sessapp:app > $LOG 2>&1 < /dev/null &
  PG=$!; sleep $SECS
  P=$(curl -s --noproxy '*' -m 3 -o /dev/null -w '%{http_code}' http://127.0.0.1:9009/ping)
  kill -- -$PG; sleep 3; kill -9 -- -$PG 2>/dev/null
  echo "start $i: ping $P deaths $(grep -c 'died' $LOG) tracebacks $(grep -c Traceback $LOG) lockfile $(grep -c 'persisted lockfile' $LOG) errs: $(grep -h -oE '^[A-Za-z]+Error: .{0,80}' $LOG | sort | uniq -c | tr '\n' ';')  lock: $(md5sum reflex.lock/bun.lock .web/bun.lock 2>/dev/null | awk '{print $1}' | tr '\n' ' ') sizes: $(stat -c %s reflex.lock/bun.lock .web/bun.lock 2>/dev/null | tr '\n' ' ')"
done
