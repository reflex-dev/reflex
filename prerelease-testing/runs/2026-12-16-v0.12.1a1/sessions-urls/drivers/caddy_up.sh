#!/usr/bin/env bash
# usage: caddy_up.sh <name>  (Caddyfile $W/caddy/<name>.Caddyfile) -> prints the caddy pid (own session)
W=$(cd "$(dirname "$0")/.." && pwd)
cd $W/caddy && XDG_DATA_HOME=$W/caddy/data XDG_CONFIG_HOME=$W/caddy/data /usr/bin/python3 -c 'import os,sys; os.setsid(); os.execvp(sys.argv[1], sys.argv[1:])' caddy run --config $W/caddy/$1.Caddyfile --adapter caddyfile > $W/logs/caddy_$1.log 2>&1 < /dev/null &
echo $! > $W/out/caddy_$1.pid; sleep 3; echo "caddy pid $(cat $W/out/caddy_$1.pid) errors: $(grep -c '"level":"error"' $W/logs/caddy_$1.log)"
