#!/usr/bin/env bash
# usage: demo.sh <venv> <demo dnd|mantine|map|highcharts|flow> <label>   (dev mode, ports 4181/9181)
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
export SB; W=$SB/apps/enterprise; G=$SB/rv/pkgotelent; V=$1; D=$2; L=$3
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$PATH
R=$G/runs/${D}_$V; rm -rf $R; mkdir -p $R; (cd $W/fxwork/grid/demos/$D && tar --exclude=.web --exclude=__pycache__ -cf - .) | (cd $R && tar -xf -)
OUT=$(CI=true $SB/bin/srv_start.sh $SB/envs/$V $R $G/out/demo_${D}_$L.log http://localhost:4181/ 400 -- run --frontend-port 4181 --backend-port 9181); echo "$OUT" | tail -1
PG=$(echo "$OUT" | sed -n 's/^PGID=//p'); echo $PG > $G/fxgrid/pids/current.pgid
sleep 8
O=$G/fxgrid/out/${D}_dev_$L
case $D in
  map) $SB/envs/driver/bin/python -I $G/fxgrid/scripts/smoke_routes.py http://localhost:4181 $O map-smoke $V / /fly-to-location /map-controls /vector-layers > $O-main.txt 2>&1;;
  *) $SB/envs/driver/bin/python -I $G/fxgrid/scripts/drive_$D.py http://localhost:4181 $O $V dev-$L > $O-main.txt 2>&1;;
esac
echo "$D $L: $(grep -c '^\[PASS\]' $O-main.txt) pass / $(grep -c '^\[FAIL\]' $O-main.txt) fail"; grep '^\[FAIL\]' $O-main.txt | cut -c1-220
echo "server tracebacks: $(grep -c Traceback $G/out/demo_${D}_$L.log)"
$SB/bin/srv_stop.sh $PG; sleep 2; rm -rf $R/.web
