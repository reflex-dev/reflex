#!/usr/bin/env bash
# usage: sig_matrix.sh <venv-name> <appdir> <port> <hang> "<tag> <target> <plan> [k=v...]" ...
source "$(dirname "$0")/env.sh"
VN=$1; APP=$2; PORT=$3; HANG=$4; shift 4
for spec in "$@"; do
  set -- $spec
  (cd "$APP" && EXPECT_VENV=$VN BPC_HANG=$HANG $SB/envs/driver/bin/python $W/scripts/sig_probe.py $SB/envs/$VN "$APP" $PORT "$@") | $SB/envs/driver/bin/python -c "
import json,sys; d=json.load(sys.stdin); print(d['tag'], d['events'], {k:(v['reflex_exit'],v['group'],v['port_bound']) for k,v in d['samples'].items()}, d['log_tail'][-3:])"
done
