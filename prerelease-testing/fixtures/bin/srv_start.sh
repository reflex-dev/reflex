#!/usr/bin/env bash
# usage: srv_start.sh <venv-dir> <appdir> <logfile> <wait-url> [timeout_s] -- <reflex args...>
# Starts `<venv-dir>/bin/reflex <args>` in its own session / process group (python's os.setsid, so it works on macOS,
# which has no setsid binary, and on Linux), prints PGID=<n>, then polls <wait-url> until HTTP 200 (default 400 s).
# Prints "UP after <n>s" and exits 0, or exits 1 on timeout / early exit (a server still running is left for srv_stop.sh).
# Shared by the 0.12.1 additions (components, enterprise/dynroute, otel, state_managers/ev14, upgrade/smoke routing).
set -u
VENV="$1"; APPDIR="$2"; LOG="$3"; URL="$4"; shift 4
TO=400; if [ "${1:-}" != "--" ]; then TO="$1"; shift; fi
[ "${1:-}" = "--" ] && shift
export REFLEX_TELEMETRY_ENABLED=false
cd "$APPDIR"
"${PY3:-python3}" -c 'import os,sys; os.setsid(); os.execv(sys.argv[1], sys.argv[1:])' "$VENV/bin/reflex" "$@" > "$LOG" 2>&1 < /dev/null &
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
