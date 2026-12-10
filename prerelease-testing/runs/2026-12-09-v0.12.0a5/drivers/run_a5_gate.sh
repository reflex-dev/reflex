#!/usr/bin/env bash
# run_a5.sh : the 0.12.0a5 final verification gate against PyPI (the a4 re-gate, plus a4->a5 upgrade checks).
set -u
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
S=/home/user/reflex/.claude/skills/prerelease-test/scripts
T=v0.12.0a5
O=$W/out/a5; mkdir -p $O
step() { echo; echo "######## $(date -u +%H:%M:%S) $*"; }
git -C /home/user/reflex fetch -q --tags origin
step "6. FINDING-041 + header probes";   bash $W/drivers/export.sh a5 | tail -2; bash $W/drivers/setup_px.sh a5 | tail -1
bash $W/drivers/g_probes.sh a5 > $W/out/probes_a5.txt 2>&1
paste -d'|' <(cut -c1-80 $W/out/probes_a3.txt) <(sed 's/.* \([0-9][0-9][0-9]\)$/\1/' $W/out/probes_a4.txt | cut -c1-30) <(sed 's/.* \([0-9][0-9][0-9]\)$/\1/' $W/out/probes_a5.txt | cut -c1-30) | grep -v "log:" | tee $O/probes_a3_a4_a5.txt
bash $W/drivers/g_browser.sh a5 2>&1 | cut -c1-600 | tee $O/browser.txt
step "7. FINDING-021 deployment shapes";  bash $W/drivers/g_shapes.sh a5 2>&1 | cut -c1-600 | tee $O/shapes.txt
step "8. newer main fixes (#8180 #8181 #8182 #8183 #8185)"; bash $W/drivers/g_fixes.sh a5 2>&1 | cut -c1-600 | tee $O/fixes.txt
step "9. FINDING-020 loop count";        bash $W/drivers/g_020.sh a5 2>&1 | cut -c1-1700 | tee $O/f020.txt
step "10. cookie matrix";                bash $W/drivers/g_cookie.sh a5 2>&1 | cut -c1-430 | tee $O/cookie.txt
step "done"
