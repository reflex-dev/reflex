#!/usr/bin/env bash
# run_a4.sh : the 0.12.0a4 re-gate against PyPI, end to end. Writes $W/out/a4/*.txt and the per-check out files.
# a3 controls are already in $W/out (*_a3*), pre-a4 dry run in $W/out (*_pre*).
set -u
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
S=/home/user/reflex/.claude/skills/prerelease-test/scripts
O=$W/out/a4; mkdir -p $O
step() { echo; echo "######## $(date -u +%H:%M:%S) $*"; }
git -C /home/user/reflex fetch -q --tags origin

step "1. discovery (every train package published and installable at the a4 tag)"
(cd /home/user/reflex && uv run --script $S/check_release_versions.py --ref ${A4_TAG:-v0.12.0a4}) > $O/versions.txt 2>&1; tail -40 $O/versions.txt

step "2. venv a4 from PyPI (newest prereleases), and stock pip graphs"
if [ ! -x $SB/envs/a4/bin/reflex ]; then
  uv --no-config venv -q $SB/envs/a4 --python 3.12
  uv --no-config pip install -q --python $SB/envs/a4/bin/python --refresh --prerelease=allow 'reflex==0.12.0a4' redis 2>&1 | grep -v UV_NATIVE
fi
uv --no-config pip freeze --python $SB/envs/a4/bin/python 2>/dev/null | grep -E "^reflex" | tee $O/a4-freeze.txt
unzip -p $(find $HOME/.cache/uv -name 'reflex-0.12.0a4-py3-none-any.whl' 2>/dev/null | head -1) 'reflex-0.12.0a4.dist-info/METADATA' 2>/dev/null | grep "^Requires-Dist: reflex" > $O/a4-requires.txt
[ -s $O/a4-requires.txt ] || $SB/envs/a4/bin/python -I -c "import importlib.metadata as m; print('\n'.join(r for r in m.requires('reflex') if r.startswith('reflex')))" > $O/a4-requires.txt
cat $O/a4-requires.txt
# stock pip: fresh install (no --pre) and upgrade of an a3 env with pip's default only-if-needed strategy
for mode in fresh upgrade; do
  d=$SB/envs/pip-a4-$mode; [ -d $d ] || { python3 -m venv $d && $d/bin/pip -q --no-cache-dir install -U pip; }
  if [ $mode = upgrade ]; then $d/bin/pip -q --no-cache-dir install 'reflex==0.12.0a3' && $d/bin/pip -q --no-cache-dir install -U 'reflex==0.12.0a4'; else $d/bin/pip -q --no-cache-dir install 'reflex==0.12.0a4'; fi
  echo "pip $mode: $($d/bin/pip freeze | grep -E '^reflex(-base|-components-core|-components-markdown)?==' | tr '\n' ' ') | pip check: $($d/bin/pip check 2>&1 | tail -1)"
done | tee $O/pip.txt

step "3. installed sources = tags"
for pair in "v0.12.0a3 v0.12.0a4" "reflex-components-core-v0.12.0a1 reflex-components-core-v0.12.0a2" "reflex-components-markdown-v0.10.1a1 reflex-components-markdown-v0.10.1a2"; do
  set -- $pair
  uv run --script $S/check_wheel_sources.py --repo /home/user/reflex --base $1 --ref $2 --site-packages $SB/envs/a4/lib/python3.12/site-packages 2>&1 | tail -6
done | tee $O/sources.txt
cmp $SB/envs/a4/lib/python3.12/site-packages/reflex_base/.templates/web/utils/state.js <(git -C /home/user/reflex show ${A4_TAG:-v0.12.0a4}:packages/reflex-frontend/src/utils/state.js) && echo "state.js identical to the tag" | tee -a $O/sources.txt

step "4. .pyi audit"
(cd /home/user/reflex && uv run --script $S/check_release_versions.py --ref ${A4_TAG:-v0.12.0a4} --specs > $O/specs.txt 2>/dev/null && xargs uv run --script $S/audit_pyi.py --manifest-ref ${A4_TAG:-v0.12.0a4} < $O/specs.txt) > $O/pyi.txt 2>&1; tail -8 $O/pyi.txt

step "5. blank app smoke, dev and prod"
B=$W/blank_a4; mkdir -p $B
[ -f $B/rxconfig.py ] || (cd $B && $SB/envs/a4/bin/reflex init --template blank > $W/logs/blank_init.log 2>&1)
be_def blank_dev a4 $B http://127.0.0.1:3750/ -- run --frontend-port 3750 --backend-port 8750
be_def blank_prod a4 $B http://127.0.0.1:3751/ -- run --env prod --single-port --frontend-port 3751 --backend-port 3751
for m in dev:3750 prod:3751; do be=blank_${m%%:*}; be_up $be > /dev/null 2>&1 || echo "$be failed"
  $NOPX $SB/envs/driver/bin/python -I $S/drive_app.py http://127.0.0.1:${m##*:}/ --actions '[{"expect_text": "Welcome to Reflex"}]' --report $O/smoke-${m%%:*}.json 2>&1 | tail -3
  be_stop $be > /dev/null; done

step "6. FINDING-041 + header probes";   bash $W/drivers/export.sh a4 | tail -2; bash $W/drivers/setup_px.sh a4 | tail -1
bash $W/drivers/g_probes.sh a4 > $W/out/probes_a4.txt 2>&1
paste -d'|' <(cut -c1-80 $W/out/probes_a3.txt) <(sed 's/.* \([0-9][0-9][0-9]\)$/\1/' $W/out/probes_pre.txt | cut -c1-30) <(sed 's/.* \([0-9][0-9][0-9]\)$/\1/' $W/out/probes_a4.txt | cut -c1-30) | grep -v "log:" | tee $O/probes_a3_pre_a4.txt
bash $W/drivers/g_browser.sh a4 2>&1 | cut -c1-600 | tee $O/browser.txt
step "7. FINDING-021 deployment shapes";  bash $W/drivers/g_shapes.sh a4 2>&1 | cut -c1-600 | tee $O/shapes.txt
step "8. newer main fixes (#8180 #8181 #8182 #8183 #8185)"; bash $W/drivers/g_fixes.sh a4 2>&1 | cut -c1-600 | tee $O/fixes.txt
step "9. FINDING-020 loop count";        bash $W/drivers/g_020.sh a4 2>&1 | cut -c1-1700 | tee $O/f020.txt
step "10. cookie matrix";                bash $W/drivers/g_cookie.sh a4 2>&1 | cut -c1-430 | tee $O/cookie.txt
step "done"
