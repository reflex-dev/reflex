#!/bin/bash
# fx_rtt.sh <venv> <runs> : bootecho storm (Part S, 6+1 tabs) and syncstamp (/stamp 6 tabs + /same) at 100 ms RTT
# (latency proxy 50 ms each way on the backend port: app 3230/8230 dev, proxy 8231 -> 8230; REFLEX_API_URL=proxy)
. "$(dirname "$0")/../fx/scripts/env.sh"
V=$1; N=${2:-3}
O=$W/results/rtt; mkdir -p $O; cd $O
"$F/scripts/lproxy.sh" start 8231 8230 50
"$F/scripts/srv.sh" start rtt-st-$V $V dev "$F/src/bootecho" 3230 8230 REFLEX_API_URL=http://localhost:8231 > /dev/null || exit 1
$NP $DRV "$F/drivers/waitsrv.py" 400 http://localhost:3230/ http://localhost:8230/ping > /dev/null || { "$F/scripts/srv.sh" stop rtt-st-$V; exit 1; }
sleep 4
for i in $(seq 1 $N); do
  $NP timeout 240 $DRV "$F/drivers/sync_race.py" http://localhost:3230 storm_${V}_rtt_S_6_$i.json 2500 6 S 2>&1 | grep -E "^S:" | cut -c1-200
done
"$F/scripts/srv.sh" stop rtt-st-$V > /dev/null
$DRV "$F/scripts/summ_s.py" $O/storm_${V}_rtt_S_6_ | tail -$((N+1))
"$F/scripts/srv.sh" start rtt-ss-$V $V dev "$F/src/syncstamp" 3230 8230 REFLEX_API_URL=http://localhost:8231 > /dev/null || exit 1
$NP $DRV "$F/drivers/waitsrv.py" 500 http://localhost:3230/ http://localhost:8230/ping > /dev/null || { "$F/scripts/srv.sh" stop rtt-ss-$V; exit 1; }
sleep 4
for P in /stamp /same; do
  M=$N; [ $P = /same ] && M=1
  for i in $(seq 1 $M); do
    echo -n "$V rtt100 $P n=6 run $i: "
    $NP timeout 240 $DRV "$F/drivers/stamp_storm.py" http://localhost:3230 $P 6 stamp_${V}_rtt_$(echo $P | tr -d /)_6_$i.json 10 2>&1 | tail -1 | cut -c1-330
  done
done
"$F/scripts/srv.sh" stop rtt-ss-$V > /dev/null
"$F/scripts/lproxy.sh" stop 8231
