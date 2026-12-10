#!/usr/bin/env bash
export REFLEX_SECRET_KEY=qa-dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd
export GRANIAN_WORKERS=1
export REFLEX_REDIS_URL=redis://127.0.0.1:8999/1
export REFLEX_API_URL=https://api.qa.test
export REFLEX_DEPLOY_URL=https://app.qa.test
n=$(( $(cat /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/run/split_doc_a3.n 2>/dev/null || echo 0) + 1 )); echo $n > /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/run/split_doc_a3.n
out=$(/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/bin/srv_start.sh /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/envs/new /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/be_a3 /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/logs/split_doc_a3.$n.log http://127.0.0.1:8980/ping -- run --env prod --backend-only --backend-port 8980)
echo "$out" | tail -2; echo "$out" | sed -n 's/^PGID=//p' > /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/proxies_a3_verify/run/split_doc_a3.pgid
