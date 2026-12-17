#!/usr/bin/env bash
# components/run.sh <scenario> [venv] [label]      scenario: dialog | dialog-vc | toast | grid | cm
# Runs one app of this area from a copy under $W (default $SB/apps/components) with $SB/envs/<venv> (default new),
# drives it with $SB/envs/$DRIVER (default driver) and compares with expected/ where a baseline exists.
#   dialog     dlgapp, dev and prod, both reduced-motion settings + the once-per-page warning check (1210/F-004)
#   dialog-vc  vcapp cases A-L, dev, both motion settings (the original F-004 verifier repro)
#   toast      vcapp /toast with an inline provider (indigo and grass, light and dark) + toastapp inline (1210/F-006, #8249)
#   grid       gridapp dev and prod: data_editor borders / copy / edit, image overlay (CMP-31), plotly, moment (CMP-11)
#              needs plotly + pandas in the venv: build it with build_grid_venv.sh
#   cm         cmapp dev: color mode across pages (#8175)
# Ports: dev $FP/$BP (3800/8800), prod single port $PP (3801). One server at a time; each is stopped by process group.
set -u
FX=$(cd "$(dirname "$0")" && pwd); BIN=$(cd "$FX/../bin" && pwd)
: "${SB:?set SB to the scratch root}"
S=${1:?scenario: dialog | dialog-vc | toast | grid | cm}; V=${2:-${NEW:-new}}; L=${3:-$V}
W=${W:-$SB/apps/components}; DPY=$SB/envs/${DRIVER:-driver}/bin/python
FP=${FP:-3800}; BP=${BP:-8800}; PP=${PP:-3801}
NP="env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"
EXP=$FX/expected
[ -x $SB/envs/$V/bin/reflex ] || { echo "missing venv $SB/envs/$V"; exit 2; }
mkdir -p $W/run $W/logs $W/out $W/shots
rm -rf $W/drivers && cp -R $FX/drivers $W/drivers   # drive_dialog.py / drive_toast2.py write ../out next to themselves
D=$W/drivers
PG=; URL=

serve() {  # serve <app> <dev|prod> [VAR=value ...]: refresh $W/run/<app>-<label> (keeping its .web), start, set PG/URL
  local app=$1 mode=$2 d=$W/run/$1-$L out; shift 2
  mkdir -p $d && (cd $FX/apps/$app && tar --exclude=.web --exclude=__pycache__ -cf - .) | (cd $d && tar -xf -)
  if [ $mode = dev ]; then
    URL=http://localhost:$FP
    out=$(env "$@" EXPECT_VENV=$V $BIN/srv_start.sh $SB/envs/$V $d $W/logs/$app-$L-dev.log $URL/ 420 -- run --frontend-port $FP --backend-port $BP)
  else
    URL=http://localhost:$PP
    out=$(env "$@" EXPECT_VENV=$V REFLEX_API_URL=$URL $BIN/srv_start.sh $SB/envs/$V $d $W/logs/$app-$L-prod.log $URL/ 600 -- run --env prod --frontend-port $PP --backend-port $PP)
  fi
  PG=$(echo "$out" | sed -n 's/^PGID=//p'); echo "== $app $mode ($*): $(echo "$out" | tail -1)"
  echo "$out" | grep -q '^UP' || { halt; return 1; }
}
halt() { [ -n "$PG" ] && $BIN/srv_stop.sh $PG > /dev/null; PG=; }
trap halt EXIT
once() {  # once <out.json>: deprecation warnings per page load in drive_dlg2.py --once mode
  $DPY -I -c 'import json,sys; r=json.load(open(sys.argv[1]))["results"]; print("  --once warnings per load:", [[x["deprecation_warns"] for x in r if x["load"]==n] for n in (0,1)], "submitted:", sum(x["submitted"] for x in r), "/", len(r))' "$1"
}

