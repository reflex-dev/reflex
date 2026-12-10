#!/usr/bin/env bash
# g_fixes.sh VER : the five fixes main gained after a3 (#8180 #8181 #8182 #8183; #8176 is lockfile/versioning only)
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
v=$1
be_fix $v
redis-cli -p 8799 -n ${RDB[$v]} flushdb > /dev/null
n0=$(cat $W/run/fix_$v.n 2>/dev/null || echo 0)
be_up fix_$v > /dev/null || { echo "fixapp failed to start"; tail -30 $W/logs/fix_$v.$(cat $W/run/fix_$v.n).log; exit 1; }
echo "== G7 browser ($v)"
$NOPX $PY $W/drivers/g7_fix.py http://127.0.0.1:8781 http://127.0.0.1:8781 2>&1 | sed 's/^/  /' | tee $W/out/G7_browser_$v.txt
echo "  files in the upload dir: $(cd $W/fix_$v/uploaded_files 2>/dev/null && find . -type f | sort | tr '\n' ' ')"
echo "== G7 endpoints, default config ($v)"
for path in /_all_routes /_active_connections /_clone_state; do echo "  GET $path -> $(curlq -o /dev/null -w '%{http_code}' http://127.0.0.1:8781$path)"; done
be_stop fix_$v > /dev/null
warns $(blogs fix_$v $n0) | sed 's/^/  log: /'
echo "== G7 endpoints with REFLEX_ADD_ALL_ROUTES_ENDPOINT=1 ($v)"
n0=$(cat $W/run/fix_${v}_routes.n 2>/dev/null || echo 0)
be_up fix_${v}_routes > /dev/null 2>&1 && { echo "  GET /_all_routes -> $(curlq -o $W/out/allroutes_$v.txt -w "%{http_code}" http://127.0.0.1:8781/_all_routes) $(head -c 160 $W/out/allroutes_$v.txt | grep -v DOCTYPE)"; be_stop fix_${v}_routes > /dev/null; }
grep -ih "all_routes\|deprecat\|unknown env\|warning" $(blogs fix_${v}_routes $n0) | head -3 | cut -c1-240 | sed 's/^/  log: /'
echo "== G7 rxconfig listing rx.plugins._ScreenshotPlugin ($v)"
n0=$(cat $W/run/fix_${v}_shot.n 2>/dev/null || echo 0)
if be_up fix_${v}_shot > /dev/null 2>&1 && curlq -o /dev/null http://127.0.0.1:8781/ping; then
  for path in /_active_connections /_clone_state; do echo "  GET $path -> $(curlq -o /dev/null -w '%{http_code}' http://127.0.0.1:8781$path)"; done
  be_stop fix_${v}_shot > /dev/null
else echo "  backend did not start"; be_stop fix_${v}_shot > /dev/null 2>&1; fi
grep -h "Error\|error:\|_ScreenshotPlugin" $(blogs fix_${v}_shot $n0) | grep -v "^\s*$" | tail -4 | cut -c1-260 | sed 's/^/  log: /'
echo "== G8 rx.html / rx.markdown sanitizing (#8185) ($v)"
n0=$(cat $W/run/fix_$v.n 2>/dev/null || echo 0)
be_up fix_$v > /dev/null 2>&1 || echo "  fixapp failed to start"
$NOPX $PY $W/drivers/g8_san.py http://127.0.0.1:8781 2>&1 | cut -c1-600 | sed 's/^/  /' | tee $W/out/G8_san_$v.txt
be_stop fix_$v > /dev/null
warns $(blogs fix_$v $n0) | sed 's/^/  log: /'
