#!/usr/bin/env bash
# g_020.sh VER : FINDING-020 loop count. Two --backend-only replicas with DIFFERENT keys (8462 key A, 8463 key B),
# REFLEX_DEPLOY_URL=http://localhost:3460, behind rr_proxy.py (strict per-request round robin) serving static/rr_VER.
# d_gate1.py: per-tab session POSTs / socket opens / tokens over an idle window, lost clicks, reload, nav, 2nd tab.
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
v=$1; KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})
redis-cli -p 8799 -n ${RDB[$v]} flushdb > /dev/null
for i in 1 2; do k=$KEYA; [ $i = 2 ] && k=$KEYB
  be_def rep${i}_$v $v $W/rep${i}_$v http://127.0.0.1:$((8461+i))/ping REFLEX_SECRET_KEY=$k REFLEX_DEPLOY_URL=http://localhost:3460 -- run --env prod --backend-only --backend-port $((8461+i))
  be_up rep${i}_$v 2>&1 | tail -1
done
out=$(APPDIR=$W $W/drivers/start_bg.sh $W/logs/rr_$v.log http://127.0.0.1:3460/ -- $SB/envs/replicas_a3-uv/bin/python -I $W/drivers/rr_proxy.py --port 3460 --host 127.0.0.1 --static $W/static/rr_$v --up http://127.0.0.1:8462 --up http://127.0.0.1:8463)
PX=$(echo "$out" | sed -n 's/^PGID=//p'); echo "proxy: $(echo "$out" | tail -1)"
for r in 1 2; do
  (cd $W/drivers && $NOPX $SB/envs/driver/bin/python d_gate1.py http://localhost:3460/ --idle ${IDLE:-60} --reloads $r > $W/out/G6_020_${v}_r$r.json 2>&1)
  echo "  reloads $r: $(head -c 1500 $W/out/G6_020_${v}_r$r.json | tr -s ' \n' ' ')"
done
$SB/bin/srv_stop.sh $PX > /dev/null; be_stop rep1_$v > /dev/null; be_stop rep2_$v > /dev/null
echo "  proxy log: $(grep -c 'POST /_reflex/session' $W/logs/rr_$v.log) session POSTs, $(grep -c 'WS .* open' $W/logs/rr_$v.log) socket opens"
