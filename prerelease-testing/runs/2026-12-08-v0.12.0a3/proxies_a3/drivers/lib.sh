# source me: helpers for proxies_a3 (bash)
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/proxies_a3
DEST=/home/user/reflex-testing/prerelease-testing/runs/2026-12-08-v0.12.0a3/proxies_a3
KEY=qa-$(printf 'c%.0s' {1..64})
declare -A VENV=([a3]=$SB/envs/new [a2]=$SB/envs/ctrl-0.12.0a2 [011]=$SB/envs/prev)
DRV="env NO_PROXY=localhost,127.0.0.1,127.0.0.40 no_proxy=localhost,127.0.0.1,127.0.0.40 $SB/envs/driver/bin/python -I $W/drivers/d_shape.py"
# be_def NAME VER APPDIR WAITURL [ENV=VAL ...] -- <reflex args>   : writes $W/run/NAME.sh (restartable)
be_def() {
  local name=$1 ver=$2 app=$3 url=$4; shift 4
  local envs=() ; while [ $# -gt 0 ] && [ "$1" != "--" ]; do envs+=("$1"); shift; done; shift
  { echo '#!/usr/bin/env bash'; for e in "${envs[@]}"; do printf 'export %q\n' "$e"; done
    echo "n=\$(( \$(cat $W/run/$name.n 2>/dev/null || echo 0) + 1 )); echo \$n > $W/run/$name.n"
    echo "out=\$($SB/bin/srv_start.sh ${VENV[$ver]} $app $W/logs/$name.\$n.log $url -- $*)"
    echo "echo \"\$out\" | tail -3; echo \"\$out\" | sed -n 's/^PGID=//p' > $W/run/$name.pgid"; } > $W/run/$name.sh
  chmod +x $W/run/$name.sh
}
be_up() { bash $W/run/$1.sh; }
be_stop() { [ -s $W/run/$1.pgid ] && $SB/bin/srv_stop.sh $(cat $W/run/$1.pgid); : > $W/run/$1.pgid; }
be_restart() { be_stop $1 >/dev/null; be_up $1; }
ngx_up() { nginx -p $W/nginx/ -c $W/nginx/$1.conf -t 2>&1 | tail -1 && nginx -p $W/nginx/ -c $W/nginx/$1.conf; }
ngx_down() { nginx -p $W/nginx/ -c $W/nginx/$1.conf -s quit 2>&1; sleep 1; }
caddy_up() { # name (Caddyfile at $W/caddy/NAME.Caddyfile), extra env via env before call
  (cd $W/caddy && XDG_DATA_HOME=$W/caddy/data XDG_CONFIG_HOME=$W/caddy/data setsid bash -c 'echo $$ > "$0"; exec "$@"' $W/run/caddy_$1.pid caddy run --config $W/caddy/$1.Caddyfile --adapter caddyfile > $W/logs/caddy_$1.log 2>&1 < /dev/null &)
  sleep 3; tail -3 $W/logs/caddy_$1.log | cut -c1-300; }
caddy_down() { local pid=$(cat $W/run/caddy_$1.pid); kill $pid 2>/dev/null; sleep 1.5; kill -0 $pid 2>/dev/null && kill -9 $pid; echo "caddy $1 down"; }
ports() { ss -ltnp 2>/dev/null | grep -E "127\.0\.0\.40:|:36[0-3][0-9] |:86[0-3][0-9] " || echo "(no proxies_a3 listeners)"; }
# rp_up NAME <rr_proxy args>  (hand-written aiohttp TLS proxy, own process group)
rp_up() { local name=$1; shift; setsid bash -c 'echo $$ > "$0"; exec "$@"' $W/run/rp_$name.pid $SB/envs/proxies_a3-aio/bin/python -I $W/drivers/rr_proxy.py "$@" > $W/logs/rp_$name.log 2>&1 < /dev/null & sleep 1.5; head -1 $W/logs/rp_$name.log; }
rp_down() { local pid=$(cat $W/run/rp_$1.pid); kill $pid 2>/dev/null; sleep 1; kill -9 $pid 2>/dev/null; echo "rp $1 down"; }
# summary line from a d_shape output file
summ() { awk -F': ' '/^(count|jar|upload|after_reload|after_nav_other|after_back|count_after_reconnect|after_restart_reload|session_post_status|bad_responses):/{printf "%s=%s | ", $1, substr($2,1,160)} END{print ""}' "$1"; }
# hand_run NAME VER STATIC PORT HOPS [rr_proxy extra args] : backend + rr_proxy --tls on 127.0.0.40:PORT, drive, stop
hand_run() {
  local name=$1 v=$2 st=$3 port=$4 h=$5; shift 5
  be_up be_${v}_h$h >/dev/null && rp_up $name --host 127.0.0.40 --port $port --tls $W/certs/cert.pem $W/certs/key.pem --static $W/static/$st --up http://127.0.0.1:8600 "$@" >/dev/null
  local url=https://127.0.0.40:$port/; [ $port = 443 ] && url=https://127.0.0.40/
  (cd $W/out && $DRV $url $W/hello.txt --label "$name" ${RESTART:+--restart "bash -c 'source $W/drivers/lib.sh; be_restart be_${v}_h$h'"} > $W/out/$name.txt 2>&1)
  rp_down $name >/dev/null; be_stop be_${v}_h$h >/dev/null
  echo "[$name] $(summ $W/out/$name.txt)"; grep -h "Refused a browser session\|^Warning\|Traceback\|ERROR" $W/logs/be_${v}_h$h.*.log 2>/dev/null | sort | uniq -c | head -5
}
# px_run NAME BE KIND PXNAME URL [driver args] : start backend BE (a run/BE.sh), proxy (KIND caddy|nginx), drive URL, stop both.
# RESTART=1 adds the backend restart check.
px_run() {
  local name=$1 be=$2 kind=$3 px=$4 url=$5; shift 5
  be_up $be >/dev/null || { echo "backend $be failed"; return 1; }
  if [ $kind = caddy ]; then DOMAIN=${DOMAIN:-127.0.0.40} PORT=${PORT:-3620} caddy_up $px >/dev/null; else ngx_up $px >/dev/null; fi
  (cd $W/out && $DRV $url $W/hello.txt --label "$name" ${RESTART:+--restart "bash -c 'source $W/drivers/lib.sh; be_restart $be'"} "$@" > $W/out/$name.txt 2>&1)
  if [ $kind = caddy ]; then caddy_down $px >/dev/null; else ngx_down $px >/dev/null; fi
  be_stop $be >/dev/null
  echo "[$name] $(summ $W/out/$name.txt)"; grep -h "Refused a browser session\|^Warning\|Traceback\|ERROR" $W/logs/$be.*.log 2>/dev/null | sort | uniq -c | head -5
}
# ngx_conf NAME < server-blocks   : wraps the server blocks in a prefix-local nginx.conf ($W/nginx/NAME.conf)
ngx_conf() {
  { cat <<HDR
user root;
worker_processes 1;
pid $W/nginx/$1.pid;
error_log $W/nginx/logs/$1.error.log info;
events { worker_connections 256; }
http {
  include /etc/nginx/mime.types;
  default_type application/octet-stream;
  access_log $W/nginx/logs/$1.access.log;
  client_body_temp_path $W/nginx/tmp/body; proxy_temp_path $W/nginx/tmp/proxy;
  fastcgi_temp_path $W/nginx/tmp/fcgi; uwsgi_temp_path $W/nginx/tmp/uwsgi; scgi_temp_path $W/nginx/tmp/scgi;
  ssl_certificate $W/certs/cert.pem; ssl_certificate_key $W/certs/key.pem;
  client_max_body_size 50m;
HDR
  cat; echo "}"; } > $W/nginx/$1.conf
}
