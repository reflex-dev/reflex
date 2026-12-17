#!/usr/bin/env bash
# dynroute/run.sh [venv ...]   (default: $ENT_NEW)
# 1210/F-001 and F-021, per venv (reflex + reflex-enterprise from PyPI): `reflex compile --dry` of src/dynroute (AuthPlugin
# + a dynamic route) and of ../auth/src/vauthd, probes/addvar_probe.py, then dynroute in dev with AuthPlugin (DYN_AUTH=1)
# and without it (DYN_AUTH=0), driven by drivers/drive_dynroute.py. Dev on $FP/$BP (default 3610/8610).
# Outputs: $WORK/dynroute/{logs,out,shots}. Every server it starts is stopped by process group.
set -u
. "$(dirname "$0")/../lib.sh"
D=$FX/dynroute; W=$WORK/dynroute; BIN=$(cd "$FX/../bin" && pwd)
FP=${FP:-3610}; BP=${BP:-8610}
mkdir -p $W/logs $W/out $W/shots
export CI=true   # the PyPI enterprise wheel skips the cloud login gate in dev; prod is not used here
for V in ${*:-$ENT_NEW}; do
  venv_check $V || continue
  for app in dynroute vauthd; do
    src=$D/src/dynroute; [ $app = vauthd ] && src=$FX/auth/src/vauthd
    rm -rf $W/$app-$V; cp -R $src $W/$app-$V
    (cd $W/$app-$V && QA_EXPECT_VENV=$V $SB/envs/$V/bin/reflex compile --dry > $W/logs/compile-$app-$V.log 2>&1)
    echo "[$V] $app compile --dry rc=$? $(grep -m1 -oE 'TypeError: .{0,100}|Success.{0,40}' $W/logs/compile-$app-$V.log)"
  done
  (cd $W && $SB/envs/$V/bin/python -I $D/probes/addvar_probe.py $V 2>&1) | sed "s/^/[$V] /"
  for auth in 1 0; do
    out=$(DYN_AUTH=$auth QA_EXPECT_VENV=$V $BIN/srv_start.sh $SB/envs/$V $W/dynroute-$V $W/logs/dev-$V-auth$auth.log \
      http://localhost:$FP/ 400 -- run --frontend-port $FP --backend-port $BP)
    pg=$(echo "$out" | sed -n 's/^PGID=//p'); echo "$out" | grep -q '^UP' || { echo "[$V] auth=$auth server did not come up"; $BIN/srv_stop.sh $pg; continue; }
    $NP $DRVPY -I $D/drivers/drive_dynroute.py http://localhost:$FP $V-auth$auth 123 $W/shots > $W/out/dynroute-$V-auth$auth.txt 2>&1
    echo "[$V] auth=$auth $(grep '^RESULT' $W/out/dynroute-$V-auth$auth.txt) tracebacks=$(grep -c Traceback $W/logs/dev-$V-auth$auth.log)"
    $BIN/srv_stop.sh $pg > /dev/null
  done
  rm -rf $W/dynroute-$V/.web $W/vauthd-$V/.web
done
