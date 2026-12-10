#!/bin/bash
# usage: run.sh <label> <hops>
S=/tmp/claude-0/-home-user/fdac6867-108d-50f9-b462-c3273a9c45c9/scratchpad/e2e
cd $S/xfhapp
REFLEX_TRUSTED_PROXY_HOPS=$2 REFLEX_SECRET_KEY=qa-$(printf 'a%.0s' {1..64}) /home/user/reflex/.venv/bin/reflex run --env prod --single-port --frontend-port 8610 --backend-port 8610 > $S/backend-$1.log 2>&1 &
BE=$!
QA_BIND=127.0.0.40 QA_HOST_REWRITE=1 python3 $S/proxy.py 443 8610 $S/cert.pem $S/key.pem > $S/proxy-$1.log 2>&1 &
PX=$!
for i in $(seq 1 600); do curl -sf --noproxy '*' -o /dev/null http://127.0.0.1:8610/ping && break; sleep 1; done
sleep 2
(cd $S && node drive.js https://127.0.0.40/) > $S/result-$1.json 2>&1
kill $PX; pkill -P $BE; kill $BE; sleep 2; pkill -f "reflex run --env prod" ; pkill -f granian; sleep 1
cat $S/result-$1.json
echo "--- backend warnings"; grep -iA4 "warning\|refused\|rejected" $S/backend-$1.log | head -20
