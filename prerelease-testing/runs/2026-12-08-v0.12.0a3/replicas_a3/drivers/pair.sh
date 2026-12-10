#!/usr/bin/env bash
# pair.sh up <ver:new|ctrl|prev> <label> <ring1> <ring2> [proxy-script] [proxy-args...]
#   two `reflex run --env prod --backend-only` replicas (8462 <- ring1, 8463 <- ring2; GRANIAN_WORKERS=1, Redis 8519 db by ver,
#   REFLEX_DEPLOY_URL=http://localhost:3460, extra env passed through, e.g. QA_TTL) + proxy on :3460 serving fe-<ver> export.
#   ring "-" = no REFLEX_SECRET_KEY. PGIDs go to $W/run/pgids. proxy-script default rr_proxy.py.
# pair.sh rep <i> <ver> <label> <ring> : (re)start replica i only (rolling restart); stops the old one first.
# pair.sh down : stop everything recorded in $W/run/pgids.
set -u
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/replicas_a3; D=$W/drivers
mkdir -p $W/run
venv_of() { case $1 in new) echo $SB/envs/new;; ctrl) echo $SB/envs/ctrl-0.12.0a2;; prev) echo $SB/envs/prev;; esac; }
db_of() { case $1 in new) echo 0;; ctrl) echo 1;; prev) echo 2;; esac; }
start_rep() { # i ver label ring
  local i=$1 ver=$2 lbl=$3 ring=$4 P=$((8461+$1))
  local envs=(REFLEX_REDIS_URL=redis://localhost:8519/$(db_of $ver) GRANIAN_WORKERS=${GRANIAN_WORKERS:-1})
  [ "${DEPLOY_URL:-}" != none ] && envs+=(REFLEX_DEPLOY_URL=${DEPLOY_URL:-http://localhost:3460})
  [ "$ring" != "-" ] && envs+=(REFLEX_SECRET_KEY="$ring")
  local out; out=$(env "${envs[@]}" $SB/bin/srv_start.sh $(venv_of $ver) $W/$ver-rep$i $W/logs/$lbl-rep$i-$(date +%H%M%S).log http://localhost:$P/ping -- run --env prod --backend-only --backend-port $P --loglevel ${LOGLEVEL:-info})
  echo "rep$i: $(echo "$out" | tail -1)"
  echo "rep$i $(echo "$out" | sed -n 's/PGID=//p')" >> $W/run/pgids
}
stop_rep() { local i=$1; local pg; pg=$(awk -v r=rep$i '$1==r{print $2}' $W/run/pgids | tail -1)
  [ -n "$pg" ] && $SB/bin/srv_stop.sh $pg >/dev/null && sed -i "/^rep$i /d" $W/run/pgids; }
case $1 in
up)
  ver=$2; lbl=$3; r1=$4; r2=$5; shift 5; px=${1:-rr_proxy.py}; [ $# -gt 0 ] && shift
  for p in 3460 8462 8463; do curl --noproxy '*' -s -m 1 -o /dev/null localhost:$p && { echo "port $p busy"; exit 1; }; done
  redis-cli -p 8519 -n $(db_of $ver) flushdb > /dev/null
  start_rep 1 $ver $lbl "$r1"; start_rep 2 $ver $lbl "$r2"
  [ "$px" = none ] && exit 0
  out=$(APPDIR=$W $D/start_bg.sh $W/logs/$lbl-proxy.log http://127.0.0.1:3460/ -- $SB/envs/replicas_a3-uv/bin/python -I $D/$px --port 3460 --host 127.0.0.1 --static $W/fe-$ver/.web/build/client --up http://127.0.0.1:8462 --up http://127.0.0.1:8463 "$@")
  echo "proxy: $(echo "$out" | tail -1)"; echo "proxy $(echo "$out" | sed -n 's/PGID=//p')" >> $W/run/pgids ;;
rep) stop_rep $2; start_rep $2 $3 $4 "$5" ;;
stoprep) stop_rep $2 ;;
down)
  [ -f $W/run/pgids ] && while read n pg; do $SB/bin/srv_stop.sh $pg > /dev/null; done < $W/run/pgids; rm -f $W/run/pgids
  for p in 3460 8462 8463; do curl --noproxy '*' -s -m 1 -o /dev/null localhost:$p && echo "port $p STILL busy"; done; echo down ;;
esac
