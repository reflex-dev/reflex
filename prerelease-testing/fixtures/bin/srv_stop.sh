#!/usr/bin/env bash
# usage: srv_stop.sh <pgid>   — SIGTERM the process group srv_start.sh printed, SIGKILL after 8 s grace.
PG="$1"; kill -TERM -- "-$PG" 2>/dev/null
for i in $(seq 1 8); do kill -0 -- "-$PG" 2>/dev/null || { echo "stopped $PG"; exit 0; }; sleep 1; done
kill -KILL -- "-$PG" 2>/dev/null; echo "killed $PG"
