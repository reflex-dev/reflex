#!/usr/bin/env bash
# Run probes/dlgform (0.12.0-era dialog+form patterns) on each venv and drive it; one server at a time, fresh .web each.
# Usage: run_dlgform.sh <venv-name>...   e.g. prev new upgrade-fdmix
set -u; . "$(dirname "$0")/../up/bin/common.sh"
P=$(cd "$(dirname "$0")" && pwd); A=$P/dlgform; FP=${FP:-3420}; BP=${BP:-8420}; mkdir -p "$P/out"
for v in "$@"; do
  rm -rf "$A/.web" "$A/reflex.lock" "$A/.states"
  "$U/bin/run_app.sh" "$A" "$SB/envs/$v" $FP $BP "$P/out/dlgform-$v.server.log" || continue
  echo "### $v radix=$(ver_of "$v" reflex-components-radix) reflex=$(ver_of "$v")"
  (cd "$P" && $DRV "$P/drive_dlgform.py" http://localhost:$FP/ "$P/out/dlgform-$v.json" "$v")
  "$U/bin/stop_app.sh" "$A" $FP $BP
done
