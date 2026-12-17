#!/usr/bin/env bash
# usage: srv_start.sh <venv> <appdir> <logfile> <wait-url> [timeout_s] -- <reflex args...>
# Starts `reflex <args>` in its own session/process group (macOS has no setsid binary), prints PGID=<n>,
# then polls <wait-url> until HTTP 200 (default timeout 400 s). Exit 1 on timeout (server left running: stop it).
set -u
VENV="$1"; APPDIR="$2"; LOG="$3"; URL="$4"; shift 4
TO=400; if [ "${1:-}" != "--" ]; then TO="$1"; shift; fi
[ "${1:-}" = "--" ] && shift
export REFLEX_TELEMETRY_ENABLED=false
cd "$APPDIR"
/usr/bin/python3 -c 'import os,sys; os.setsid(); os.execv(sys.argv[1], sys.argv[1:])' "$VENV/bin/reflex" "$@" > "$LOG" 2>&1 < /dev/null &
PID=$!
sleep 1
echo "PGID=$PID"
for i in $(seq 1 "$TO"); do
  code=$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' "$URL" || true)
  [ "$code" = "200" ] && { echo "UP after ${i}s: $URL"; exit 0; }
  kill -0 "$PID" 2>/dev/null || { echo "server exited; see $LOG"; tail -20 "$LOG"; exit 1; }
  sleep 1
done
echo "TIMEOUT waiting for $URL; see $LOG"; exit 1
