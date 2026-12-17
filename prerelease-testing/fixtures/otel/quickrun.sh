#!/usr/bin/env bash
# quickrun.sh <venv-name> <run-name> "<drive steps>" [-- <extra reflex run args>]   (env vars pass through)
# Copies app/ to $W/app (keeping .web), starts the OTLP receiver ($QA_OTLP_PORT) and the app in dev ($FP/$BP; QA_PROD=1:
# prod on the single port $PP), drives Chromium (tools/drive.py; steps: ping warn boom start_job deliver split doomed
# small big), sends SIGINT to the app's process group (Ctrl-C), stops the receiver and writes $W/runs/<run>/summary.txt
# (tools/summarize.py) next to server.log, drive.out and browser.json. Postgres must be up (pg.sh start).
# QA_ENV_OVERRIDE='unset OTEL_TRACES_EXPORTER' (eval'd after otel_env.sh) changes the exporter set.
set -u; . "$(dirname "$0")/lib.sh"
V=$1; RN=$2; STEPS=$3; shift 3; [ "${1:-}" = "--" ] && shift
mkdir -p $W/app && (cd $FX/app && tar --exclude=.web --exclude=__pycache__ -cf - .) | (cd $W/app && tar -xf -)
rm -rf $W/tools && cp -R $FX/tools $W/tools
. $W/tools/otel_env.sh
[ -n "${QA_ENV_OVERRIDE:-}" ] && eval "$QA_ENV_OVERRIDE"
R=$W/runs/$RN; rm -rf $R; mkdir -p $R
"${PY3:-python3}" -c 'import os,sys; os.setsid(); os.execv(sys.argv[1], sys.argv[1:])' $RECV -I $W/tools/otlp_receiver.py $QA_OTLP_PORT $R > $R/receiver.log 2>&1 < /dev/null &
RP=$!
if [ "${QA_PROD:-}" = 1 ]; then
  export REFLEX_API_URL=http://localhost:$PP; FURL=http://localhost:$PP/; PURL=http://localhost:$PP/ping
  OUT=$(EXPECT_VENV=$V $BIN/srv_start.sh $SB/envs/$V $W/app $R/server.log $PURL 600 -- run --env prod --frontend-port $PP --backend-port $PP "$@")
else
  FURL=http://localhost:$FP/; PURL=http://localhost:$BP/ping
  OUT=$(EXPECT_VENV=$V $BIN/srv_start.sh $SB/envs/$V $W/app $R/server.log $FURL 400 -- run --frontend-port $FP --backend-port $BP "$@")
fi
echo "$OUT" | tail -1; PG=$(echo "$OUT" | sed -n 's/^PGID=//p')
for i in $(seq 1 60); do curl --noproxy '*' -s -o /dev/null $PURL && break; sleep 1; done
(cd $W && $NP $DPY -I tools/drive.py $FURL $R $STEPS > $R/drive.out 2>&1)
kill -INT -- -$PG 2>/dev/null; sleep 12; kill -0 -- -$PG 2>/dev/null && $BIN/srv_stop.sh $PG
sleep 1; kill -TERM -- -$RP 2>/dev/null
$RECV -I $W/tools/summarize.py $R > $R/summary.txt
echo "$R: $(grep -c . $R/summary.txt) summary lines; server warnings: $(grep -c '^Warning' $R/server.log)"
