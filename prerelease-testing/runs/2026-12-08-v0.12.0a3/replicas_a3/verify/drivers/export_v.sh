#!/usr/bin/env bash
# export_v.sh <new|ctrl> : static export with REFLEX_API_URL=http://localhost:4000 (verifier proxy port)
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; V=$SB/apps/replicas_a3_verify
case $1 in new) v=new;; ctrl) v=ctrl-0.12.0a2;; esac
cd $V/fe-$1 && REFLEX_TELEMETRY_ENABLED=false REFLEX_API_URL=http://localhost:4000 timeout 900 $SB/envs/$v/bin/reflex export --frontend-only --no-zip > $V/logs/export-$1.log 2>&1; echo "$1 export rc=$?"
