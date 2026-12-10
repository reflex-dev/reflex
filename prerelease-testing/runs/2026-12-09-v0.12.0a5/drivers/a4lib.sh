# source me: 0.12.0a4 re-gate helpers (bash), adapted from proxies_a3/verify/drivers/v_lib.sh.
# Versions: a3 = PyPI 0.12.0a3 (control), pre = train + main + #8186 built locally, fix1 = a3 + #8186's first commit
# (no Sec-Fetch-Site guard: positive control for the fixation check), a4 = PyPI 0.12.0a4.
# Ports: backend-only 8780, single-port 8781, Redis 8799; app proxies on 127.0.0.42:443, attacker site on 127.0.0.43:443.
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/a4gate
IP=127.0.0.42; IP2=127.0.0.43
KEY=qa-$(printf 'e%.0s' {1..64})
declare -A VENV=([a3]=$SB/envs/new [pre]=$SB/envs/pre-a4 [fix1]=$SB/envs/fix1 [a4]=$SB/envs/a4 [a5]=$SB/envs/a5)
declare -A RDB=([a3]=1 [pre]=2 [fix1]=3 [a4]=4 [a5]=5)
# git ref whose docker-example Caddyfile each version ships
declare -A GREF=([a3]=v0.12.0a3 [pre]=HEAD [fix1]=v0.12.0a3 [a4]=${A4_TAG:-v0.12.0a4} [a5]=v0.12.0a5)
declare -A GDIR=([a3]=/home/user/reflex [pre]=/home/user/reflex-a4pre [fix1]=/home/user/reflex [a4]=/home/user/reflex [a5]=/home/user/reflex)
NOPX="env NO_PROXY=localhost,127.0.0.1,$IP,$IP2 no_proxy=localhost,127.0.0.1,$IP,$IP2"
PY="$SB/envs/driver/bin/python -I"
DRV="$NOPX $PY $W/drivers/v_drive.py"
curlq() { curl --noproxy "*" -sk -m5 "$@"; }

# be_def NAME VER APPDIR WAITURL [ENV=VAL ...] -- <reflex args>  : writes $W/run/NAME.sh (re-runnable, logs NAME.<n>.log)
be_def() {
  local name=$1 ver=$2 app=$3 url=$4; shift 4
  local envs=(); while [ $# -gt 0 ] && [ "$1" != "--" ]; do envs+=("$1"); shift; done; shift
  { echo '#!/usr/bin/env bash'
    printf 'export %q\n' REFLEX_SECRET_KEY=$KEY GRANIAN_WORKERS=1 REFLEX_TELEMETRY_ENABLED=false REFLEX_REDIS_URL=redis://127.0.0.1:8799/${RDB[$ver]} "${envs[@]}"
    echo "n=\$(( \$(cat $W/run/$name.n 2>/dev/null || echo 0) + 1 )); echo \$n > $W/run/$name.n"
    echo "out=\$($SB/bin/srv_start.sh ${VENV[$ver]} $app $W/logs/$name.\$n.log $url -- $*)"
    echo "echo \"\$out\" | tail -2; echo \"\$out\" | sed -n 's/^PGID=//p' > $W/run/$name.pgid"; } > $W/run/$name.sh
  chmod +x $W/run/$name.sh
}
be_up() { bash $W/run/$1.sh; }
be_stop() { [ -s $W/run/$1.pgid ] && $SB/bin/srv_stop.sh $(cat $W/run/$1.pgid); : > $W/run/$1.pgid; }
be_restart() { be_stop $1 >/dev/null; be_up $1; }
# standard backends of one version: sp_V_hH (single port 8781), be_V_hH (backend-only 8780), plus extras
be_std() {
  local v=$1
  for h in 0 1; do
    be_def sp_${v}_h$h $v $W/sp_$v http://127.0.0.1:8781/ REFLEX_TRUSTED_PROXY_HOPS=$h -- run --env prod --single-port --frontend-port 8781 --backend-port 8781
    be_def be_${v}_h$h $v $W/be_$v http://127.0.0.1:8780/ping REFLEX_TRUSTED_PROXY_HOPS=$h -- run --env prod --backend-only --backend-port 8780
  done
  be_def sp_${v}_h1_deploy $v $W/sp_$v http://127.0.0.1:8781/ REFLEX_TRUSTED_PROXY_HOPS=1 REFLEX_DEPLOY_URL=https://$IP -- run --env prod --single-port --frontend-port 8781 --backend-port 8781
  be_def sp_${v}_h1_cors $v $W/sp_$v http://127.0.0.1:8781/ REFLEX_TRUSTED_PROXY_HOPS=1 'REFLEX_CORS_ALLOWED_ORIGINS=*' -- run --env prod --single-port --frontend-port 8781 --backend-port 8781
  be_def split_${v} $v $W/be_$v http://127.0.0.1:8780/ping REFLEX_API_URL=https://api.qa.test REFLEX_DEPLOY_URL=https://app.qa.test -- run --env prod --backend-only --backend-port 8780
  be_def bp_${v} $v $W/be_$v http://127.0.0.1:8780/api/ping REFLEX_BACKEND_PATH=/api -- run --env prod --backend-only --backend-port 8780
}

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
  log_format qa '\$remote_addr "\$request" \$status host=\$host xfh="\$http_x_forwarded_host" origin="\$http_origin" sfs="\$http_sec_fetch_site"';
  access_log $W/nginx/logs/$1.access.log qa;
  client_body_temp_path $W/nginx/tmp/body; proxy_temp_path $W/nginx/tmp/proxy;
  fastcgi_temp_path $W/nginx/tmp/fcgi; uwsgi_temp_path $W/nginx/tmp/uwsgi; scgi_temp_path $W/nginx/tmp/scgi;
  ssl_certificate $W/certs/cert.pem; ssl_certificate_key $W/certs/key.pem;
  client_max_body_size 50m;
HDR
  cat; echo "}"; } > $W/nginx/$1.conf
}
ngx_up() { nginx -p $W/nginx/ -c $W/nginx/$1.conf -t 2>&1 | tail -1 && nginx -p $W/nginx/ -c $W/nginx/$1.conf; }
ngx_down() { local pid=$(cat $W/nginx/$1.pid 2>/dev/null); nginx -p $W/nginx/ -c $W/nginx/$1.conf -s quit 2>&1; sleep 1.5; [ -n "$pid" ] && kill -0 $pid 2>/dev/null && kill $pid; true; }

