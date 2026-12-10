#!/usr/bin/env bash
# start_bg.sh <log> <wait-url> -- <command...> : run a command in its own session and process group (cwd = $APPDIR or
# current), print PGID=, wait for <wait-url> to answer (any HTTP status) for up to ${SRV_TIMEOUT:-300} s.
set -u
LOG=$1; URL=$2; shift 3
cd "${APPDIR:-.}" || exit 2
REFLEX_TELEMETRY_ENABLED=false setsid "$@" > "$LOG" 2>&1 < /dev/null &
PID=$!
echo "PGID=$PID"
for i in $(seq 1 ${SRV_TIMEOUT:-300}); do
  sleep 1
  code=$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' "$URL" 2>/dev/null)
  [ "$code" != 000 ] && { echo "UP after ${i}s ($code)"; exit 0; }
  kill -0 $PID 2>/dev/null || { echo "DIED"; tail -30 "$LOG"; exit 1; }
done
echo "TIMEOUT"; tail -30 "$LOG"; exit 1
