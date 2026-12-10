#!/bin/bash
# usage: stop_app.sh <port>   SIGINT the reflex run serving that backend port and wait for it to exit
pkill -INT -f "reflex run .*--backend-port $1( |$)"
for i in $(seq 1 40); do lsof -iTCP:$1 -sTCP:LISTEN -n -P >/dev/null || exit 0; sleep 0.5; done
pkill -KILL -f "reflex run .*--backend-port $1( |$)"; sleep 1