case $S in
dialog)
  for mode in dev prod; do
    serve dlgapp $mode || continue
    for m in no-preference reduce; do
      $NP $DPY -I $D/drive_dlg2.py $URL/ $L-$mode $m $W/out/dlg-$L-$mode-$m.json > $W/logs/drive-dlg-$L-$mode-$m.txt 2>&1
      $DPY -I $D/cmp_dlg.py $EXP/dlg-table-0.12.1a2.md "a2-$mode $m" $W/out/dlg-$L-$mode-$m.json | sed 's/^/  /'
    done
    $NP $DPY -I $D/drive_dlg2.py $URL/ $L-$mode-once no-preference $W/out/dlg-$L-$mode-once.json --once > $W/logs/drive-dlg-$L-$mode-once.txt 2>&1
    once $W/out/dlg-$L-$mode-once.json
    halt
  done
  $DPY -I $D/table_dlg2.py $W/out/dlg-$L-{dev,prod}-no-preference.json $W/out/dlg-$L-{dev,prod}-reduce.json > $W/out/dlg-table-$L.md
  echo "table: $W/out/dlg-table-$L.md; server errors: $(grep -ciE 'traceback|error' $W/logs/dlgapp-$L-*.log | tr '\n' ' ')";;
dialog-vc)
  serve vcapp dev QA_TOASTER=inline || exit 1
  $NP $DPY -I $D/drive_dialog.py $URL/ $L-dev-vc > $W/logs/drive-dialog-$L.txt 2>&1; echo "  rc=$? -> $W/out/dialog-$L-dev-vc.json"
  tail -n 30 $W/logs/drive-dialog-$L.txt;;
toast)
  for acc in indigo grass; do
    a=; [ $acc = grass ] && a=grass
    serve vcapp dev QA_TOASTER=inline QA_ACCENT=$a || continue
    $NP $DPY -I $D/drive_toast2.py $URL $L-dev-inline-$acc > $W/logs/drive-toast2-$L-$acc.txt 2>&1
    $DPY -I -c 'import json,sys
for r in json.load(open(sys.argv[1])):
    print(f"  {r[\"scheme\"]:5} probe accent3={r[\"probe_accent3\"]} toast bg plain={r[\"t-plain\"][\"bg\"]} percall={r[\"t-percall\"][\"bg\"]} portal={(r[\"portal\"][\"portal_el\"] or {}).get(\"class\")} accent={(r[\"portal\"][\"portal_el\"] or {}).get(\"data-accent-color\")} console={r[\"console\"]}")' $W/out/toast-$L-dev-inline-$acc.json
    halt
  done
  serve toastapp dev TOAST_INLINE=1 TOAST_RADIX=1 || exit 1
  $NP $DPY -I $D/drive_toast_cmp.py $URL $L-inline1 $W/out/toast-$L-inline1.json $W/shots > $W/logs/drive-toastcmp-$L.txt 2>&1; echo "  toastapp rc=$?"
  (cd $W/out && $DPY -I $D/table_toast.py $W/out $L-inline1) > $W/out/toast-table-$L.txt; grep -E 'ALERTS|CONSOLE' $W/out/toast-table-$L.txt | sed 's/^/  /';;
grid)
  for mode in dev prod; do
    serve gridapp $mode VB=1 || continue
    $NP $DPY -I $D/drive_grid.py $URL $L-$mode $W/out/grid-$L-$mode.json $W/shots > $W/logs/drive-grid-$L-$mode.txt 2>&1
    $DPY -I $D/cmp_grid.py $EXP/grid-0.12.1a2-$mode.json $W/out/grid-$L-$mode.json | sed 's/^/  /'
    [ $mode = dev ] && { $NP $DPY -I $D/probe_edit4.py $URL > $W/out/grid-$L-dev-edit4.txt 2>&1; echo "  edit4: $(tail -1 $W/out/grid-$L-dev-edit4.txt | cut -c1-60)"; }
    echo "  'Passing None' warnings in the server log: $(grep -c 'Passing None' $W/logs/gridapp-$L-$mode.log)"
    halt
  done;;
cm)
  serve cmapp dev || exit 1
  $NP $DPY -I $D/drive_cm.py $URL $L $W/out/cm-$L-dev.json $W/shots > $W/logs/drive-cm-$L.txt 2>&1; echo "  rc=$? -> $W/out/cm-$L-dev.json";;
*) echo "unknown scenario $S"; exit 2;;
esac
