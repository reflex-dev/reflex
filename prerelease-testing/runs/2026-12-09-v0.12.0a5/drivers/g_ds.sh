#!/usr/bin/env bash
# g_ds.sh VER : downstream xy (prod single port 3053) and reflex-enterprise AG Grid (dev 3054/8054).
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/a4gate; v=$1; O=$W/out/$v; mkdir -p $O
NP="env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"
out=$($SB/bin/srv_start.sh $SB/envs/orch-xy-$v $W/ds/xyapp $W/logs/xy-$v-prod.log http://localhost:3053/ -- run --env prod --single-port --frontend-port 3053 --backend-port 3053 2>&1); PG=$(echo "$out" | sed -n 's/^PGID=//p'); echo "xy prod: $(echo "$out" | tail -1)"
(cd $W && $NP $SB/envs/driver/bin/python -I $W/drivers/drive_xy.py http://localhost:3053 $v-prod > $O/xy-$v-prod.txt 2>&1); grep -E "^\[(PASS|FAIL)\]|^page_errors|^bad|^ws_errors" $O/xy-$v-prod.txt | cut -c1-200
$SB/bin/srv_stop.sh $PG > /dev/null; grep -c "Traceback\|ERROR" $W/logs/xy-$v-prod.log | sed 's/^/xy server errors: /'
out=$(CI=true $SB/bin/srv_start.sh $SB/envs/new-ent-$v $W/ds/entgrid $W/logs/eg-$v-dev.log http://localhost:3054/ -- run --frontend-port 3054 --backend-port 8054 2>&1); PG=$(echo "$out" | sed -n 's/^PGID=//p'); echo "entgrid dev: $(echo "$out" | tail -1)"
(cd $W && $NP $SB/envs/driver/bin/python -I $W/drivers/drive_entgrid.py http://localhost:3054 $v-dev > $O/entgrid-$v-dev.txt 2>&1); grep -E "^\[(PASS|FAIL)\]|^bad_responses|^page_errors" $O/entgrid-$v-dev.txt | cut -c1-200
$SB/bin/srv_stop.sh $PG > /dev/null; grep -c "Traceback\|ERROR" $W/logs/eg-$v-dev.log | sed 's/^/entgrid server errors: /'
