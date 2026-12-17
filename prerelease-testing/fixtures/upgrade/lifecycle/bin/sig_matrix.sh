#!/usr/bin/env bash
# lifecycle/bin/sig_matrix.sh <venv> <hang> "<tag> <group|pid> <plan> [K=V ...]" ...
# 1210/F-003 and #7906: probes/sig_probe.py starts `reflex run --env prod` (single port $P, default 3820) of apps/bpc in
# its own process group, waits for /ping, sends <plan> ("INT@0", "TERM@0,TERM@2": signal@seconds after the previous one)
# to the whole group or to the reflex pid only, samples exit code / group size / port at +1..25 s, then SIGKILLs the
# group. <hang>: "" (normal shutdown), async or sync (a lifespan task whose cleanup never finishes, for the forced exit).
# K=V pairs go into the server's environment (GRANIAN_WORKERS=2). One line per spec; logs in $W/lifecycle/logs/sig_<tag>.log,
# every result appended to $W/lifecycle/logs/sig_results.jsonl.
#   bin/sig_matrix.sh $NEW "" "g_int_w1 group INT@0 GRANIAN_WORKERS=1" "g_term_w2 group TERM@0 GRANIAN_WORKERS=2"
#   bin/sig_matrix.sh $NEW async "hang_int2 group INT@0,INT@2 GRANIAN_WORKERS=1"
set -u
. "$(dirname "$0")/../../bin/env.sh"
V=${1:?venv}; HANG=${2-}; shift 2
P=${P:-3820}
LW=$W/lifecycle; APP=$LW/run/bpc-$V
export SIG_LOGDIR=$LW/logs
mkdir -p $SIG_LOGDIR $APP
(cd $UPG_ROOT/lifecycle/apps/bpc && tar --exclude=.web --exclude=__pycache__ -cf - .) | (cd $APP && tar -xf -)
port_busy $P && { echo "port $P is busy"; exit 1; }
for spec in "$@"; do
  set -- $spec
  (cd "$APP" && EXPECT_VENV=$V BPC_HANG=$HANG $DPY -I $UPG_ROOT/lifecycle/probes/sig_probe.py $SB/envs/$V "$APP" $P "$@") | $DPY -I -c "
import json,sys; d=json.load(sys.stdin); print(d['tag'], d['events'], {k:(v['reflex_exit'],v['group'],v['port_bound']) for k,v in d['samples'].items()}, 'exit=', d['exit'], 'procs before:', len(d['pids_before']), d['log_tail'][-4:])"
  echo "  'Unexpected exit' lines in sig_$1.log: $(grep -c 'Unexpected exit' $SIG_LOGDIR/sig_$1.log)"
done
