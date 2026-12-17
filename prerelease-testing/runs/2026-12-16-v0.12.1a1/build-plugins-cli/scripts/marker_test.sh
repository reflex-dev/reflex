#!/usr/bin/env bash
# usage: marker_test.sh <venv-name> <appdir> <port> <backend-port>
# full prod run (writes .web/backend/stateful_pages.json), then BPC_DROP_META=1 `reflex run --env prod --backend-only`.
source "$(dirname "$0")/env.sh"; v=$1; A=$2; P=$3; BP=$4; cd $A
REFLEX_API_URL=http://localhost:$P $SB/bin/srv_start.sh $SB/envs/$v $A $W/logs/marker_full_$v.log http://localhost:$P/ping 300 -- run --env prod --frontend-port $P --backend-port $P > $W/logs/start.txt; $SB/bin/srv_stop.sh $(grep PGID $W/logs/start.txt | cut -d= -f2) >/dev/null
echo "== $v marker after full run: $(cat .web/backend/stateful_pages.json)"
BPC_DROP_META=1 $SB/bin/srv_start.sh $SB/envs/$v $A $W/logs/marker_backendonly_$v.log http://localhost:$BP/ping 90 -- run --env prod --backend-only --backend-port $BP > $W/logs/start.txt; tail -1 $W/logs/start.txt; PG=$(grep PGID $W/logs/start.txt | cut -d= -f2)
curl -s -o /dev/null -w "$v ping %{http_code}\n" --max-time 3 --noproxy '*' localhost:$BP/ping
$SB/bin/srv_stop.sh $PG >/dev/null
echo "$v marker after backend-only: $(cat .web/backend/stateful_pages.json 2>&1)"
grep -n "KeyError\|Traceback" $W/logs/marker_backendonly_$v.log | cut -c1-200 | head -5; grep -B2 -A2 "KeyError" $W/logs/marker_backendonly_$v.log | tail -4 | cut -c1-200
