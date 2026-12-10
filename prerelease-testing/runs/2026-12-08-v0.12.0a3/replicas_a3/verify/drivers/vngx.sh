#!/usr/bin/env bash
# vngx.sh (verifier copy of replicas_a3/drivers/ngx.sh: 127.0.0.31, upstreams 9002/9003)
# ngx.sh start <static-dir> | stop : env NGX_PORTS (default "9002 9003") upstream ports, UPOPTS (default max_fails=0; set empty for nginx defaults); nginx (prefix $W/nginx) on 127.0.0.31:443 from drivers/nginx.conf.tmpl; PGID recorded as "nginx".
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/replicas_a3_verify; N=$W/nginx
case $1 in
start) UPS=""; for p in ${NGX_PORTS:-9002 9003}; do UPS="$UPS        server 127.0.0.1:$p ${UPOPTS-max_fails=0};\n"; done
  sed -e "s|@N@|$N|g" -e "s|@STATIC@|$2|g" -e "s|@UPSTREAMS@|$UPS|" $W/drivers/nginx.conf.tmpl > $N/nginx.conf; : > $N/logs/access.log
  nginx -t -p $N/ -c $N/nginx.conf 2>&1 | tail -1
  setsid nginx -p $N/ -c $N/nginx.conf -g 'daemon off;' > $N/logs/stdout.log 2>&1 < /dev/null & sleep 1
  curl -sk --noproxy '*' -o /dev/null -w "nginx https://127.0.0.31/ -> %{http_code}\n" https://127.0.0.31/ ;;
stop) [ -f $N/nginx.pid ] && nginx -p $N/ -c $N/nginx.conf -s quit; sleep 1; [ -f $N/nginx.pid ] && kill $(cat $N/nginx.pid); echo nginx stopped ;;
esac
