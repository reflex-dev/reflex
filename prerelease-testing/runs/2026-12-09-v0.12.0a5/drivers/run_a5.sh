#!/usr/bin/env bash
# run_a5.sh : the 0.12.0a5 final verification gate against PyPI (the a4 re-gate, plus a4->a5 upgrade checks).
set -u
source /tmp/claude-0/-home-user/8617e15e-2464-5fab-9b70-00e58be54817/scratchpad/qa/apps/a4gate/drivers/a4lib.sh
S=/home/user/reflex/.claude/skills/prerelease-test/scripts
T=v0.12.0a5
O=$W/out/a5; mkdir -p $O
step() { echo; echo "######## $(date -u +%H:%M:%S) $*"; }
git -C /home/user/reflex fetch -q --tags origin

step "1. discovery (every train package published and installable at the a5 tag)"
(cd /home/user/reflex && uv run --script $S/check_release_versions.py --ref $T) > $O/versions.txt 2>&1; tail -40 $O/versions.txt

step "2. a5 env freeze + requires, stock pip graphs (fresh, -U from a4, -U from a3)"
uv --no-config pip freeze --python $SB/envs/a5/bin/python 2>/dev/null | grep -E "^reflex" | tee $O/a5-freeze.txt
$SB/envs/a5/bin/python -I -c "import importlib.metadata as m; print('\n'.join(r for r in m.requires('reflex') if r.startswith('reflex')))" | tee $O/a5-requires.txt
for mode in fresh from-a4 from-a3; do
  d=$SB/envs/pip-a5-$mode; rm -rf "${d:?}"; python3 -m venv $d && $d/bin/pip -q --no-cache-dir install -U pip
  case $mode in
    fresh) $d/bin/pip -q --no-cache-dir install 'reflex==0.12.0a5' ;;
    from-a4) $d/bin/pip -q --no-cache-dir install 'reflex==0.12.0a4' && $d/bin/pip freeze | grep -E '^reflex' > $d.before && $d/bin/pip -q --no-cache-dir install -U 'reflex==0.12.0a5' ;;
    from-a3) $d/bin/pip -q --no-cache-dir install 'reflex==0.12.0a3' && $d/bin/pip freeze | grep -E '^reflex' > $d.before && $d/bin/pip -q --no-cache-dir install -U 'reflex==0.12.0a5' ;;
  esac
  echo "pip $mode: $($d/bin/pip freeze | grep -E '^reflex(-base|-components-core|-components-markdown)?==' | tr '\n' ' ') | pip check: $($d/bin/pip check 2>&1 | tail -1)"
  [ -f $d.before ] && diff <(cat $d.before) <($d/bin/pip freeze | grep -E '^reflex') | grep '^[<>]' | sed "s/^/   $mode /"
done 2>&1 | tee $O/pip.txt

step "3. installed sources = tags"
for pair in "v0.12.0a4 v0.12.0a5" "reflex-components-markdown-v0.10.1a2 reflex-components-markdown-v0.12.0a1" "reflex-components-core-v0.12.0a1 reflex-components-core-v0.12.0a2"; do
  set -- $pair
  uv run --script $S/check_wheel_sources.py --repo /home/user/reflex --base $1 --ref $2 --site-packages $SB/envs/a5/lib/python3.12/site-packages 2>&1 | tail -6
done | tee $O/sources.txt
cmp $SB/envs/a5/lib/python3.12/site-packages/reflex_base/.templates/web/utils/state.js <(git -C /home/user/reflex show $T:packages/reflex-frontend/src/utils/state.js) && echo "state.js identical to the tag" | tee -a $O/sources.txt

step "4. .pyi audit"
(cd /home/user/reflex && uv run --script $S/check_release_versions.py --ref $T --specs > $O/specs.txt 2>/dev/null && xargs uv run --script $S/audit_pyi.py --manifest-ref $T < $O/specs.txt) > $O/pyi.txt 2>&1; tail -8 $O/pyi.txt

step "5. blank app smoke, dev and prod"
B=$W/blank_a5; mkdir -p $B
[ -f $B/rxconfig.py ] || (cd $B && $SB/envs/a5/bin/reflex init --template blank > $W/logs/blank_init_a5.log 2>&1)
be_def blank5_dev a5 $B http://127.0.0.1:3750/ -- run --frontend-port 3750 --backend-port 8750
be_def blank5_prod a5 $B http://127.0.0.1:3751/ -- run --env prod --single-port --frontend-port 3751 --backend-port 3751
for m in dev:3750 prod:3751; do be=blank5_${m%%:*}; be_up $be > /dev/null 2>&1 || echo "$be failed"
  $NOPX $SB/envs/driver/bin/python -I $S/drive_app.py http://127.0.0.1:${m##*:}/ --actions '[{"expect_text": "Welcome to Reflex"}]' --report $O/smoke-${m%%:*}.json 2>&1 | tail -3
  grep -ciE "error|traceback" $W/logs/$be.$(cat $W/run/$be.n).log | sed "s/^/   $be error lines: /"
  be_stop $be > /dev/null; done
[ "${1:-}" = "pre" ] && exit 0

step "6. FINDING-041 + header probes";   bash $W/drivers/export.sh a5 | tail -2; bash $W/drivers/setup_px.sh a5 | tail -1
bash $W/drivers/g_probes.sh a5 > $W/out/probes_a5.txt 2>&1
paste -d'|' <(cut -c1-80 $W/out/probes_a3.txt) <(sed 's/.* \([0-9][0-9][0-9]\)$/\1/' $W/out/probes_a4.txt | cut -c1-30) <(sed 's/.* \([0-9][0-9][0-9]\)$/\1/' $W/out/probes_a5.txt | cut -c1-30) | grep -v "log:" | tee $O/probes_a3_a4_a5.txt
bash $W/drivers/g_browser.sh a5 2>&1 | cut -c1-600 | tee $O/browser.txt
step "7. FINDING-021 deployment shapes";  bash $W/drivers/g_shapes.sh a5 2>&1 | cut -c1-600 | tee $O/shapes.txt
step "8. newer main fixes (#8180 #8181 #8182 #8183 #8185)"; bash $W/drivers/g_fixes.sh a5 2>&1 | cut -c1-600 | tee $O/fixes.txt
step "9. FINDING-020 loop count";        bash $W/drivers/g_020.sh a5 2>&1 | cut -c1-1700 | tee $O/f020.txt
step "10. cookie matrix";                bash $W/drivers/g_cookie.sh a5 2>&1 | cut -c1-430 | tee $O/cookie.txt
step "done"
