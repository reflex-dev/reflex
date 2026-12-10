#!/usr/bin/env bash
# v_export.sh: static exports for the proxies_a3 verifier into $W/static/<variant>_<ver>
# def = default api_url (as docker-example/production-compose builds it), split = api_url https://api.qa.test, bp = backend_path /api
set -u
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/proxies_a3_verify
declare -A VENV=([a3]=$SB/envs/new [a2]=$SB/envs/ctrl-0.12.0a2 [011]=$SB/envs/prev)
exp() { local v=$1 var=$2; shift 2
  echo "=== $(date +%T) export $var $v ($*)"
  (cd $W/exp_$v && rm -rf .web/build && env REFLEX_TELEMETRY_ENABLED=false "$@" ${VENV[$v]}/bin/reflex export --frontend-only --no-zip > $W/logs/export_${var}_$v.log 2>&1) || { echo FAIL; tail -20 $W/logs/export_${var}_$v.log; return 1; }
  rm -rf $W/static/${var}_$v && cp -r $W/exp_$v/.web/build/client $W/static/${var}_$v && echo "ok -> static/${var}_$v"; }
exp a3 def REFLEX_X=1
exp a2 def REFLEX_X=1
exp a3 split REFLEX_API_URL=https://api.qa.test
exp a3 bp REFLEX_BACKEND_PATH=/api
exp 011 def REFLEX_X=1
echo "=== $(date +%T) done"
