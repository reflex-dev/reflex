#!/bin/bash
# usage (env): V=<venv name> APP=<app dir> LOG=<log> ; restarts the dev server whose PGID is in $SB/apps/bgstate/pids/cur.pgid
SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
$SB/bin/srv_stop.sh "$(cat $SB/apps/bgstate/pids/cur.pgid)"
sleep 2
cd $SB && out=$(XDG_CONFIG_HOME=$SB/apps/bgstate/xdg REFLEX_SECRET_KEY=qa-0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef EXPECT_VENV=$V $SB/bin/srv_start.sh $SB/envs/$V "$APP" "$LOG" http://localhost:3300/ -- run --frontend-port 3300 --backend-port 8300 --loglevel debug)
echo "$out"
echo "$out" | sed -n 's/^PGID=//p' > $SB/apps/bgstate/pids/cur.pgid
sleep 6
