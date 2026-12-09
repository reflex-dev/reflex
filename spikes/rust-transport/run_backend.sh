#!/usr/bin/env bash
# Start the bench app's backend in prod mode and wait until it answers.
#   run_backend.sh python|uvicorn|rust
# The event socket is on port 8000 either way.
#   python   python-socketio under granian, as `reflex run --env prod` starts it
#   uvicorn  python-socketio under uvicorn, as a control for granian's part
#   rust     the Rust server owns 8000 and hands everything else to the app's
#            backend (granian) on 8001
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
transport="$1"
log="${BENCH_LOG:-/dev/null}"
# The previous backend must be gone, or its last CPU time and its exit would be
# counted in the next measurement.
running='reflex run --backend-only|uvicorn --factory reflex'
pkill -f "$running" 2>/dev/null || true
for _ in $(seq 1 20); do
  pgrep -f "$running" >/dev/null || break
  sleep 0.5
done
pkill -9 -f "$running" 2>/dev/null || true
cd "$here/bench_app"
export REFLEX_SECRET_KEY=spike-spike-spike-spike-spike-spike-spike
export PYTHONPATH="$here/python"
if [ "$transport" = rust ]; then
  export BENCH_TRANSPORT=rust BENCH_SOCKET_PORT=8000 BENCH_UPSTREAM_PORT=8001
  port=8001
else
  port=8000
fi
if [ "$transport" = uvicorn ]; then
  REFLEX_ENV_MODE=prod nohup uv run --project "$here/../.." uvicorn --factory \
    reflex.utils.exec:_backend_app --host 0.0.0.0 --port 8000 --log-level warning \
    >"$log" 2>&1 &
else
  nohup uv run --project "$here/../.." reflex run --backend-only --backend-port "$port" \
    --env prod --loglevel warning >"$log" 2>&1 &
fi
for _ in $(seq 1 90); do
  if curl -fs -o /dev/null http://127.0.0.1:8000/ping; then exit 0; fi
  sleep 1
done
echo "backend did not start" >&2
exit 1
