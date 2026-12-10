#!/bin/bash
# usage: start.sh <appdir> <venv> <port>
cd "$(dirname "$0")/$1"
[ -f pid ] && kill $(cat pid) 2>/dev/null && sleep 2
: > handler.log
REFLEX_SECRET_KEY=kkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkk setsid nohup ../$2/bin/reflex run --env prod --backend-only --backend-port $3 > server.log 2>&1 < /dev/null &
echo $! > pid
