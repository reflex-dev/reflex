#!/usr/bin/env bash
# run_gate.sh : the sessions / proxy gate for each label in $LABELS (after setup.sh). Per-check files in $W/out,
# per-label summaries in $W/out/<label>/. One server set at a time; about 13 minutes a label.
#   SB=<scratch> LABELS="new" bash run_gate.sh [check ...]   (checks: probes browser shapes fixes f020 cookie skew; default all)
set -u
: "${SB:?set SB to the scratch root}"; W=${W:-$SB/apps/sessions}
source $W/lib.sh
CHECKS=${*:-probes browser shapes fixes f020 cookie skew}
step() { echo; echo "######## $(date -u +%H:%M:%S) $*"; }
for v in $LABELS; do
  O=$W/out/$v; mkdir -p $O
  for c in $CHECKS; do
    case $c in
    probes)  step "$v: header probes through nginx (session POST / websocket upgrade status codes)"
             bash $W/drivers/g_probes.sh $v > $O/probes.txt 2>&1; cat $O/probes.txt ;;
    browser) step "$v: FINDING-041 shapes and the cross-site fixation attempt (Chromium through nginx / Caddy)"
             bash $W/drivers/g_browser.sh $v 2>&1 | cut -c1-600 | tee $O/browser.txt ;;
    shapes)  step "$v: FINDING-021 deployment shapes (compose Caddyfile, nginx, split hosts, backend_path)"
             bash $W/drivers/g_shapes.sh $v 2>&1 | cut -c1-600 | tee $O/shapes.txt ;;
    fixes)   step "$v: fixapp (#8180-#8183 uploads / endpoints, #8185 sanitizing)"
             bash $W/drivers/g_fixes.sh $v 2>&1 | cut -c1-600 | tee $O/fixes.txt ;;
    f020)    step "$v: FINDING-020 loop count (replicas with different keys)"
             bash $W/drivers/g_020.sh $v 2>&1 | cut -c1-1700 | tee $O/f020.txt ;;
    cookie)  step "$v: plain-HTTP cookie matrix (localhost / 127.0.0.1 / LAN, dev and prod)"
             bash $W/drivers/g_cookie.sh $v 2>&1 | cut -c1-430 | tee $O/cookie.txt ;;
    skew)    step "$v: clock skew between replicas (same key, shared Redis)"
             for s in -5 -30 -90; do echo "skew $s"; bash $W/drivers/g_skew.sh $v $s 2>&1; done | tee $O/skew.txt ;;
    esac
  done
done
step done
