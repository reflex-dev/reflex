#!/usr/bin/env bash
# usage: ngx_variant_run.sh <variant> <label> <backend log>   (nginx already running with $V/nginx prefix)
# regenerates nginx.conf for <variant>, reloads nginx, echoes what the backend sees, runs the Chromium cookie matrix,
# then prints the new backend-log warning lines and the nginx access-log lines of this run.
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; V=$SB/apps/sessions_a3_verify
VAR=$1; LAB=$2; BLOG=$3
$V/nginx/gen.sh "$VAR" >/dev/null && nginx -p $V/nginx/ -c $V/nginx/nginx.conf -s reload 2>/dev/null; sleep 1
before=$(wc -l < $V/nginx/access.log); bl=$(wc -l < "$BLOG")
{
echo "### variant=$VAR label=$LAB"
echo "backend sees: $(curl -sk --noproxy '*' https://127.0.0.21/api/seen -H 'Origin: https://127.0.0.21')"
echo "curl exchange (garbage credential; 403=untrusted origin, 401=trusted): $(curl -sk --noproxy '*' -o - -w ' HTTP%{http_code}' -X POST https://127.0.0.21/_reflex/session -H 'Content-Type: application/json' -H 'Origin: https://127.0.0.21' -d '{"session_token":"qa-garbage"}')"
cd $V/drivers && NO_PROXY=localhost,127.0.0.1,127.0.0.21 no_proxy=localhost,127.0.0.1,127.0.0.21 timeout 180 $SB/envs/driver/bin/python d_cookie_matrix.py https://127.0.0.21/ https://127.0.0.21 $V/out/hello.txt --ignore-cert 2>&1
echo "--- backend log (new lines, warnings/errors):"
tail -n +$((bl+1)) "$BLOG" | grep -v "^$" | grep -i -A3 "warn\|error\|traceback\|refused\|rejected" | cut -c1-300
echo "--- nginx access (this run):"
tail -n +$((before+1)) $V/nginx/access.log | grep -E "_reflex/session|_upload|_event" | cut -c1-160
} 2>&1 | tee $V/out/ngx-$LAB.txt
