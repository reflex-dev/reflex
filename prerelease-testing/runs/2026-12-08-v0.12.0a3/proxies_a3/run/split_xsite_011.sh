#!/usr/bin/env bash
export REFLEX_SECRET_KEY=qa-cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc
export GRANIAN_WORKERS=1
export REFLEX_REDIS_URL=redis://127.0.0.1:8639/3
export REFLEX_API_URL=https://api.qa.test
export REFLEX_DEPLOY_URL=https://app.other.test
n=$(( $(cat /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/run/split_xsite_011.n 2>/dev/null || echo 0) + 1 )); echo $n > /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/run/split_xsite_011.n
out=$(/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/bin/srv_start.sh /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/envs/prev /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/be_011 /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/logs/split_xsite_011.$n.log http://127.0.0.1:8600/ping -- run --env prod --backend-only --backend-port 8600)
echo "$out" | tail -3; echo "$out" | sed -n 's/^PGID=//p' > /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3/run/split_xsite_011.pgid
