#!/usr/bin/env bash
# export_all.sh : static frontend exports for a3 (fe-new), a2 control (fe-ctrl), 0.11.0 (fe-prev); default-host api_url :3460
SB=/tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa; W=$SB/apps/replicas_a3
for pair in new:new ctrl:ctrl-0.12.0a2 prev:prev; do d=${pair%%:*}; v=${pair#*:}
  (cd $W/fe-$d && REFLEX_TELEMETRY_ENABLED=false REFLEX_API_URL=http://localhost:3460 timeout 900 $SB/envs/$v/bin/reflex export --frontend-only --no-zip > $W/logs/export-$d.log 2>&1; echo "$d export rc=$?")
done
