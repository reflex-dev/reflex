#!/usr/bin/env bash
# usage: run_srv.sh <new|prev> <label> <port> [ENV=VAL ...]
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa; W=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-a255cd17-9a001ddf64ec1a06/515e557f-e49e-45bb-a3da-3ef3222dd819/scratchpad/rt; V=$1; LABEL=$2; PORT=$3; shift 3
export PATH=$HOME/.reflex/.nvm/versions/node/v22.22.3/bin:$HOME/.bun/bin:$PATH
mkdir -p $W/runout/$LABEL
redis-cli -p 6390 flushdb > /dev/null
for kv in "$@"; do export "$kv"; done
export EXPECT_VENV=$V EVLOCK_OUT=$W/runout/$LABEL REFLEX_REDIS_URL=redis://localhost:6390 REFLEX_API_URL=http://localhost:$PORT PYTHONWARNINGS=default
$SB/bin/srv_start.sh $SB/envs/$V $W/app_$V $W/logs/$LABEL.log http://localhost:$PORT/ 400 -- run --env prod --frontend-port $PORT --backend-port $PORT --loglevel debug | tail -2
