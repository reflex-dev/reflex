#!/usr/bin/env bash
# form-designer on the PIP upgrade path: venv upgrade-fdmix = pip install -r freeze/fd-base (reflex 0.12.0 graph), base drive,
# then exactly `pip install -U --pre reflex` (pip's only-if-needed strategy keeps radix 0.12.0 / sonner 0.10.1 / dataeditor 0.10.2 /
# plotly 0.11.0 because the reflex wheel's floors still allow them) -> mixed graph -> up / entry drives -> fresh-db full drive.
set -u; . "$(dirname "$0")/common.sh"
A=$U/apps/form-designer-mix; V=$SB/envs/upgrade-fdmix; FP=${FP:-3420}; BP=${BP:-8420}; P=$U/profiles/fdmix; S=$U/shots/fdmix; export FD_FIX_FIELD_NAME=1
rm -rf "$A" "$P"; mkdir -p "$S"; cp -r "$U/apps/form-designer" "$A"; rm -rf "$A/.web" "$A/reflex.lock" "$A/reflex.db" "$A/.states"
(cd "$A" && QA_EXPECT_VENV=upgrade-fdmix "$V/bin/reflex" db migrate > "$U/logs/fdmix-base-migrate.log" 2>&1; echo "migrate rc=$?")
"$U/bin/run_app.sh" "$A" "$V" $FP $BP "$U/logs/fdmix-base.server.log" || exit 1
$DRV "$U/scripts/drive_form_designer.py" http://localhost:$FP/ "$S" fdmix-base-full full "$P" 0.12.0 | summ
pkgsnap "$A" fdmix-base; "$U/bin/stop_app.sh" "$A" $FP $BP
echo "### pip install -U --pre reflex"; "$V/bin/python" -m pip install -U --pre reflex > "$U/logs/fdmix-pip-upgrade.log" 2>&1; echo "rc=$?"
"$V/bin/python" -m pip freeze | grep -v -E '^(pip|setuptools|wheel)=' > "$U/freeze/fdmix-up.txt"
diff "$U/freeze/fdmix-base.txt" "$U/freeze/fdmix-up.txt" | grep '^[<>]' | tr '\n' ' '; echo; "$V/bin/python" -m pip check
grep -iE '^reflex' "$U/freeze/fdmix-up.txt" | tr '\n' ' '; echo
"$U/bin/run_app.sh" "$A" "$V" $FP $BP "$U/logs/fdmix-up.server.log" || exit 1
pkgsnap "$A" fdmix-up; pkgdiff fdmix-base fdmix-up
$DRV "$U/scripts/drive_form_designer.py" http://localhost:$FP/ "$S" fdmix-up-up up "$P" 0.12.1a1 | summ
$DRV "$U/scripts/drive_form_designer.py" http://localhost:$FP/ "$S" fdmix-up-entry entry "$P" 0.12.1a1 | summ
"$U/bin/stop_app.sh" "$A" $FP $BP
mv "$A/reflex.db" "$U/run/fdmix-inplace.db"; (cd "$A" && QA_EXPECT_VENV=upgrade-fdmix "$V/bin/reflex" db migrate > /dev/null 2>&1)
"$U/bin/run_app.sh" "$A" "$V" $FP $BP "$U/logs/fdmix-fresh.server.log" || exit 1
$DRV "$U/scripts/drive_form_designer.py" http://localhost:$FP/ "$S" fdmix-fresh-full full "$U/profiles/fdmix-fresh" 0.12.1a1 | summ
"$U/bin/stop_app.sh" "$A" $FP $BP
for t in base up fresh; do echo "--- fdmix-$t:"; logscan "$U/logs/fdmix-$t.server.log"; done
