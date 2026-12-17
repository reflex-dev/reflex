#!/usr/bin/env bash
# smoke/bin/run_routing.sh [venv]   (default $NEW)
# Routing / prerender probe (apps/routing: /, /about, /post/[pid] and /files/[[...splat]] with on_load, default 404),
# dev (FP/BP 3821/8821) then prod single port (PP 3822), driven by scripts/drive_routing.py: client nav, same-route new
# arg, back / forward, splat, client 404, full loads, F5, encoded arg, /post/ without arg. The step lines are diffed
# against expected/routing-0.12.1a2-<mode>.out (ports normalized); "IDENTICAL" is the pass. Prod also prints the HTTP
# status of a few paths and the build's client directory.
set -u; . "$(dirname "$0")/../../bin/env.sh"; M=$(cd "$(dirname "$0")/.." && pwd); BIN=$(cd "$UPG_ROOT/../bin" && pwd)
NPY="env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 $DPY"  # not $DRV: GNU timeout is missing on macOS
V=${1:-$NEW}; FP=${FP:-3821}; BP=${BP:-8821}; PP=${PP:-3822}
A=$M/run/routing-$V; O=$M/out; mkdir -p $A $O $M/logs
(cd $M/apps/routing && tar --exclude=.web --exclude=__pycache__ -cf - .) | (cd $A && tar -xf -)
rm -rf $A/.web $A/.states $A/reflex.lock
export QA_EXPECT_VENV=$V
check() {  # check <mode>: diff the driver's step output against the recorded one
  sed -E 's#localhost:[0-9]+#localhost:PORT#g' $O/routing-$V-$1.out | diff - $M/expected/routing-0.12.1a2-$1.out > $O/routing-$V-$1.diff \
    && echo "  $1: IDENTICAL to expected/routing-0.12.1a2-$1.out" || echo "  $1: DIFFERS, see $O/routing-$V-$1.diff"
}
out=$($BIN/srv_start.sh $SB/envs/$V $A $M/logs/routing-$V-dev.log http://localhost:$BP/ping 400 -- run --frontend-port $FP --backend-port $BP --loglevel debug)
PG=$(echo "$out" | sed -n 's/^PGID=//p'); echo "$out" | grep -q '^UP' || { echo "$out"; $BIN/srv_stop.sh $PG; exit 1; }
for i in $(seq 1 120); do [ "$(http_code http://localhost:$FP/)" = 200 ] && break; sleep 2; done
$NPY $M/scripts/drive_routing.py http://localhost:$FP $O/routing-$V-dev.json > $O/routing-$V-dev.out 2>&1; echo "dev drive rc=$?"; check dev
$BIN/srv_stop.sh $PG > /dev/null
out=$(REFLEX_API_URL=http://localhost:$PP $BIN/srv_start.sh $SB/envs/$V $A $M/logs/routing-$V-prod.log http://localhost:$PP/ping 600 -- run --env prod --frontend-port $PP --backend-port $PP --loglevel debug)
PG=$(echo "$out" | sed -n 's/^PGID=//p'); echo "$out" | grep -q '^UP' || { echo "$out"; $BIN/srv_stop.sh $PG; exit 1; }
for i in $(seq 1 120); do [ "$(http_code http://localhost:$PP/)" = 200 ] && break; sleep 2; done
for p in / /about /post/1 /files/a/b /missing/page /post/; do echo "  curl $p $(http_code http://localhost:$PP$p)"; done
echo "  .web/build/client: $(ls $A/.web/build/client | tr '\n' ' ')"
$NPY $M/scripts/drive_routing.py http://localhost:$PP $O/routing-$V-prod.json > $O/routing-$V-prod.out 2>&1; echo "prod drive rc=$?"; check prod
grep -iE 'prerender' $M/logs/routing-$V-prod.log | cut -c1-200 | sort -u | head -5
$BIN/srv_stop.sh $PG > /dev/null; rm -rf $A/.web
