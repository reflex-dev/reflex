#!/usr/bin/env bash
# export.sh VER : static exports into $W/static/<variant>_VER: def (default api_url), split (api_url https://api.qa.test),
# bp (backend_path /api), rr (api_url http://localhost:3460, for the replica pair behind rr_proxy.py)
set -u
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
v=$1
exp() { local var=$1; shift
  echo "=== $(date +%T) export $var $v ($*)"
  (cd $W/exp_$v && rm -rf .web/build && env REFLEX_TELEMETRY_ENABLED=false "$@" ${VENV[$v]}/bin/reflex export --frontend-only --no-zip > $W/logs/export_${var}_$v.log 2>&1) || { echo FAIL; tail -20 $W/logs/export_${var}_$v.log; return 1; }
  rm -rf $W/static/${var}_$v && cp -r $W/exp_$v/.web/build/client $W/static/${var}_$v && echo "ok -> static/${var}_$v"; }
exp def REFLEX_X=1
exp split REFLEX_API_URL=https://api.qa.test
exp bp REFLEX_BACKEND_PATH=/api
exp rr REFLEX_API_URL=http://localhost:3460
echo "=== $(date +%T) done"
