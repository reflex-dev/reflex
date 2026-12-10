# source me: proxies_a3 VERIFIER helpers (bash). Ports: backend-only 8980, single-port 8981, Redis 8999,
# proxies on 127.0.0.41:443 (and 127.0.0.41:3990 for the non-default-port check).
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/proxies_a3_verify
IP=127.0.0.41
KEY=qa-$(printf 'd%.0s' {1..64})
declare -A VENV=([a3]=$SB/envs/new [a2]=$SB/envs/ctrl-0.12.0a2 [011]=$SB/envs/prev)
declare -A RDB=([a3]=1 [a2]=2 [011]=3)
DRV="env NO_PROXY=localhost,127.0.0.1,$IP no_proxy=localhost,127.0.0.1,$IP $SB/envs/driver/bin/python -I $W/drivers/v_drive.py"

# be_def NAME VER APPDIR WAITURL [ENV=VAL ...] -- <reflex args>  : writes $W/run/NAME.sh (re-runnable, logs NAME.<n>.log)
be_def() {
  local name=$1 ver=$2 app=$3 url=$4; shift 4
  local envs=(); while [ $# -gt 0 ] && [ "$1" != "--" ]; do envs+=("$1"); shift; done; shift
  { echo '#!/usr/bin/env bash'
    printf 'export %q\n' REFLEX_SECRET_KEY=$KEY GRANIAN_WORKERS=1 REFLEX_REDIS_URL=redis://127.0.0.1:8999/${RDB[$ver]} "${envs[@]}"
    echo "n=\$(( \$(cat $W/run/$name.n 2>/dev/null || echo 0) + 1 )); echo \$n > $W/run/$name.n"
    echo "out=\$($SB/bin/srv_start.sh ${VENV[$ver]} $app $W/logs/$name.\$n.log $url -- $*)"
    echo "echo \"\$out\" | tail -2; echo \"\$out\" | sed -n 's/^PGID=//p' > $W/run/$name.pgid"; } > $W/run/$name.sh
  chmod +x $W/run/$name.sh
}
be_up() { bash $W/run/$1.sh; }
be_stop() { [ -s $W/run/$1.pgid ] && $SB/bin/srv_stop.sh $(cat $W/run/$1.pgid); : > $W/run/$1.pgid; }
be_restart() { be_stop $1 >/dev/null; be_up $1; }

# nginx: ngx_conf NAME < server blocks ; ngx_up NAME ; ngx_down NAME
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
ngx_up() { nginx -p $W/nginx/ -c $W/nginx/$1.conf -t 2>&1 | tail -1 && nginx -p $W/nginx/ -c $W/nginx/$1.conf; }
ngx_down() { local pid=$(cat $W/nginx/$1.pid 2>/dev/null); nginx -p $W/nginx/ -c $W/nginx/$1.conf -s quit 2>&1; sleep 1.5; [ -n "$pid" ] && kill -0 $pid 2>/dev/null && kill $pid; true; }

# Caddy: caddy_mk NAME TAGPATH UPSTREAM ROOT  -> $W/caddy/NAME.Caddyfile = tag file with ONLY upstream, root and a global block changed
caddy_mk() {
  local name=$1 tagpath=$2 up=$3 root=$4
  { printf '{\n\tadmin off\n\tdefault_bind %s\n\tskip_install_trust\n\tauto_https disable_redirects\n}\n\n' $IP
    git -C /home/user/reflex show v0.12.0a3:$tagpath | sed -e "s#reverse_proxy app:8000#reverse_proxy $up#" -e "s#reverse_proxy localhost:8000#reverse_proxy $up#" -e "s#root \* /srv#root * $root#"; } > $W/caddy/$name.Caddyfile
}
caddy_up() { # NAME, env DOMAIN/PORT taken from the caller
  (cd $W/caddy && XDG_DATA_HOME=$W/caddy/data XDG_CONFIG_HOME=$W/caddy/data setsid bash -c 'echo $$ > "$0"; exec "$@"' $W/run/caddy_$1.pid caddy run --config $W/caddy/$1.Caddyfile --adapter caddyfile > $W/logs/caddy_$1.log 2>&1 < /dev/null &)
  sleep 3; grep -c '"level":"error"' $W/logs/caddy_$1.log | sed 's/^/caddy errors at start: /'; }
caddy_down() { local pid=$(cat $W/run/caddy_$1.pid); kill $pid 2>/dev/null; sleep 1.5; kill -0 $pid 2>/dev/null && kill -9 $pid; true; }

summ() { awk -F': ' '/^(count|upload|after_reload|after_nav_other|after_back|tab2_after_reload|tab1_reload_after_tab2|ctx2_after_reload|ctx2_upload|same_token|count_after_reconnect|after_restart_reload|session_post|upload_status):/{printf "%s=%s | ", $1, substr($2,1,120)} END{print ""}' "$1"; }
# run_px NAME BE KIND PX URL [driver args]: backend BE (run/BE.sh), proxy (caddy|nginx PX), drive URL, stop both. RESTART=1 adds restart.
run_px() {
  local name=$1 be=$2 kind=$3 px=$4 url=$5; shift 5
  local n0=$(cat $W/run/$be.n 2>/dev/null || echo 0)
  be_up $be >/dev/null || { echo "backend $be failed"; return 1; }
  if [ $kind = caddy ]; then DOMAIN=${DOMAIN:-$IP} caddy_up $px >/dev/null; else ngx_up $px >/dev/null; fi
  (cd $W/out && $DRV $url $W/hello.txt --label "$name" ${RESTART:+--restart "bash -c 'source $W/drivers/v_lib.sh; be_restart $be'"} "$@" > $W/out/$name.txt 2>&1)
  if [ $kind = caddy ]; then caddy_down $px; else ngx_down $px >/dev/null; fi
  be_stop $be >/dev/null
  echo "[$name] $(summ $W/out/$name.txt)"
  local n1=$(cat $W/run/$be.n) logs=(); for ((i=n0+1; i<=n1; i++)); do logs+=($W/logs/$be.$i.log); done
  echo "  backend logs: ${logs[*]##*/}"
  grep -h "Refused a browser session\|Rejected an event websocket\|Traceback\|panicked" "${logs[@]}" 2>/dev/null | cut -c1-260 | sort | uniq -c | head -5
}
