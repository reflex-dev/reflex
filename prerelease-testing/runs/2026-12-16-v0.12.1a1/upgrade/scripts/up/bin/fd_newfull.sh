#!/usr/bin/env bash
# form-designer "full" + "entry" drives (options dialog "Done" inside rx.dialog.close inside a form, #8233) on the
# UPGRADED venv with a fresh db + fresh browser profile; the in-place db is kept aside and restored afterwards.
set -u; . "$(dirname "$0")/common.sh"
A=$U/apps/form-designer; V=$(venv_of fd); export FD_FIX_FIELD_NAME=1; FP=${FP:-3420}; BP=${BP:-8420}; T=${TAG:-fd-new}
mv "$A/reflex.db" "$U/run/fd-inplace.db"
(cd "$A" && QA_EXPECT_VENV=$(basename "$V") "$V/bin/reflex" db migrate > "$U/logs/$T-migrate.log" 2>&1; echo "migrate rc=$?")
rm -rf "$U/profiles/$T"
"$U/bin/run_app.sh" "$A" "$V" $FP $BP "$U/logs/$T.server.log" "$@" && {
  $DRV "$U/scripts/drive_form_designer.py" http://localhost:$FP/ "$U/shots/fd" $T-full full "$U/profiles/$T" "$NEW_VERSION" | summ
  $DRV "$U/scripts/drive_form_designer.py" http://localhost:$FP/ "$U/shots/fd" $T-entry entry "$U/profiles/$T" "$NEW_VERSION" | summ; }
"$U/bin/stop_app.sh" "$A" $FP $BP
mv "$U/run/fd-inplace.db" "$A/reflex.db"
logscan "$U/logs/$T.server.log"
