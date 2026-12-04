#!/usr/bin/env bash
# run_keys.sh <venv> <mode dev|prod> ; dev uses FE 3140/BE 8140, prod single port 3142.
# Rounds: setup KEY1 -> r1 restart KEY1 -> r2 restart "KEY2,KEY1" -> r3 restart KEY2 -> r4 restart no key -> r5 restart no key
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
V=$1; MODE=$2; APP=$SB/apps/sessions/sessapp; D=$SB/apps/sessions/drivers; L=$SB/apps/sessions/logs
CTRL=$SB/apps/sessions/out/keys-$(basename $V)-$MODE; rm -rf $CTRL; mkdir -p $CTRL
KEY1=qa-$(printf '1%.0s' {1..64}); KEY2=qa-$(printf '2%.0s' {1..64})
if [ $MODE = dev ]; then FP=3140; BP=8140; ARGS="--frontend-port 3140 --backend-port 8140"; URL=http://localhost:3140/
else FP=3142; BP=3142; ARGS="--env prod --frontend-port 3142 --backend-port 3142"; URL=http://localhost:3142/; export REFLEX_API_URL=http://localhost:3142; fi
start() { # $1 = key or "" ; $2 = log suffix
  if [ -n "$1" ]; then export REFLEX_SECRET_KEY="$1"; else unset REFLEX_SECRET_KEY; fi
  out=$($SB/bin/srv_start.sh $V $APP $L/keys-$(basename $V)-$MODE-$2.log $URL -- run $ARGS --loglevel debug); echo "$out" | tail -2
  PG=$(echo "$out" | sed -n 's/PGID=//p')
  for i in $(seq 1 60); do curl -s --noproxy '*' -o /dev/null -w '%{http_code}' http://localhost:$BP/ping | grep -q 200 && break; sleep 1; done
}
start "$KEY1" setup
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/envs/driver/bin/python $D/d5_restart.py $URL $CTRL 5 > $CTRL/driver.out 2>&1 &
DRV=$!
$D/wait_file.sh $CTRL/ready0 120 || exit 1
i=0
for spec in "$KEY1" "$KEY2,$KEY1" "$KEY2" "" ""; do
  i=$((i+1))
  $SB/bin/srv_stop.sh $PG; sleep 1
  start "$spec" r$i
  touch $CTRL/go$i
  $D/wait_file.sh $CTRL/res$i 90 || break
  echo "round $i key=$( [ -n "$spec" ] && echo "${spec//qa-1111111111111111111111111111111111111111111111111111111111111111/KEY1}" | sed 's/qa-2\{64\}/KEY2/' || echo none): $(cat $CTRL/res$i)"
done
wait $DRV
$SB/bin/srv_stop.sh $PG
