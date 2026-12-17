#!/usr/bin/env bash
# In-place upgrade sequence for the SQLModel example apps without a checked-in alembic dir (data_visualisation, basic_crud):
# fresh db (reflex db init + migrate, as the READMEs say) -> base dev drive -> upgrade -> db status/makemigrations/migrate
# -> up dev (persist + full drive) -> prod single port -> cold rebuild.
# Usage: seq_db.sh <app> <venv-key>   (FP/BP default 3420/8420, prod port PP default 3421)
set -u; . "$(dirname "$0")/common.sh"
APP=$1; KEY=$2; A=$U/apps/$APP; V=$(venv_of "$KEY"); FP=${FP:-3420}; BP=${BP:-8420}; PP=${PP:-3421}; S=$U/shots/$KEY; mkdir -p "$S"
drive() { # drive <tag> <frontend url> <backend url> [mode]
  case $APP in
    data_visualisation) (cd "$U" && $DRV "$U/scripts/drive_dv.py" "$2" "$S" "$1" "${4:-full}" | summ) ;;
    basic_crud) (cd "$U" && $DRV "$U/scripts/drive_crud.py" "$2" "$S" "$1" "$3" "$1" | summ) ;;
  esac
}
dbcmd() { # dbcmd <tag> <args...>
  local tag=$1; shift
  (cd "$A" && QA_EXPECT_VENV=$(basename "$V") "$V/bin/reflex" db "$@" > "$U/logs/$KEY-$tag.log" 2>&1; echo "reflex db $* rc=$? ($(wc -l < "$U/logs/$KEY-$tag.log") lines) versions=$(ls "$A/alembic/versions" 2>/dev/null | grep -c '\.py$')")
}
rm -rf "$A/.web" "$A/reflex.lock" "$A/reflex.db" "$A/.states" "$A/alembic" "$A/alembic.ini"
echo "### $KEY base $BASE_VERSION $(date +%T)"
dbcmd base-db-init init; dbcmd base-db-migrate migrate
"$U/bin/run_app.sh" "$A" "$V" $FP $BP "$U/logs/$KEY-base.server.log" || exit 1
drive $KEY-base http://localhost:$FP/ http://localhost:$BP; pkgsnap "$A" $KEY-base; "$U/bin/stop_app.sh" "$A" $FP $BP
cp "$A/reflex.db" "$U/run/$KEY-base.db"
echo "### $KEY upgrade -> $NEW_VERSION $(date +%T)"; upgrade "$KEY" "$KEY" "reflex[db]==$NEW_VERSION" ${UP_EXTRA:-}
dbcmd up-db-status status; dbcmd up-db-makemigrations makemigrations --message qa_probe; dbcmd up-db-migrate migrate
echo "### $KEY up $(date +%T)"; "$U/bin/run_app.sh" "$A" "$V" $FP $BP "$U/logs/$KEY-up.server.log" || exit 1
pkgsnap "$A" $KEY-up; pkgdiff $KEY-base $KEY-up
[ "$APP" = data_visualisation ] && drive $KEY-up-persist http://localhost:$FP/ http://localhost:$BP persist
drive $KEY-up http://localhost:$FP/ http://localhost:$BP; "$U/bin/stop_app.sh" "$A" $FP $BP
[ "${SKIP_PROD:-0}" = 1 ] || {
echo "### $KEY prod $(date +%T)"; REFLEX_API_URL=http://localhost:$PP "$U/bin/run_app.sh" "$A" "$V" $PP $PP "$U/logs/$KEY-prod.server.log" --env prod || exit 1
drive $KEY-prod http://localhost:$PP/ http://localhost:$PP; "$U/bin/stop_app.sh" "$A" $PP; }
echo "### $KEY cold $(date +%T)"; rm -rf "$A/.web"; "$U/bin/run_app.sh" "$A" "$V" $FP $BP "$U/logs/$KEY-cold.server.log" || exit 1
pkgsnap "$A" $KEY-cold; pkgdiff $KEY-up $KEY-cold; drive $KEY-cold http://localhost:$FP/ http://localhost:$BP; "$U/bin/stop_app.sh" "$A" $FP $BP
for t in base up prod cold; do [ -f "$U/logs/$KEY-$t.server.log" ] && { echo "--- $KEY-$t server-log warnings:"; logscan "$U/logs/$KEY-$t.server.log"; }; done
echo "### $KEY done $(date +%T)"
