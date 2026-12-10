#!/usr/bin/env bash
# usage: export_all.sh  -- exports every static variant per version into $W/static/<variant>_<ver>
# variants: def (default api_url), orig (api_url = hand-proxy page origin :3600), bp (backend_path=/api),
#           split (api_url=https://api.qa.test), prod (api_url=http://localhost:3620, docker-example/production Dockerfile shape),
#           p3630 (api_url=https://127.0.0.40:3630), p3631 (api_url=https://127.0.0.40:3631, same-host split)
set -u
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/proxies_a3
declare -A VENV=([a3]=$SB/envs/new [a2]=$SB/envs/ctrl-0.12.0a2 [011]=$SB/envs/prev)
exp() { # ver variant env...
  local v=$1 var=$2; shift 2
  echo "=== $(date +%T) export $var $v ($*)"
  (cd $W/exp_$v && rm -rf .web/build && env REFLEX_TELEMETRY_ENABLED=false "$@" ${VENV[$v]}/bin/reflex export --frontend-only --no-zip > $W/logs/export_${var}_$v.log 2>&1) || { echo FAIL; tail -20 $W/logs/export_${var}_$v.log; return 1; }
  rm -rf $W/static/${var}_$v && cp -r $W/exp_$v/.web/build/client $W/static/${var}_$v && echo "ok -> static/${var}_$v"
}
for v in ${VERS:-a3 a2 011}; do
  exp $v def REFLEX_X=1
  exp $v orig REFLEX_API_URL=https://127.0.0.40:3600
  [ $v != a2 ] && exp $v bp REFLEX_BACKEND_PATH=/api
  [ $v != a2 ] && exp $v split REFLEX_API_URL=https://api.qa.test
  [ $v != a2 ] && exp $v prod REFLEX_API_URL=http://localhost:3620
  [ $v != a2 ] && exp $v p3630 REFLEX_API_URL=https://127.0.0.40:3630
  [ $v = a3 ] && exp $v p3631 REFLEX_API_URL=https://127.0.0.40:3631
done
echo "=== $(date +%T) done"
