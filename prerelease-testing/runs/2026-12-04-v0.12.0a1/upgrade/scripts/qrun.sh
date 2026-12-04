#!/usr/bin/env bash
# Queue runner: runs $W/queue/*.sh one at a time in sorted order (one app server set at a time); exits when queue/STOP exists.
export SB=/tmp/claude-0/-home-user/6099d74f-2bb9-5fca-9739-1cf149b8ba30/scratchpad/qa
export W=$SB/apps/upgrade NEW=new PREV=prev VENV_PREFIX=upgrade REFLEX_TELEMETRY_ENABLED=false
cd $SB
while [ ! -e $W/queue/STOP ]; do
  job=$(ls $W/queue/*.sh 2>/dev/null | sort | head -1)
  if [ -z "$job" ]; then sleep 5; continue; fi
  name=$(basename "$job" .sh); mv "$job" "$W/queue/done/$name.sh"
  echo "######## $name start $(date +%T)"
  bash "$W/queue/done/$name.sh" > "$W/queue/done/$name.log" 2>&1
  echo "######## $name end rc=$? $(date +%T)"
done
