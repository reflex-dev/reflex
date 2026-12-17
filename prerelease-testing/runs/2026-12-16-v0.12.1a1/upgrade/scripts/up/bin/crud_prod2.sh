#!/usr/bin/env bash
# basic_crud prod (single port) re-drive with the hydration-race-fixed driver, on the upgraded venv.
set -u; . "$(dirname "$0")/common.sh"
A=$U/apps/basic_crud; V=$(venv_of crud); PP=${PP:-3421}
REFLEX_API_URL=http://localhost:$PP "$U/bin/run_app.sh" "$A" "$V" $PP $PP "$U/logs/crud-prod2.server.log" --env prod || exit 1
(cd "$U" && $DRV "$U/scripts/drive_crud.py" http://localhost:$PP/ "$U/shots/crud" crud-prod2 http://localhost:$PP crud-prod2 | summ)
"$U/bin/stop_app.sh" "$A" $PP
