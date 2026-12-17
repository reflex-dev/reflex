#!/usr/bin/env bash
# run_redis_events.sh [group ...]   groups: auth dead restart b2b open (default: all, in that order)
# The 0.12.1 additions to statemgr/ (in-process, no browser), with $SB/envs/${VENV:-new} (reflex + redis); needs
# redis-server / redis-cli on PATH. Output per run in $W/out/<probe>-<case>.txt; the result lines go to stdout.
#   auth     r_auth.py: a password Redis on PW_PORT (8912) with ACL users, nothing on REFUSED_PORT (8914)   1210/F-007
#   dead     r_dead_modify.py: one modify_state after the probe kills its own Redis on DEAD_PORT (8913)      1210/F-015
#   restart  r_restart_notify.py OPLOCK=0 and 1: lock wait across a Redis kill + restart on DEAD_PORT     1210/F-017
#   b2b      e_back_to_back.py ticker_in / ticker_in_sleep001 / ticker_in_sleep0, memory and Redis 8911   1210/F-014
#   open     e_open_block.py never, memory and Redis 8911 (WAIT=25)                                         1210/F-013
set -u
FX=$(cd "$(dirname "$0")" && pwd)
: "${SB:?set SB to the scratch root}"; W=${W:-$SB/apps/state_managers}; V=${VENV:-new}; PYV=$SB/envs/$V/bin/python
PWP=${PW_PORT:-8912}; DP=${DEAD_PORT:-8913}; RP=${REFUSED_PORT:-8914}; QR=${QA_REDIS_URL:-redis://127.0.0.1:8911}
mkdir -p $W/out; rm -rf $W/statemgr; cp -r $FX/statemgr $W/
export REFLEX_TELEMETRY_ENABLED=false EXPECT_VENV=$V PYTHONUNBUFFERED=1
echo "$($PYV -I -c 'import importlib.metadata as m; print("reflex", m.version("reflex"), "| reflex-base", m.version("reflex-base"), "| redis-py", m.version("redis"))')"
cd $W/statemgr
res() { grep -E "^reflex |^(memory|redis|disk) |still waiting|^  \[" $1 | cut -c1-300; }
for g in ${*:-auth dead restart b2b open}; do
  echo "== $g"
  case $g in
  auth)
    redis-cli -p $RP ping > /dev/null 2>&1 && { echo "  port $RP must be empty"; continue; }
    redis-server --port $PWP --bind 127.0.0.1 --save '' --appendonly no --requirepass rightpw --daemonize yes > /dev/null
    for i in $(seq 1 50); do redis-cli -p $PWP -a rightpw --no-auth-warning ping 2>/dev/null | grep -q PONG && break; sleep 0.1; done
    rc() { redis-cli -p $PWP -a rightpw --no-auth-warning "$@" > /dev/null; }
    rc ACL SETUSER offuser off '>offpw' '~*' '+@all'; rc ACL SETUSER noperm on '>nopw' '~*' '-@all'; rc DEL wt; rc LPUSH wt a
    PW_PORT=$PWP REFUSED_PORT=$RP $PYV r_auth.py > $W/out/r_auth.txt 2>&1; res $W/out/r_auth.txt
    rc SHUTDOWN NOSAVE;;
  dead) PORT=$DP $PYV r_dead_modify.py > $W/out/r_dead_modify.txt 2>&1; res $W/out/r_dead_modify.txt;;
  restart) for o in 0 1; do PORT=$DP OPLOCK=$o GAP=1 $PYV r_restart_notify.py > $W/out/r_restart_notify-oplock$o.txt 2>&1; res $W/out/r_restart_notify-oplock$o.txt; done;;
  b2b|open)
    redis-cli -u $QR ping > /dev/null 2>&1 || redis-server --port ${QR##*:} --bind 127.0.0.1 --save '' --appendonly no --daemonize yes > /dev/null
    for sm in memory redis; do
      if [ $g = b2b ]; then
        for sc in ticker_in ticker_in_sleep001 ticker_in_sleep0; do
          redis-cli -u $QR flushdb > /dev/null
          SM=$sm QA_REDIS_URL=$QR $PYV e_back_to_back.py $sc > $W/out/e_back_to_back-$sc-$sm.txt 2>&1; res $W/out/e_back_to_back-$sc-$sm.txt | head -4
        done
      else
        redis-cli -u $QR flushdb > /dev/null
        WAIT=25 SM=$sm QA_REDIS_URL=$QR $PYV e_open_block.py never > $W/out/e_open_block-never-$sm.txt 2>&1; res $W/out/e_open_block-never-$sm.txt
      fi
    done;;
  *) echo "  unknown group $g";;
  esac
done
