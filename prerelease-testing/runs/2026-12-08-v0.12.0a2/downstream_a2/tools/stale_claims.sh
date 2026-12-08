#!/usr/bin/env bash
# Usage: stale_claims.sh <label>  (app already running on 3620/8620; Redis+IdP via infra.sh)
# IdP restarted with 15 s token lifetime -> OAuth flow (alice) -> wait 25 s -> IdP killed -> retrieve_state + MCP whoami -> IdP restored.
SB0=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB0/a2/apps/downstream_a2; F=/home/user/reflex-testing/prerelease-testing/fixtures/enterprise
L=$1; export SB=$SB0/a2 WORK=$W/fx IDP_VENV=prev-ent
bash $F/auth/bin/infra.sh restart-oidc 15 | tail -1
R="env ENT_DRV=downstream_a2-mcpdrv NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 timeout 200 $SB0/a2/envs/downstream_a2-mcpdrv/bin/python -I $W/fx/auth/scripts/mcp_oauth_a2.py http://localhost:8620 $L"
cd $SB0 && $R flow > $W/logs/stale-$L-flow.txt 2>&1; echo "flow rc=$?"; grep -E "Error|error" $W/logs/stale-$L-flow.txt | tail -3 | cut -c1-300
python3 -c "import json;d=json.load(open('$W/fx/auth/logs/mcp-oauth-a2-$L-flow.json'));print('flow retrieve:', d['rest']['retrieve_state']['status'], d['mcp']['whoami_result'])"
T=$(python3 -c "import json;print(json.load(open('$W/fx/auth/run/oauth-tokens-$L.json'))['access_token'])")
snap() { curl -s --noproxy '*' -o $W/out/stale-$L-$1.json -w "retrieve_state[$1] HTTP %{http_code}\n" -X POST -H "Authorization: Bearer $T" -H 'content-type: application/json' -d '{}' localhost:8620/_reflex/retrieve_state; python3 -c "
import json;d=json.load(open('$W/out/stale-$L-$1.json'))
print('  body:', json.dumps(d)[:200] if 'error' in d or 'detail' in d else {k.split('.')[-1]: {kk: v.get(kk) for kk in ('admin_view','async_admin_view','secret_view','whoami_result','private_note') if kk in v} for k, v in d.items() if 'flow_state' in k or 'agent_state' in k})"; }
snap fresh
sleep 25
for q in $(lsof -t -iTCP:8638 -sTCP:LISTEN 2>/dev/null); do kill $q; done; sleep 1
snap expired-idp-down
cd $SB0 && $R whoami 2>&1 | tail -c 400; echo
bash $F/auth/bin/infra.sh restart-oidc 3600 | tail -1
snap idp-back
