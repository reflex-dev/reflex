#!/usr/bin/env bash
# vroll.sh (verifier copy of replicas_a3/drivers/roll.sh: ports 4000/9002/9003, vpair.sh)
# roll.sh <ver> <label> <initial-ring> <op>... : rolling restarts across the two replicas behind the proxy while d_roll.py clicks.
#   ops: 1=<ring> | 2=<ring> (restart that replica with that REFLEX_SECRET_KEY), R (reload checkpoint), S<n> (sleep n s).
#   rings may use the names KEYA / KEYB (expanded). env: PROXY (default "rr_proxy3.py --failover"), QA_* knobs pass through,
#   GAP (sleep after each restart, default 6).
set -u
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/replicas_a3_verify; D=$W/drivers
KEYA=qa-$(printf 'a%.0s' {1..64}); KEYB=qa-$(printf 'b%.0s' {1..64})
x() { echo "$1" | sed "s/KEYA/$KEYA/g; s/KEYB/$KEYB/g"; }
VER=$1; LBL=$2; INIT=$(x "$3"); shift 3
CTRL=$W/out/roll-$LBL; rm -rf "${CTRL:?}"; mkdir -p $CTRL
$D/vpair.sh up $VER $LBL "$INIT" "$INIT" ${PROXY:-rr_proxy3.py --failover} | sed 's/^/  /'
NO_PROXY=localhost,127.0.0.1,127.0.0.31 no_proxy=localhost,127.0.0.1,127.0.0.31 $SB/envs/driver/bin/python $D/d_roll.py ${URL:-http://localhost:4000/} $CTRL ${IGN:-} > $CTRL/driver.out 2>&1 &
DRV=$!
$D/wait_file.sh $CTRL/ready 90 || { cat $CTRL/driver.out; exit 1; }
T0=$(date +%s); r=0
log() { echo "  t=$(( $(date +%s) - T0 ))s $*"; }
sleep 6
for op in "$@"; do
  case $op in
    R) r=$((r+1)); touch $CTRL/reload$r; $D/wait_file.sh $CTRL/res$r 60 >/dev/null; log "checkpoint $r: $(cat $CTRL/res$r 2>/dev/null | python3 -c 'import json,sys; d=json.load(sys.stdin); print({k:d[k] for k in ("expected","before_reload","after_reload","token_same","idle_expected","idle_after_reload","idle_token_same")})')";;
    S*) sleep ${op#S};;
    [12]=*) i=${op%%=*}; ring=$(x "${op#*=}"); log "restart rep$i with ${op#*=}: $($D/vpair.sh rep $i $VER $LBL "$ring" | tail -1)"; sleep ${GAP:-6};;
  esac
done
touch $CTRL/stop; wait $DRV
python3 - $CTRL/summary.json <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
for k in ("seconds", "idle_trace", "total_clicks", "final_count", "lost_clicks", "resets", "mismatches", "session_posts", "ws_opened_main", "ws_opened_idle", "idle_session_posts", "non2xx", "console_main", "console_idle"):
    print(f"  {k}: {d[k]}")
PY
[ -f $W/logs/$LBL-proxy.log ] && echo "  proxy: POST /_reflex/session $(grep -c 'POST /_reflex/session' $W/logs/$LBL-proxy.log), WS opens $(grep -c 'WS .* open' $W/logs/$LBL-proxy.log), connect-errors $(grep -c connect-error $W/logs/$LBL-proxy.log), 5xx $(grep -cE ' 5[0-9][0-9]( |$)' $W/logs/$LBL-proxy.log)"
echo "  server warnings:"; grep -h "Warning\|Error\|Traceback\|panick" $W/logs/$LBL-rep*.log | grep -v "DeprecationWarning" | sort | uniq -c | sed 's/^/    /'
$D/vpair.sh down >/dev/null
