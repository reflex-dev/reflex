#!/usr/bin/env bash
# usage: sig_run.sh <venv-name> <port> <hang> "<tag> <group|pid> <plan> [k=v...]" ...
# Runs sig_probe.py (reflex run --env prod in its own process group) for each spec; app copy per venv: app_<venv>.
export SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
export W=$SB/rv/runtime/sig
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$HOME/.bun/bin:$PATH
export REFLEX_TELEMETRY_ENABLED=false
VN=$1; PORT=$2; HANG=$3; shift 3
APP=$W/app_$VN
for spec in "$@"; do
  set -- $spec
  (cd "$APP" && EXPECT_VENV=$VN BPC_HANG=$HANG $SB/envs/driver/bin/python $W/scripts/sig_probe.py $SB/envs/$VN "$APP" $PORT "$@") | $SB/envs/driver/bin/python -c "
import json,sys; d=json.load(sys.stdin); print(d['tag'], d['events'], {k:(v['reflex_exit'],v['group'],v['port_bound']) for k,v in d['samples'].items()}, 'exit=',d['exit'], d['log_tail'][-4:])"
  grep -c "Unexpected exit" $W/logs/sig_$1.log | sed "s/^/  Unexpected-exit lines in sig_$1.log: /"
done
