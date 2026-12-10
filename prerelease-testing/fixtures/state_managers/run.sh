#!/usr/bin/env bash
# run.sh : the in-process state-manager probes (statemgr/, from the 0.12.0a4 adversarial pass) on memory, disk and Redis,
# with the venv $SB/envs/${VENV:-new} (reflex + redis). Redis on 8911 is started if nothing answers there.
# Per-run output in $W/out/<probe>-<manager>.txt ($W = $SB/apps/state_managers); the summary goes to stdout.
#   SB=<scratch> [VENV=new] bash run.sh [probe.py ...]      (default: every t*.py)
# t14*.py run on Redis only, with REFLEX_REDIS_URL set (they build the manager an app gets); t12 is disk-only by design;
# t3 links T3_N (2000) tokens instead of its own default of 20000.
set -u
FX=$(cd "$(dirname "$0")" && pwd)
: "${SB:?set SB to the scratch root}"; W=${W:-$SB/apps/state_managers}; PYV=$SB/envs/${VENV:-new}/bin/python
mkdir -p $W/out; rm -rf $W/statemgr; cp -r $FX/statemgr $W/
export QA_REDIS_URL=${QA_REDIS_URL:-redis://127.0.0.1:8911} REFLEX_TELEMETRY_ENABLED=false
redis-cli -u $QA_REDIS_URL ping > /dev/null 2>&1 || redis-server --port 8911 --bind 127.0.0.1 --save '' --appendonly no --daemonize yes > /dev/null
echo "$($PYV -I -c 'import importlib.metadata as m; print("reflex", m.version("reflex"), "| reflex-base", m.version("reflex-base"), "| redis-py", m.version("redis"))')"
cd $W/statemgr
for t in ${*:-$(ls t*.py | sort -V)}; do
  case $t in
    t14*) sms=redis; extra="REFLEX_REDIS_URL=$QA_REDIS_URL";;
    t12*) sms=disk; extra=;;
    t3_*) sms="memory disk redis"; extra="N=${T3_N:-2000}";;  # fan-out per join is O(linked tokens): 20000 takes many minutes
    *) sms="memory disk redis"; extra=;;
  esac
  echo "== $t: $(sed -n '1{s/^"""//;s/"""$//;p;}' $t | cut -c1-150)"
  for sm in $sms; do
    redis-cli -u $QA_REDIS_URL flushdb > /dev/null
    o=$W/out/${t%.py}-$sm.txt
    env SM=$sm $extra timeout ${PROBE_TIMEOUT:-300} $PYV $t > $o 2>&1; rc=$?
    # probe result lines only: drop log records, tracebacks and warnings the managers print along the way
    grep -vE '^ ?(Traceback|During handling)|^(  |\[Reflex|\[?[0-9]{2}:[0-9]{2}|WARNING|INFO|DEBUG|Warning:|task: |Exception in callback|[A-Za-z_.]+(Error|Exception|Warning)(:|$))|^\s*$|^Error processing' $o | cut -c1-260 | sed "s/^/  [$sm rc=$rc] /" | head -${LINES_PER_RUN:-12}
  done
done
