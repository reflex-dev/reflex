#!/usr/bin/env bash
# run_keys_a2.sh <venv> <label> : prod + Redis (8519 db 7) + GRANIAN_WORKERS=3 on single port 3466, app copy $W/k6-<label>.
# Rounds (one tab kept open, reload after each restart, d5_restart.py): setup KEY1 -> r1 KEY1 -> r2 "KEY2,KEY1"
#   -> r3 KEY2 -> r4 "KEY2,KEY1" (old key re-added after the reset) -> r5 no key -> r6 no key
set -u
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB/a2/apps/deploy_gaps_a2
V=$1; LBL=$2; APP=$W/k6-$LBL; D=$W/drivers; L=$W/logs
[ -d $APP ] || { mkdir -p $APP; cp -r $W/k6/* $APP/; }
CTRL=$W/out/keys-$LBL; rm -rf "${CTRL:?}"; mkdir -p $CTRL
KEY1=qa-$(printf '1%.0s' {1..64}); KEY2=qa-$(printf '2%.0s' {1..64})
export REFLEX_API_URL=http://localhost:3466 REFLEX_REDIS_URL=redis://localhost:8519/7 GRANIAN_WORKERS=3
redis-cli -p 8519 -n 7 flushdb > /dev/null
start() { # $1 = key or "" ; $2 = log suffix
  if [ -n "$1" ]; then export REFLEX_SECRET_KEY="$1"; else unset REFLEX_SECRET_KEY; fi
  out=$($SB/bin/srv_start.sh $V $APP $L/keys-$LBL-$2.log http://localhost:3466/ -- run --env prod --frontend-port 3466 --backend-port 3466 --loglevel info); echo "$out" | tail -1
  PG=$(echo "$out" | sed -n 's/PGID=//p')
  local j; for j in $(seq 1 60); do curl -s --noproxy '*' -o /dev/null -w '%{http_code}' http://localhost:3466/ping | grep -q 200 && break; sleep 1; done
}
start "$KEY1" setup
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $SB/a2/envs/driver/bin/python $D/d5_restart.py http://localhost:3466/ $CTRL 6 > $CTRL/driver.out 2>&1 &
DRV=$!
$D/wait_file.sh $CTRL/ready0 120 || exit 1
i=0
for spec in "$KEY1" "$KEY2,$KEY1" "$KEY2" "$KEY2,$KEY1" "" ""; do
  i=$((i+1))
  $SB/bin/srv_stop.sh $PG; sleep 1
  start "$spec" r$i
  touch $CTRL/go$i
  $D/wait_file.sh $CTRL/res$i 90 || break
  name=$(echo "${spec:-none}" | sed "s/$KEY1/KEY1/g; s/$KEY2/KEY2/g")
  echo "round $i key=$name: $(cat $CTRL/res$i | python3 -c 'import json,sys; d=json.load(sys.stdin); print({k: d[k] for k in ("count","expected_if_survived","token_same","cookie_changed")}, "posts", d["session_posts"][-3:], "console", [m[:90] for m in d["new_console"] if "Hey developer" not in m][:3])')"
  grep -h "Unrecognized\|REFLEX_SECRET_KEY is not set" $L/keys-$LBL-r$i.log | sort | uniq -c | sed 's/^/    log: /'
done
wait $DRV
$SB/bin/srv_stop.sh $PG
