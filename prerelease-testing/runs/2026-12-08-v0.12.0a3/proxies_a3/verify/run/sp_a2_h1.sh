#!/usr/bin/env bash
export REFLEX_SECRET_KEY=qa-dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd
export GRANIAN_WORKERS=1
export REFLEX_REDIS_URL=redis://127.0.0.1:8999/2
export REFLEX_TRUSTED_PROXY_HOPS=1
n=$(( $(cat /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/run/sp_a2_h1.n 2>/dev/null || echo 0) + 1 )); echo $n > /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/run/sp_a2_h1.n
out=$(/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/bin/srv_start.sh /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/envs/ctrl-0.12.0a2 /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/sp_a2 /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/logs/sp_a2_h1.$n.log http://127.0.0.1:8981/ -- run --env prod --single-port --frontend-port 8981 --backend-port 8981)
echo "$out" | tail -2; echo "$out" | sed -n 's/^PGID=//p' > /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/run/sp_a2_h1.pgid
