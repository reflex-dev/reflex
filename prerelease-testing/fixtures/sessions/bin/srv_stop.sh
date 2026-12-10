#!/usr/bin/env bash
# srv_stop.sh PGID : stop everything in the session start_bg.sh created (children that made their own process group
# included): TERM, up to 10 s grace, then KILL.
set -u
SID=$1; [ -n "$SID" ] || exit 0
pids() { ps -eo pid=,sid= | awk -v s=$SID '$2 == s {print $1}'; }
P=$(pids); [ -z "$P" ] && exit 0
kill -TERM $P 2>/dev/null
for i in $(seq 1 20); do sleep 0.5; [ -z "$(pids)" ] && exit 0; done
kill -KILL $(pids) 2>/dev/null; true
