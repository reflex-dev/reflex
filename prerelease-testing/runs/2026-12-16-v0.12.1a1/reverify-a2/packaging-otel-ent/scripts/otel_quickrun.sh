#!/usr/bin/env bash
# usage: quickrun.sh <venv-name> <run-name> "<drive steps>" -- <extra reflex run args>   (env vars pass through)
# Starts receiver + dev app on 4182/9182, drives Chromium, Ctrl-C's the app, stops the receiver, summarizes.
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa/rv/pkgotelent/otel; V=$1; RN=$2; STEPS=$3; shift 3; [ "${1:-}" = "--" ] && shift
source $W/tools/otel_env.sh
[ -n "${QA_ENV_OVERRIDE:-}" ] && eval "$QA_ENV_OVERRIDE"  # e.g. 'unset OTEL_TRACES_EXPORTER'
R=$W/runs/$RN; rm -rf $R; mkdir -p $R
RP=$($W/tools/recv_start.sh $R | sed 's/RPGID=//')
if [ "${QA_PROD:-}" = 1 ]; then  # prod: one port (4183) serves frontend + backend
  export REFLEX_API_URL=http://localhost:4183; FURL=http://localhost:4183/; PURL=http://localhost:4183/ping
  OUT=$($SB/bin/srv_start.sh $SB/envs/$V $W/app $R/server.log $PURL 600 -- run --env prod --frontend-port 4183 --backend-port 4183 "$@")
else
  FURL=http://localhost:4182/; PURL=http://localhost:9182/ping
  OUT=$($SB/bin/srv_start.sh $SB/envs/$V $W/app $R/server.log $FURL 400 -- run --frontend-port 4182 --backend-port 9182 "$@")
fi
echo "$OUT"; PG=$(echo "$OUT" | sed -n 's/PGID=//p')
for i in $(seq 1 60); do curl --noproxy '*' -s -o /dev/null $PURL && break; sleep 1; done
(cd $W && $SB/envs/driver/bin/python tools/drive.py $FURL $R $STEPS > $R/drive.out 2>&1)
kill -INT -- -$PG; sleep 12; kill -0 -- -$PG 2>/dev/null && $SB/bin/srv_stop.sh $PG
sleep 1; kill -TERM -- -$RP
$SB/envs/otel-new/bin/python -I $W/tools/summarize.py $R > $R/summary.txt
