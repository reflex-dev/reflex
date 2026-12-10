#!/usr/bin/env bash
# run_smoke.sh : drive the smoke app in every venv build_envs.sh made, then the downstream apps. Ports 3700-3719 / 8700-8719.
#   SB=<scratch> bash run_smoke.sh          (after build_envs.sh; one server set at a time)
set -u
FX=$(cd "$(dirname "$0")" && pwd); source $FX/lib.sh
# stage the fixture into the work dir; everything runs from there
cp -r $FX/drivers $FX/downstream $FX/smoke_app.py $FX/static_srv.py $W/
step() { echo; echo "######## $(date -u +%H:%M:%S) $*"; }
portfree 3700 3701 3702 3710 3711 8700 8702 8711 || exit 1

dev() { # dev APP VENV LABEL
  start $3 $2 $W/apps/$1 http://127.0.0.1:3700/ 240 -- run --frontend-port 3700 --backend-port 8700 && drive http://localhost:3700 $3; stop $3; errs $3; }
prod() { # prod APP VENV LABEL : single port
  start $3 $2 $W/apps/$1 http://127.0.0.1:3701/ 420 -- run --env prod --single-port --frontend-port 3701 --backend-port 3701 && drive http://localhost:3701 $3; stop $3; errs $3; }
export_run() { # export_run APP VENV LABEL : static export on 3702 + backend-only on 8702 with deploy_url
  local d=$W/apps/$1
  (cd $d && rm -rf .web/build && REFLEX_API_URL=http://localhost:8702 $E/$2/bin/reflex export --frontend-only --no-zip > $L/$3-export.log 2>&1) || { tail -20 $L/$3-export.log; return 1; }
  bg $3-static $d http://127.0.0.1:3702/ -- $E/driver/bin/python -I $W/static_srv.py $d/.web/build/client 3702
  REFLEX_DEPLOY_URL=http://localhost:3702 start $3 $2 $d http://127.0.0.1:8702/ping 240 -- run --env prod --backend-only --backend-port 8702 && drive http://localhost:3702 $3
  stop $3; stop $3-static; errs $3; }

step "fresh install: dev, prod, export"
app fresh $P-fresh && { dev fresh $P-fresh fresh-dev; prod fresh $P-fresh fresh-prod; export_run fresh $P-fresh fresh-export; }

step "upgrade from the previous final (pip install -U reflex)"
app fromprev $P-from-prev && dev fromprev $P-from-prev fromprev-before-dev
$E/$P-from-prev/bin/pip -q --no-cache-dir install -U reflex 2>&1 | tail -3
echo "[$P-from-prev] after: $(fr $P-from-prev) | pip check: $($E/$P-from-prev/bin/pip check 2>&1 | tr '\n' ' ')"
dev fromprev $P-from-prev fromprev-upgraded-dev; prod fromprev $P-from-prev fromprev-upgraded-prod

step "upgrade from the last alpha (pip install -U reflex)"
app fromalpha $P-from-alpha && dev fromalpha $P-from-alpha fromalpha-before-dev
$E/$P-from-alpha/bin/pip -q --no-cache-dir install -U reflex 2>&1 | tail -3
echo "[$P-from-alpha] after: $(fr $P-from-alpha) | pip check: $($E/$P-from-alpha/bin/pip check 2>&1 | tr '\n' ' ')"
dev fromalpha $P-from-alpha fromalpha-upgraded-dev; prod fromalpha $P-from-alpha fromalpha-upgraded-prod

step "the previous final, installed today"
app prevtoday $P-prev-today && prod prevtoday $P-prev-today prevtoday-prod

step "downstream: xy (prod single port 3710) and reflex-enterprise AG Grid (dev 3711/8711, CI=true)"
start xy $P-ds $W/downstream/xyapp http://127.0.0.1:3710/ 420 -- run --env prod --single-port --frontend-port 3710 --backend-port 3710 &&
  (cd $W && $NP $E/driver/bin/python -I $W/drivers/drive_xy.py http://localhost:3710 final-prod) | grep -E '^\[(PASS|FAIL)\]|^page_errors|^bad'
stop xy; errs xy
CI=true start entgrid $P-ds $W/downstream/entgrid http://127.0.0.1:3711/ 300 -- run --frontend-port 3711 --backend-port 8711 &&
  (cd $W && $NP $E/driver/bin/python -I $W/drivers/drive_entgrid.py http://localhost:3711 final-dev) | grep -E '^\[(PASS|FAIL)\]|^bad_responses|^page_errors'
stop entgrid; errs entgrid

step "summary"
for f in $O/smoke-*.json; do $E/driver/bin/python -c "import json,sys; r=json.load(open(sys.argv[1])); print(r['label'], sum(c['ok'] for c in r['checks']), '/', len(r['checks']), 'page errors', len(r['page_errors']), 'bad responses', len(r['bad_responses']), 'console', len(r['console']))" $f; done
