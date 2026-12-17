#!/usr/bin/env bash
# Repeat the nba drive N times against one dev server of venv <key> to see whether the Grid.js
# "Cannot read properties of undefined (reading 'length')" console error after reload is flaky or upgrade-specific.
# Usage: nba_repeat.sh <venv-key> <label> [N]
set -u; . "$(dirname "$0")/common.sh"
K=$1; L=$2; N=${3:-4}; A=$U/apps/${NBA_DIR:-nba}; V=$(venv_of "$K"); export QA_NBA_EXTRAS=1; FP=${FP:-3420}; BP=${BP:-8420}
"$U/bin/run_app.sh" "$A" "$V" $FP $BP "$U/logs/nba-$L.server.log" || exit 1
for i in $(seq 1 $N); do (cd "$U" && $DRV "$U/scripts/drive_nba.py" http://localhost:$FP/ "$U/shots/nba" nba-$L-$i | grep -E "^== |Grid.js" | head -3); done
"$U/bin/stop_app.sh" "$A" $FP $BP
