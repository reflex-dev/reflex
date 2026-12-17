#!/usr/bin/env bash
# usage: run.sh start <venv-name> <appdir> <label> <dev|prod> [VAR=val ...]   |   run.sh stop
# dev: frontend 3461 / backend 8461; prod: single port 3460 (+REFLEX_API_URL) with the loopback account stub on 8467.
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/enterprise
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH
cmd=$1; shift
if [ "$cmd" = stop ]; then
  [ -s $W/run/app.pgid ] && { $SB/bin/srv_stop.sh "$(cat $W/run/app.pgid)" >/dev/null 2>&1; rm -f $W/run/app.pgid; }
  [ -s $W/run/stub.pid ] && { kill -TERM -- -"$(cat $W/run/stub.pid)" 2>/dev/null; kill "$(cat $W/run/stub.pid)" 2>/dev/null; rm -f $W/run/stub.pid; }
  sleep 1; for p in 3460 3461 8461 8467; do lsof -t -iTCP:$p -sTCP:LISTEN 2>/dev/null | while read q; do echo "leftover listener on $p pid $q"; done; done
  exit 0
fi
VENV=$1; APP=$2; LABEL=$3; MODE=$4; shift 4
mkdir -p $W/run $W/logs
[ -s $W/run/app.pgid ] && { echo "server still running (pgid $(cat $W/run/app.pgid)); run.sh stop first"; exit 2; }
LOG=$W/logs/$LABEL.log
if [ "$MODE" = prod ]; then
  if ! curl -s --noproxy '*' -o /dev/null http://127.0.0.1:8467/; then
    QA_FIXTURE_TOKEN=qa-fixture-token QA_ACCOUNT_AUDIT=$W/run/account-stub.jsonl \
      /usr/bin/python3 -c 'import os,sys; os.setsid(); os.execv(sys.argv[1], sys.argv[1:])' $SB/envs/driver/bin/python -I $W/fx/account_stub.py > $W/logs/account-stub.log 2>&1 < /dev/null &
    echo $! > $W/run/stub.pid; sleep 1
  fi
  ENVV=(CI=true REFLEX_TELEMETRY_ENABLED=false REFLEX_ACCESS_TOKEN=qa-fixture-token REFLEX_CLOUD_BACKEND_URL=http://127.0.0.1:8467 REFLEX_API_URL=http://localhost:3460 "$@")
  ARGS=(run --env prod --frontend-port 3460 --backend-port 3460 --loglevel debug); URL=http://localhost:3460/
else
  ENVV=(CI=true REFLEX_TELEMETRY_ENABLED=false "$@")
  ARGS=(run --frontend-port 3461 --backend-port 8461 --loglevel debug); URL=http://localhost:3461/
fi
echo "[run.sh] venv=$VENV app=$APP mode=$MODE env=${ENVV[*]}"
out=$(env "${ENVV[@]}" $SB/bin/srv_start.sh $SB/envs/$VENV $APP $LOG $URL 480 -- "${ARGS[@]}"); rc=$?
echo "$out"; echo "$out" | sed -n 's/^PGID=//p' > $W/run/app.pgid
if [ $rc != 0 ]; then echo "START FAILED rc=$rc"; exit 1; fi
[ "$MODE" = dev ] && for i in $(seq 1 60); do [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' http://localhost:8461/ping)" = 200 ] && break; sleep 1; done
echo "ready"
