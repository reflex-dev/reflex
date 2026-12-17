#!/usr/bin/env bash
# ev14/run_ev14.sh [venv]   (default new): 1210/F-014 on a real prod server (single port $PP, default 3830), Chromium.
# The app's `start` launches a task looping `async with self` EV14_ROUNDS times (0.5 s inside each block); the driver
# clicks start, then inc 0.3 s later, and times until #n shows 1. Runs: memory without a gap, memory with
# EV14_GAP=0.01, Redis ($QA_REDIS_URL, default redis://127.0.0.1:8911, started if needed; default worker count) without
# and with the gap, and Redis 40 rounds + a reload (are the task's writes kept?). Prints the driver line plus the
# number of "still waiting" warnings and LockExpiredError lines in the server log.
# Then `authfail`: `reflex run --env prod` with REFLEX_REDIS_URL on a password Redis with a wrong password, an unknown
# user, and a refused port: exit code and seconds until exit (1210/F-007 end to end; ports 8912 / 8914).
set -u
FX=$(cd "$(dirname "$0")" && pwd); BIN=$(cd "$FX/../../bin" && pwd)
: "${SB:?set SB to the scratch root}"; V=${1:-${VENV:-new}}; W=${W:-$SB/apps/state_managers}/ev14
PP=${PP:-3830}; QR=${QA_REDIS_URL:-redis://127.0.0.1:8911}; URL=http://localhost:$PP
DPY=$SB/envs/${DRIVER:-driver}/bin/python; NP="env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"
A=$W/app-$V; mkdir -p $A $W/logs
(cd $FX/app && tar --exclude=.web --exclude=__pycache__ -cf - .) | (cd $A && tar -xf -)
export EXPECT_VENV=$V REFLEX_API_URL=$URL
redis-cli -u $QR ping > /dev/null 2>&1 || redis-server --port ${QR##*:} --bind 127.0.0.1 --save '' --appendonly no --daemonize yes > /dev/null
one() {  # one <name> <driver args...> with EV14_* / REFLEX_REDIS_URL already in the environment
  local n=$1 log=$W/logs/$1-$V.log out pg; shift
  [ -n "${REFLEX_REDIS_URL:-}" ] && redis-cli -u $QR flushdb > /dev/null
  out=$($BIN/srv_start.sh $SB/envs/$V $A $log $URL/ 600 -- run --env prod --frontend-port $PP --backend-port $PP)
  pg=$(echo "$out" | sed -n 's/^PGID=//p'); echo "$out" | grep -q '^UP' || { echo "$n: server not up"; $BIN/srv_stop.sh $pg > /dev/null; return; }
  echo "$n: $($NP $DPY -I "$@" 2>&1 | tail -1 | cut -c1-260)"
  $BIN/srv_stop.sh $pg > /dev/null
  echo "   still-waiting warnings: $(grep -c 'still waiting after' $log), LockExpiredError lines: $(grep -c LockExpiredError $log)"
}
D=$FX/drive_ev14.py
( unset EV14_GAP REFLEX_REDIS_URL; one memory-nogap $D $URL )
( export EV14_GAP=0.01; unset REFLEX_REDIS_URL; one memory-gap001 $D $URL )
( unset EV14_GAP; export REFLEX_REDIS_URL=$QR; one redis-nogap $D $URL )
( export EV14_GAP=0.01 REFLEX_REDIS_URL=$QR; one redis-gap001 $D $URL )
( unset EV14_GAP; export EV14_ROUNDS=40 REFLEX_REDIS_URL=$QR; one redis-nogap-40-reload $FX/drive_ev14_reload.py $URL 25 )
# authfail: startup against a Redis it cannot use (the server must exit 1 quickly on auth errors, after retries on refused)
PWP=${PW_PORT:-8912}; RP=${REFUSED_PORT:-8914}
redis-server --port $PWP --bind 127.0.0.1 --save '' --appendonly no --requirepass rightpw --daemonize yes > /dev/null; sleep 0.5
for u in "redis://:wrongpw@127.0.0.1:$PWP" "redis://nosuchuser:x@127.0.0.1:$PWP" "redis://127.0.0.1:$RP"; do
  r=$(cd $A && LOG=$W/logs/authfail-$V.log REFLEX_REDIS_URL=$u REFLEX_TELEMETRY_ENABLED=false $DPY -I -c '
import os, signal, subprocess, sys, time
t = time.monotonic()
p = subprocess.Popen(sys.argv[1:], start_new_session=True, stdin=subprocess.DEVNULL, stdout=open(os.environ["LOG"], "w"), stderr=subprocess.STDOUT)
try:
    rc = p.wait(120)
except subprocess.TimeoutExpired:  # it should never come up: stop the whole group
    os.killpg(p.pid, signal.SIGKILL); rc = "TIMEOUT (server kept running)"
print(f"rc={rc} after {time.monotonic() - t:.1f}s")' $SB/envs/$V/bin/reflex run --env prod --frontend-port $PP --backend-port $PP)
  echo "authfail $u: $r: $(grep -m1 -oE 'Unable to connect to Redis.{0,80}' $W/logs/authfail-$V.log)"
done
redis-cli -p $PWP -a rightpw --no-auth-warning shutdown nosave > /dev/null 2>&1
rm -rf $A/.web