# Caddy: caddy_mk NAME VER TAGPATH UPSTREAM ROOT -> tag file of VER with ONLY upstream, root and a global block changed
caddy_global() { printf '{\n\tadmin off\n\tdefault_bind %s\n\tskip_install_trust\n\tauto_https disable_redirects\n}\n\n' $IP; }
caddy_mk() {
  local name=$1 ver=$2 tagpath=$3 up=$4 root=$5
  { caddy_global
    git -C ${GDIR[$ver]} show ${GREF[$ver]}:$tagpath | sed -e "s#reverse_proxy app:8000#reverse_proxy $up#" -e "s#reverse_proxy localhost:8000#reverse_proxy $up#" -e "s#root \* /srv#root * $root#"; } > $W/caddy/$name.Caddyfile
}
caddy_up() {
  (cd $W/caddy && DOMAIN=${DOMAIN:-$IP} XDG_DATA_HOME=$W/caddy/data XDG_CONFIG_HOME=$W/caddy/data setsid bash -c 'echo $$ > "$0"; exec "$@"' $W/run/caddy_$1.pid caddy run --config $W/caddy/$1.Caddyfile --adapter caddyfile > $W/logs/caddy_$1.log 2>&1 < /dev/null &)
  sleep 3; grep -c '"level":"error"' $W/logs/caddy_$1.log | sed 's/^/caddy errors at start: /'; }
caddy_down() { local pid=$(cat $W/run/caddy_$1.pid); kill $pid 2>/dev/null; sleep 1.5; kill -0 $pid 2>/dev/null && kill -9 $pid; true; }

summ() { awk -F': ' '/^(count|upload|after_reload|after_nav_other|after_back|tab2_after_reload|tab1_reload_after_tab2|ctx2_after_reload|ctx2_upload|same_token|count_after_reconnect|after_restart_reload|session_post|upload_status):/{printf "%s=%s | ", $1, substr($2,1,120)} END{print ""}' "$1"; }
blogs() { # be n0 -> backend log files since n0
  local be=$1 n0=$2 n1=$(cat $W/run/$1.n) i; for ((i=n0+1; i<=n1; i++)); do echo $W/logs/$be.$i.log; done; }
warns() { grep -h "Refused a browser session\|Rejected an event websocket\|Traceback\|panicked\|ERROR" "$@" 2>/dev/null | cut -c1-260 | sort | uniq -c | head -6; }
px_up() { if [ $1 = caddy ]; then caddy_up $2 >/dev/null; else ngx_up $2 >/dev/null; fi; }
px_down() { if [ $1 = caddy ]; then caddy_down $2; else ngx_down $2 >/dev/null; fi; }
# run_px NAME BE KIND PX URL [driver args]: backend BE, proxy (caddy|nginx PX), drive URL with v_drive.py, stop both. RESTART=1 adds a restart.
run_px() {
  local name=$1 be=$2 kind=$3 px=$4 url=$5; shift 5
  local n0=$(cat $W/run/$be.n 2>/dev/null || echo 0)
  be_up $be >/dev/null || { echo "backend $be failed"; return 1; }
  px_up $kind $px
  (cd $W/out && $DRV $url $W/hello.txt --label "$name" ${RESTART:+--restart "bash -c 'source $W/drivers/a4lib.sh; be_restart $be'"} "$@" > $W/out/$name.txt 2>&1)
  px_down $kind $px; be_stop $be >/dev/null
  echo "[$name] $(summ $W/out/$name.txt)"
  warns $(blogs $be $n0)
}
# fixapp backends (dev single process is enough: these fixes are in the frontend/runtime, not deployment)
be_fix() { local v=$1
  be_def fix_${v} $v $W/fix_$v http://127.0.0.1:8781/ -- run --env prod --single-port --frontend-port 8781 --backend-port 8781
  be_def fix_${v}_routes $v $W/fix_$v http://127.0.0.1:8781/ REFLEX_ADD_ALL_ROUTES_ENDPOINT=1 -- run --env prod --single-port --frontend-port 8781 --backend-port 8781
  be_def fix_${v}_shot $v $W/fix_$v http://127.0.0.1:8781/ QA_SCREENSHOT=1 -- run --env prod --single-port --frontend-port 8781 --backend-port 8781
}
