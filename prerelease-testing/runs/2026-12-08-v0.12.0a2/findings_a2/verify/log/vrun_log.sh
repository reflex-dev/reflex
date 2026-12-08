#!/usr/bin/env bash
# usage: run_log.sh <venv-name> <tag> <rh-level> -- <extra reflex run args...>   (dev, FE 3960 / BE 8960)
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; SB2=$SB/a2; W=$SB2/apps/verify_findings_a2/log
v=$1; tag=$2; rh=$3; shift 4
SRC=${LOGAPP_SRC:-logapp}; A=$W/app-$SRC-$v; [ -d $A ] || cp -r $W/$SRC $A
O=$W/out/$v/$tag; rm -rf $O; mkdir -p $O
out=$(LOGAPP_OUT=$O LOGAPP_RH_LEVEL=$rh EXPECT_VENV=$v $SB/bin/srv_start.sh $SB2/envs/$v $A $O/terminal.log http://localhost:3960/ -- run --frontend-port 3960 --backend-port 8960 "$@")
PG=$(echo "$out" | sed -n 's/PGID=//p'); echo "$out" | sed -n 2p
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 timeout 200 $SB2/envs/driver/bin/python $W/drive_log.py http://localhost:3960/ > $O/drive.txt 2>&1
sleep 2
$SB/bin/srv_stop.sh $PG
python3 -I $W/summarize_log.py $O
