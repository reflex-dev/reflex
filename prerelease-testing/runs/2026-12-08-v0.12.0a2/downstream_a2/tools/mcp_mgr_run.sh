#!/usr/bin/env bash
# Usage: mcp_mgr_run.sh <SBROOT> <venv> <memory|disk|redis> <label>
# Starts $WORK/auth/entauth (dev 3620/8620) on <SBROOT>/envs/<venv> with the given state manager, runs check_mcp_anon.py, then stops it.
SB0=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa; W=$SB0/a2/apps/downstream_a2; F=/home/user/reflex-testing/prerelease-testing/fixtures/enterprise
export SB=$1 WORK=$W/fx IDP_VENV=prev-ent VENV=$2; MGR=$3; L=$4
if [ "$MGR" = redis ]; then export REDIS=1; unset REFLEX_STATE_MANAGER_MODE; else export REDIS=0 REFLEX_STATE_MANAGER_MODE=$MGR; fi
bash $F/auth/scripts/start_app.sh dev $W/logs/entauth-$L.log
for i in $(seq 1 90); do c=$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' localhost:3620/); b=$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' localhost:8620/ping); [ "$c$b" = 200200 ] && break; sleep 4; done; echo "up fe=$c be=$b after $((i*4))s"
[ "${KEEP:-0}" = 1 ] && exit 0
cd $SB0 && ENT_DRV=downstream_a2-mcpdrv NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 timeout 300 $SB0/a2/envs/downstream_a2-mcpdrv/bin/python -I $W/fx/auth/scripts/check_mcp_anon.py http://localhost:8620 $L > $W/logs/mcp-anon-$L.txt 2>&1; echo "check rc=$?"
$SB0/bin/srv_stop.sh $(cat $W/fx/auth/run/app.pgid)
python3 -c "
import json;d=json.load(open('$W/fx/auth/logs/mcp-anon-$L.json'))
for k in ['grant','tools','count_after_bump','doubled','yields_var','bg_polls','upload_directions_status','upload_post','upload_ticket_reuse_without_header','upload_ticket_replay','uploaded_var','anon_whoami','anon_scoped_write','root_redaction','hammer_errors','hammer_final_count','isolation_tok2_uploaded']: print(k, json.dumps(d.get(k))[:260])"
grep -cE "Traceback" $W/logs/entauth-$L.log | sed 's/^/tracebacks: /'
