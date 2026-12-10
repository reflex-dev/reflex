#!/usr/bin/env bash
# g_020.sh VER : FINDING-020 loop count. Two --backend-only replicas with DIFFERENT keys (8762 key A, 8763 key B),
# REFLEX_DEPLOY_URL=http://localhost:3760, behind rr_proxy.py (strict per-request round robin) serving static/rr_VER.
# d_gate1.py: per-tab session POSTs / socket opens / tokens over an idle window, lost clicks, reload, nav, 2nd tab.
source "$(dirname "$0")/../lib.sh"
v=$1; KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})
redis-cli -p 8799 -n ${RDB[$v]} flushdb > /dev/null
for i in 1 2; do k=$KEYA; [ $i = 2 ] && k=$KEYB
  be_def rep${i}_$v $v $W/rep${i}_$v http://127.0.0.1:$((8761+i))/ping REFLEX_SECRET_KEY=$k REFLEX_DEPLOY_URL=http://localhost:3760 -- run --env prod --backend-only --backend-port $((8761+i))
  be_up rep${i}_$v 2>&1 | tail -1
done
rr_up rr_$v $v
for r in 1 2; do
  (cd $W/drivers && $NOPX $SB/envs/driver/bin/python d_gate1.py http://localhost:3760/ --idle ${IDLE:-60} --reloads $r > $W/out/G6_020_${v}_r$r.json 2>&1)
  echo "  reloads $r: $(head -c 1500 $W/out/G6_020_${v}_r$r.json | tr -s ' \n' ' ')"
done
rr_down rr_$v > /dev/null; be_stop rep1_$v > /dev/null; be_stop rep2_$v > /dev/null
echo "  proxy log: $(grep -c 'POST /_reflex/session' $W/logs/rr_$v.log) session POSTs, $(grep -c 'WS .* open' $W/logs/rr_$v.log) socket opens"
