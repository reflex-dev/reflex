#!/usr/bin/env bash
# single.sh start <ver:new|ctrl|prev> <label> <ring|-> | stop : single-port prod `reflex run --env prod` on :3466 (REFLEX_API_URL=http://localhost:3466),
#   Redis 8519 db 3/4/5 (new/ctrl/prev; NOT flushed on start, so restarts keep state), GRANIAN_WORKERS default 1, QA_* knobs pass through. PGID in $W/run/single.
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/replicas_a3
venv_of() { case $1 in new) echo $SB/envs/new;; ctrl) echo $SB/envs/ctrl-0.12.0a2;; prev) echo $SB/envs/prev;; esac; }
db_of() { case $1 in new) echo 3;; ctrl) echo 4;; prev) echo 5;; esac; }
mkdir -p $W/run
case $1 in
start) envs=(REFLEX_API_URL=http://localhost:3466 REFLEX_REDIS_URL=redis://localhost:8519/$(db_of $2) GRANIAN_WORKERS=${GRANIAN_WORKERS:-1})
  [ "$4" != "-" ] && envs+=(REFLEX_SECRET_KEY="$4")
  out=$(env "${envs[@]}" $SB/bin/srv_start.sh $(venv_of $2) $W/$2-single $W/logs/$3-$(date +%H%M%S).log http://localhost:3466/ping -- run --env prod --frontend-port 3466 --backend-port 3466 --loglevel info)
  echo "$out" | tail -1; echo "$out" | sed -n 's/PGID=//p' > $W/run/single ;;
stop) [ -s $W/run/single ] && $SB/bin/srv_stop.sh $(cat $W/run/single) && : > $W/run/single ;;
esac
