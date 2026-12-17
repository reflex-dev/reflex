#!/bin/bash
# fx_rtt_prodredis.sh <venv> <runs>: prod + Redis (redis on 8239 must be running), app 3232, latency proxy 3233 -> 3232 (50 ms
# each way, REFLEX_API_URL=proxy, drivers -> 3233): syncstamp /stamp x runs + /same, then vhsync Playwright restore 7 + click.
. "$(dirname "$0")/../fx/scripts/env.sh"
V=$1; N=${2:-3}
O=$W/results/rtt; mkdir -p $O; cd $O
"$F/scripts/lproxy.sh" start 3233 3232 50
"$F/scripts/srv.sh" start rttp-ss-$V $V prod "$F/src/syncstamp" 3232 3232 REFLEX_API_URL=http://localhost:3233 REFLEX_REDIS_URL=redis://localhost:8239 > /dev/null || exit 1
$NP $DRV "$F/drivers/waitsrv.py" 500 http://localhost:3232/ http://localhost:3232/ping > /dev/null || { "$F/scripts/srv.sh" stop rttp-ss-$V; exit 1; }
sleep 5
for P in /stamp /same; do
  M=$N; [ $P = /same ] && M=1
  for i in $(seq 1 $M); do
    echo -n "$V prodredis rtt100 $P n=6 run $i: "
    $NP timeout 240 $DRV "$F/drivers/stamp_storm.py" http://localhost:3233 $P 6 stampp_${V}_$(echo $P | tr -d /)_6_$i.json 10 2>&1 | tail -1 | cut -c1-330
  done
done
"$F/scripts/srv.sh" stop rttp-ss-$V > /dev/null
"$F/scripts/srv.sh" start rttp-vh-$V $V prod "$F/src/vhsync" 3232 3232 REFLEX_API_URL=http://localhost:3233 REFLEX_REDIS_URL=redis://localhost:8239 > /dev/null || exit 1
$NP $DRV "$F/drivers/waitsrv.py" 500 http://localhost:3232/ http://localhost:3232/ping > /dev/null || { "$F/scripts/srv.sh" stop rttp-vh-$V; exit 1; }
sleep 5
"$F/vh/scripts/vrun.sh" "${V}prodredis_rtt100_restore7_st300_1click" "$N" 3233 restore 7 --stagger 300 --clicks pick-red@200 --observe 10
"$F/vh/scripts/vrun.sh" "${V}prodredis_rtt100_docs6" 2 3233 docs 6 --observe 10
"$F/scripts/srv.sh" stop rttp-vh-$V > /dev/null
"$F/scripts/lproxy.sh" stop 3233
