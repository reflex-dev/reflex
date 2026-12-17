#!/usr/bin/env bash
# usage: demo.sh <venv> <demo ag_grid|dnd|flow|mantine|map|highcharts|tickets|oidc> <dev|prod> <label>
# copies $W/fxwork/grid/demos/<demo> (rxe v0.10.0 demos + QA overlays) to $W/runs/<demo>_<venv>, starts it on my ports
# (bin/run.sh), runs the fixture driver(s) from fx/grid/scripts, stops. Outputs: fx/grid/out/<demo>_<mode>_<label>*.txt
set -u
SB=/private/tmp/claude-501/-Users-masenf--t3-worktrees-reflex-t3-3447aeb4-ce92a5063179c17e/b34f4564-5a15-4ad7-8981-50d050a976df/scratchpad/qa
export SB; W=$SB/apps/enterprise; G=$W/fx/grid; DRVPY=$SB/envs/driver/bin/python; NP="env NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1"
V=$1; D=$2; M=$3; L=$4
SRC=$W/fxwork/grid/demos/$D; [ "$D" = oidc ] && SRC=$W/demos/oidc
R=$W/runs/${D}_${V//-/}; mkdir -p "$R"; (cd "$SRC" && tar --exclude=.web --exclude=__pycache__ -cf - .) | (cd "$R" && tar -xf -)
EXTRA=()
if [ "$D" = ag_grid ]; then
  (cd "$R" && rm -f reflex.db && CI=true REFLEX_TELEMETRY_ENABLED=false REFLEX_DB_URL=sqlite:///reflex.db "$SB/envs/$V/bin/reflex" db migrate > "$W/logs/ag_grid-migrate-$L.log" 2>&1); echo "migrate rc=$?"
  EXTRA=(REFLEX_DB_URL=sqlite:///reflex.db)
fi
$W/bin/run.sh start "$V" "$R" "${D}-$M-$L" "$M" ${EXTRA[@]+"${EXTRA[@]}"} > $W/run/start.out 2>&1; rc=$?; tail -2 $W/run/start.out; [ $rc = 0 ] || { $W/bin/run.sh stop; exit 1; }
[ -s $W/run/app.pgid ] && cp $W/run/app.pgid $G/pids/current.pgid
if [ "$M" = prod ]; then U=http://localhost:3460; BU=$U; else U=http://localhost:3461; BU=http://localhost:8461; fi
cd $G; O=out/${D}_${M}_$L
case $D in
  ag_grid)
    ROUTES="/ /advanced-serialization /aligned-grids /cell-selection /editable /fill-handle /formatters /integrated-charts /master-detail /model /model-auth /model-ssrm /pivot /qa-grid-memo /qa-grid-props /qa-model-workaround /selected-items /simple-serialization /state-grid /tree"
    $NP $DRVPY scripts/smoke_routes.py $U $O ag_grid-smoke "$V" $ROUTES > $O-smoke.txt 2>&1
    $NP $DRVPY scripts/probe_state_coldefs.py $U $O "$V" $M-$L > $O-coldefs.txt 2>&1
    if [ "$M" = dev ]; then $NP $DRVPY scripts/drive_ag_features_patient.py $U $O "$V" > $O-features.txt 2>&1; else $NP $DRVPY scripts/drive_ag_features.py $U $O "$V" > $O-features.txt 2>&1; fi
    $NP $DRVPY scripts/drive_ag_model.py $U $O "$V" "$R/reflex.db" > $O-model.txt 2>&1
    KS="smoke coldefs features model";;
  map) $NP $DRVPY scripts/smoke_routes.py $U $O map-smoke "$V" / /fly-to-location /map-controls /vector-layers > $O-main.txt 2>&1; KS=main;;
  tickets) $NP $DRVPY scripts/drive_tickets.py $U $O "$V" $M-$L $BU > $O-main.txt 2>&1
           $NP $DRVPY scripts/api_tickets.py $BU ${O}_api.json >> $O-main.txt 2>&1; KS=main;;
  oidc) $NP $DRVPY scripts/smoke_routes.py $U $O oidc-smoke "$V" / > $O-main.txt 2>&1; KS=main;;
  *) $NP $DRVPY scripts/drive_$D.py $U $O "$V" $M-$L > $O-main.txt 2>&1; KS=main;;
esac
for k in $KS; do echo "$D $M $L $k: $(grep -c '^\[PASS\]' $O-$k.txt) pass / $(grep -c '^\[FAIL\]' $O-$k.txt) fail"; grep '^\[FAIL\]' $O-$k.txt | cut -c1-220; done
echo "server tracebacks: $(grep -c Traceback "$W/logs/${D}-$M-$L.log")"
$W/bin/run.sh stop
