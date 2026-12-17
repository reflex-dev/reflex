#!/usr/bin/env bash
# usage: tw_toggle.sh <venv-name> <appdir>: dev run with BPC_TW=1, stop, dev run without; report postcss config + page status.
source "$(dirname "$0")/env.sh"; v=$1; A=$2; cd $A
BPC_TW=1 $SB/bin/srv_start.sh $SB/envs/$v $A $W/logs/tw_on_$v.log http://localhost:3340/ 300 -- run --frontend-port 3340 --backend-port 8340 > $W/logs/start.txt; $SB/bin/srv_stop.sh $(grep PGID $W/logs/start.txt | cut -d= -f2) > /dev/null
echo "$v after TW on: postcss=$(grep -c tailwindcss .web/postcss.config.js) pkg=$(grep -c '@tailwindcss/postcss' .web/package.json)"
$SB/bin/srv_start.sh $SB/envs/$v $A $W/logs/tw_off_$v.log http://localhost:3340/ 300 -- run --frontend-port 3340 --backend-port 8340 > $W/logs/start.txt; PG=$(grep PGID $W/logs/start.txt | cut -d= -f2); tail -1 $W/logs/start.txt
echo "$v after TW off: postcss=$(grep -c tailwindcss .web/postcss.config.js) pkg=$(grep -c '@tailwindcss/postcss' .web/package.json) node_modules=$(ls .web/node_modules/@tailwindcss 2>/dev/null | tr '\n' ' ')"
for u in / /app/root.jsx /styles/__reflex_global_styles.css; do curl -s -o /dev/null -w "$v GET $u %{http_code}\n" --noproxy '*' localhost:3340$u; done
$SB/bin/srv_stop.sh $PG > /dev/null
