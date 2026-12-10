#!/usr/bin/env bash
# Stock-pip venvs for the 0.12.0 final smoke. Run from a neutral dir.
set -u
SB=/tmp/claude-0/-home-user/9fe2e055-2efd-530d-b676-ac190ef54721/scratchpad/qa; cd $SB
O=$SB/out; E=$SB/envs
mkv() { [ -x $E/$1/bin/pip ] || { python3 -m venv $E/$1 && $E/$1/bin/pip -q install -U pip; }; }
fr() { $E/$1/bin/pip freeze | grep -iE '^(reflex|xy)' | tr '\n' ' '; }
allpre() { $E/$1/bin/pip freeze | grep -E '==[0-9.]+(a|b|rc|\.dev)[0-9]+' | tr '\n' ' '; }
pc() { $E/$1/bin/pip check 2>&1 | tr '\n' ' '; }
report() { echo "[$1] reflex*: $(fr $1)"; echo "[$1] any pre-release in freeze: [$(allpre $1)]"; echo "[$1] pip check: $(pc $1)"; }
{
echo "=== fresh: pip install reflex==0.12.0 (no --pre)"
mkv fresh; $E/fresh/bin/pip -q --no-cache-dir install 'reflex==0.12.0' 2>&1 | tail -3; report fresh
echo "=== fresh-db: pip install 'reflex[db]==0.12.0'"
mkv fresh-db; $E/fresh-db/bin/pip -q --no-cache-dir install 'reflex[db]==0.12.0' 2>&1 | tail -3; report fresh-db
echo "=== fresh-unpinned: pip install reflex"
mkv fresh-unpinned; $E/fresh-unpinned/bin/pip -q --no-cache-dir install reflex 2>&1 | tail -3; report fresh-unpinned
echo "=== from-011: 0.11 env as of 2026-12-03 (pre-train), then pip install -U reflex"
mkv from011; $E/from011/bin/pip -q --no-cache-dir install --uploaded-prior-to 2026-12-03T00:00:00Z reflex 2>&1 | tail -3
echo "[from011] BEFORE: $(fr from011)"; $E/from011/bin/pip freeze > $O/from011.before.txt
echo "=== from-a5: a5 env as of 2026-12-10T00:00Z, then pip install -U reflex"
mkv froma5; $E/froma5/bin/pip -q --no-cache-dir install --uploaded-prior-to 2026-12-10T00:00:00Z 'reflex==0.12.0a5' 2>&1 | tail -3
echo "[froma5] BEFORE: $(fr froma5)"; $E/froma5/bin/pip freeze > $O/froma5.before.txt
echo "=== fresh-011-today: pip install reflex==0.11.0 today (U-1 leaf floors)"
mkv fresh011; $E/fresh011/bin/pip -q --no-cache-dir install 'reflex==0.11.0' 2>&1 | tail -3; report fresh011
echo "=== ds: reflex==0.12.0 + xy[reflex]==0.0.10 + reflex-enterprise==0.9.15"
mkv ds; $E/ds/bin/pip -q --no-cache-dir install 'reflex==0.12.0' 'xy[reflex]==0.0.10' 'reflex-enterprise==0.9.15' 2>&1 | tail -3; report ds
} 2>&1 | tee $O/envs.txt
echo "=== driver (uv, playwright)"
[ -x $E/driver/bin/python ] || { uv --no-config venv -q --python 3.12 $E/driver && uv --no-config pip install -q --python $E/driver/bin/python playwright httpx; }
$E/driver/bin/python -c 'import playwright; print("driver ok")'
