#!/usr/bin/env bash
# usage: proxy_run.sh <label> <backend log>   (whatever proxy currently serves https://127.0.0.21/)
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; V=$SB/apps/sessions_a3_verify
LAB=$1; BLOG=$2
{
echo "### label=$LAB"
echo "backend sees: $(curl -sk --noproxy '*' https://127.0.0.21/api/seen -H 'Origin: https://127.0.0.21')"
echo "curl exchange (garbage credential; 403=untrusted origin, 401=trusted): $(curl -sk --noproxy '*' -o - -w ' HTTP%{http_code}' -X POST https://127.0.0.21/_reflex/session -H 'Content-Type: application/json' -H 'Origin: https://127.0.0.21' -d '{"session_token":"qa-garbage"}')"
cd $V/drivers && NO_PROXY=localhost,127.0.0.1,127.0.0.21 no_proxy=localhost,127.0.0.1,127.0.0.21 timeout 180 $SB/envs/driver/bin/python d_cookie_matrix.py https://127.0.0.21/ https://127.0.0.21 $V/out/hello.txt --ignore-cert 2>&1
sleep 1
echo "--- backend log warnings so far:"
grep -A6 "^Warning" "$BLOG" | cut -c1-200
} 2>&1 | tee $V/out/$LAB.txt
