#!/usr/bin/env bash
export REFLEX_SECRET_KEY=qa-cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc
export GRANIAN_WORKERS=1
export REFLEX_TRUSTED_PROXY_HOPS=1
export REFLEX_REDIS_URL=redis://127.0.0.1:8639/1
export REFLEX_DEPLOY_URL=https://127.0.0.40
n=$(( $(cat /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/run/sp_a3_h1_deploy.n 2>/dev/null || echo 0) + 1 )); echo $n > /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/run/sp_a3_h1_deploy.n
out=$(/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/bin/srv_start.sh /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/envs/new /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/sp_a3 /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/logs/sp_a3_h1_deploy.$n.log http://127.0.0.1:8610/ping -- run --env prod --single-port --frontend-port 8610 --backend-port 8610)
echo "$out" | tail -3; echo "$out" | sed -n 's/^PGID=//p' > /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/run/sp_a3_h1_deploy.pgid
