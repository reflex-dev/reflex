#!/usr/bin/env bash
# restart.sh <ring1> <ring2>: restart both replicas with the given REFLEX_SECRET_KEY rings
R=$(dirname "$0")
for i in 1 2; do
  P=$((8461+i))
  pkill -f "backend-port $P" ; sleep 1
done
sleep 2
KEYS=("$1" "$2")
for i in 1 2; do
  P=$((8461+i))
  APPDIR=$R/rep$i REFLEX_REDIS_URL=redis://localhost:8519 REFLEX_SECRET_KEY="${KEYS[$((i-1))]}" GRANIAN_WORKERS=1 REFLEX_DEPLOY_URL=http://localhost:3460 \
    bash $R/drivers/start_bg.sh $R/rep$i.log http://127.0.0.1:$P/ping -- /home/user/reflex/.venv/bin/reflex run --env prod --backend-only --backend-port $P --loglevel info
done
