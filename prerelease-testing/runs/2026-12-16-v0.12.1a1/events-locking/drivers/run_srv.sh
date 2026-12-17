#!/usr/bin/env bash
# usage: run_srv.sh <venv:new|prev> <label> <port> [ENV=VAL ...]   — prod server with Redis on 8159; prints PGID.
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
W=$SB/apps/events-locking; V=$1; LABEL=$2; PORT=$3; shift 3
APP=$W/app; [ "$V" = prev ] && APP=$W/app_prev
[ "$V" = prev ] && rsync -a --exclude .web --exclude .states --exclude __pycache__ --exclude reflex.lock --exclude uploaded_files $W/app/ $APP/
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$HOME/.bun/bin:$PATH
mkdir -p $W/runout/$LABEL
redis-cli -p 8159 flushdb > /dev/null
for kv in "$@"; do export "$kv"; done
export EXPECT_VENV=$V EVLOCK_OUT=$W/runout/$LABEL REFLEX_REDIS_URL=redis://localhost:8159 REFLEX_API_URL=http://localhost:$PORT PYTHONWARNINGS=default
$SB/bin/srv_start.sh $SB/envs/$V $APP $W/logs/$LABEL.log http://localhost:$PORT/ 400 -- run --env prod --frontend-port $PORT --backend-port $PORT --loglevel debug | tail -2
