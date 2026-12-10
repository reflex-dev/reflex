#!/usr/bin/env bash
# vpair.sh (verifier copy of replicas_a3/drivers/pair.sh, ports 4000 / 9002 / 9003, Redis 9019)
# vpair.sh up <ver:new|ctrl> <label> <ring1> <ring2> [proxy-script|none] [proxy-args...]
#   (MODE=dev: --env dev replicas) two `reflex run --env prod --backend-only` replicas (9002 <- ring1, 9003 <- ring2; GRANIAN_WORKERS=1, Redis 9019 db 0 new / 1 ctrl,
#   REFLEX_DEPLOY_URL=$DEPLOY_URL (default http://localhost:4000; "none" = unset), extra env passes through, e.g. QA_TTL) + proxy on
#   127.0.0.1:4000 serving fe-<ver>/.web/build/client. ring "-" = no REFLEX_SECRET_KEY. PGIDs in $V/run/pgids.
# vpair.sh rep <i> <ver> <label> <ring> : restart replica i only (SIGTERM via srv_stop.sh, then start). vpair.sh down : stop all.
set -u
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; V=$SB/apps/replicas_a3_verify; D=$V/drivers
mkdir -p $V/run
venv_of() { case $1 in new) echo $SB/envs/new;; ctrl) echo $SB/envs/ctrl-0.12.0a2;; esac; }
db_of() { case $1 in new) echo 0;; ctrl) echo 1;; esac; }
start_rep() {
  local i=$1 ver=$2 lbl=$3 ring=$4 P=$((9001+$1))
  local envs=(REFLEX_REDIS_URL=redis://localhost:9019/$(db_of $ver) GRANIAN_WORKERS=${GRANIAN_WORKERS:-1})
  [ "${DEPLOY_URL:-}" != none ] && envs+=(REFLEX_DEPLOY_URL=${DEPLOY_URL:-http://localhost:4000})
  [ "$ring" != "-" ] && envs+=(REFLEX_SECRET_KEY="$ring")
  local out; out=$(env "${envs[@]}" $SB/bin/srv_start.sh $(venv_of $ver) $V/$ver-rep$i $V/logs/$lbl-rep$i-$(date +%H%M%S).log http://localhost:$P/ping -- run $([ "${MODE:-prod}" = dev ] && echo "--env dev" || echo "--env prod") --backend-only --backend-port $P --loglevel ${LOGLEVEL:-info})
  echo "rep$i: $(echo "$out" | tail -1)"
  echo "rep$i $(echo "$out" | sed -n 's/PGID=//p')" >> $V/run/pgids
}
stop_rep() { local i=$1; local pg; pg=$(awk -v r=rep$i '$1==r{print $2}' $V/run/pgids | tail -1)
  [ -n "$pg" ] && $SB/bin/srv_stop.sh $pg >/dev/null && sed -i "/^rep$i /d" $V/run/pgids; }
case $1 in
up)
  ver=$2; lbl=$3; r1=$4; r2=$5; shift 5; px=${1:-rr_proxy.py}; [ $# -gt 0 ] && shift
  for p in 4000 9002 9003; do curl --noproxy '*' -s -m 1 -o /dev/null localhost:$p && { echo "port $p busy"; exit 1; }; done
  redis-cli -p 9019 -n $(db_of $ver) flushdb > /dev/null
  start_rep 1 $ver $lbl "$r1"; start_rep 2 $ver $lbl "$r2"
  [ "$px" = none ] && exit 0
  out=$(APPDIR=$V $D/start_bg.sh $V/logs/$lbl-proxy.log http://127.0.0.1:4000/ -- $SB/envs/replicas_a3-uv/bin/python -I $D/$px --port 4000 --host 127.0.0.1 --static $V/fe-$ver/.web/build/client --up http://127.0.0.1:9002 --up http://127.0.0.1:9003 "$@")
  echo "proxy: $(echo "$out" | tail -1)"; echo "proxy $(echo "$out" | sed -n 's/PGID=//p')" >> $V/run/pgids ;;
rep) stop_rep $2; start_rep $2 $3 $4 "$5" ;;
down)
  [ -f $V/run/pgids ] && while read n pg; do $SB/bin/srv_stop.sh $pg > /dev/null; done < $V/run/pgids; rm -f $V/run/pgids
  for p in 4000 9002 9003; do curl --noproxy '*' -s -m 1 -o /dev/null localhost:$p && echo "port $p STILL busy"; done; echo down ;;
esac
